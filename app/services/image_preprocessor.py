"""
Image preprocessing for OCR.

Two distinct pipelines, because different OCR engines want different inputs:

* :func:`preprocess_for_vision` — for vision/transformer OCR (GLM-OCR) and for
  PaddleOCR's PP-Structure detector. These read grayscale/colour far better than
  a hard-thresholded bitmap, so this path denoises, deskews, enhances contrast
  and (for genuinely low-res inputs) applies learned super-resolution, but does
  **not** binarize.

* :func:`preprocess_for_ocr` — legacy binarizing pipeline, kept for callers/tests
  that expect a bitonal image. It now builds on the vision pipeline and only adds
  adaptive thresholding at the end.

Low-resolution handling: instead of a single bicubic upscale, we use OpenCV's
``dnn_superres`` (FSRCNN) when the model file is available (downloaded once via
:mod:`model_manager`), and fall back to Lanczos/cubic interpolation otherwise.
Everything is wrapped so a failure at any stage returns the best image so far
rather than raising.
"""
import os
import logging

import cv2
import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)

# Below this longest-edge size (px) an image is considered low-resolution and is
# upscaled before OCR. 2200px ~ a 200+ dpi A4 scan.
LOW_RES_EDGE = 2200
# Above this we never upscale (already high-res); avoids memory blowups.
MAX_EDGE = 4000

# FSRCNN super-resolution model (small, fast, x2/x3/x4). Downloaded once.
_FSRCNN_X2_URL = (
    "https://github.com/Saafke/FSRCNN_Tensorflow/raw/master/models/FSRCNN_x2.pb"
)
_FSRCNN_X4_URL = (
    "https://github.com/Saafke/FSRCNN_Tensorflow/raw/master/models/FSRCNN_x4.pb"
)

_sr_cache: dict = {}


def _sr_model_path(scale: int) -> str | None:
    """Return a local FSRCNN model path, downloading it once if needed."""
    try:
        from app.services import model_manager as mm
    except Exception:  # noqa: BLE001
        return None
    url = _FSRCNN_X4_URL if scale >= 4 else _FSRCNN_X2_URL
    fname = "FSRCNN_x4.pb" if scale >= 4 else "FSRCNN_x2.pb"
    dest = os.path.join(mm.MODELS_DIR, fname)
    try:
        if mm.is_installed(dest):
            return dest
        if mm.download_to(url, dest, f"FSRCNN super-resolution model ({fname})", min_bytes=10_000):
            return dest
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not obtain FSRCNN model: %s", exc)
    return None


def _get_sr(scale: int):
    """Lazily construct and cache a cv2 dnn_superres model for a given scale."""
    if scale in _sr_cache:
        return _sr_cache[scale]
    sr = None
    try:
        if not hasattr(cv2, "dnn_superres"):
            logger.info(
                "cv2.dnn_superres unavailable (needs opencv-contrib-python) — "
                "using interpolation upscaling instead."
            )
        else:
            path = _sr_model_path(scale)
            if path and os.path.exists(path):
                sr = cv2.dnn_superres.DnnSuperResImpl_create()
                sr.readModel(path)
                sr.setModel("fsrcnn", scale)
                logger.info("Loaded FSRCNN x%d super-resolution model.", scale)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to init super-resolution (x%d): %s", scale, exc)
        sr = None
    _sr_cache[scale] = sr
    return sr


def _upscale(gray: np.ndarray, target_edge: int = LOW_RES_EDGE) -> np.ndarray:
    """Upscale a low-res image toward ``target_edge`` using SR when possible."""
    h, w = gray.shape[:2]
    longest = max(h, w)
    if longest >= target_edge:
        return gray

    factor = target_edge / float(longest)
    # Pick an SR scale (2 or 4) that gets us at least to target, then fine-tune
    # with interpolation.
    sr_scale = 4 if factor > 2.0 else 2
    sr = _get_sr(sr_scale)
    out = gray
    try:
        if sr is not None:
            # dnn_superres expects a 3-channel image.
            src = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR) if gray.ndim == 2 else gray
            upscaled = sr.upsample(src)
            out = cv2.cvtColor(upscaled, cv2.COLOR_BGR2GRAY) if upscaled.ndim == 3 else upscaled
            logger.info("Super-resolved low-res image x%d (%dx%d -> %dx%d).",
                        sr_scale, w, h, out.shape[1], out.shape[0])
    except Exception as exc:  # noqa: BLE001
        logger.warning("Super-resolution failed (%s); using interpolation.", exc)
        out = gray

    # Fine-tune to the target edge (down or up) with a high-quality interpolation.
    cur = max(out.shape[:2])
    if cur < target_edge:
        s = target_edge / float(cur)
        out = cv2.resize(out, None, fx=s, fy=s, interpolation=cv2.INTER_LANCZOS4)
    elif cur > MAX_EDGE:
        s = MAX_EDGE / float(cur)
        out = cv2.resize(out, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    return out


def _deskew(gray: np.ndarray) -> np.ndarray:
    """Detect text line angle and rotate to align horizontally."""
    try:
        _, thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (30, 5))
        dilated = cv2.dilate(thresh, kernel, iterations=2)
        coords = np.column_stack(np.where(dilated > 0))
        if len(coords) == 0:
            return gray
        angle = cv2.minAreaRect(coords)[-1]
        if angle < -45:
            angle = -(90 + angle)
        elif angle > 45:
            angle = 90 - angle
        else:
            angle = -angle
        # Ignore negligible or extreme (likely orientation mix-up) angles.
        if abs(angle) < 0.1 or abs(angle) > 25:
            return gray
        logger.info(f"Deskewing image by {angle:.2f} degrees")
        h, w = gray.shape[:2]
        center = (w // 2, h // 2)
        M = cv2.getRotationMatrix2D(center, angle, 1.0)
        return cv2.warpAffine(
            gray, M, (w, h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_REPLICATE,
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(f"Deskewing failed: {e}")
        return gray


def _enhance_gray(pil_image: Image.Image) -> np.ndarray:
    """Shared front half: grayscale -> SR upscale -> deskew -> denoise -> CLAHE."""
    img = np.array(pil_image.convert("RGB"))
    img = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    # 1. Low-res super-resolution / DPI normalization.
    gray = _upscale(gray)
    # 2. Adaptive deskewing.
    gray = _deskew(gray)
    # 3. Edge-preserving denoise.
    denoised = cv2.bilateralFilter(gray, 9, 75, 75)
    # 4. CLAHE contrast enhancement (uneven lighting / faded scans).
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    return clahe.apply(denoised)


def preprocess_for_vision(pil_image: Image.Image) -> Image.Image:
    """
    Preprocess for vision/transformer OCR and PP-Structure detection.

    Grayscale, super-resolve low-res inputs, deskew, denoise and enhance contrast
    — but do NOT binarize (these models read gray/colour better than a bitmap).
    Returns a grayscale PIL image. On any failure returns the original image.
    """
    try:
        enhanced = _enhance_gray(pil_image)
        return Image.fromarray(enhanced)
    except Exception as e:  # noqa: BLE001
        logger.error(f"Vision preprocessing failed: {e}. Returning original image.")
        return pil_image


def preprocess_for_ocr(pil_image: Image.Image) -> Image.Image:
    """
    Legacy binarizing pipeline (kept for classic OCR / existing tests).

    Runs the shared enhancement then applies adaptive Gaussian thresholding to
    produce a clean bitonal image.
    """
    try:
        enhanced = _enhance_gray(pil_image)
        binary = cv2.adaptiveThreshold(
            enhanced, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY, 31, 10,
        )
        return Image.fromarray(binary)
    except Exception as e:  # noqa: BLE001
        logger.error(f"Image preprocessing failed: {e}. Returning original image.")
        return pil_image
