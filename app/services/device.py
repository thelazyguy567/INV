"""
Central device / GPU detection.

Every engine (PaddleOCR, GLM-OCR, llama.cpp) asks this module which device to
use instead of hardcoding ``use_gpu=False``. Detection happens at runtime and is
cached, so a machine with CUDA gets GPU acceleration automatically while a
CPU-only box degrades cleanly. All probes are wrapped so that a missing torch /
CUDA runtime never raises — it simply reports CPU.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess

logger = logging.getLogger(__name__)

# Allow an explicit override for testing / forcing CPU: INV_FORCE_CPU=1
_FORCE_CPU = os.environ.get("INV_FORCE_CPU", "").strip().lower() in ("1", "true", "yes")

_cache: dict | None = None


def _probe_torch_cuda() -> dict:
    """Return CUDA info via torch if available, else empty dict."""
    try:
        import torch  # noqa: F401
    except Exception:  # noqa: BLE001 - torch not installed
        return {}
    try:
        if not torch.cuda.is_available():
            return {"torch": True, "cuda": False}
        count = torch.cuda.device_count()
        name = torch.cuda.get_device_name(0) if count else ""
        # Prefer bf16 on Ampere+ (compute capability >= 8.0), else fp16.
        dtype = "float16"
        try:
            major, _minor = torch.cuda.get_device_capability(0)
            if major >= 8:
                dtype = "bfloat16"
        except Exception:  # noqa: BLE001
            pass
        return {
            "torch": True,
            "cuda": True,
            "device_count": count,
            "device_name": name,
            "dtype": dtype,
        }
    except Exception as exc:  # noqa: BLE001
        logger.warning("torch CUDA probe failed: %s", exc)
        return {"torch": True, "cuda": False}


def _probe_nvidia_smi() -> bool:
    """Fallback CUDA presence check when torch is absent — is nvidia-smi runnable?"""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return False
    try:
        res = subprocess.run(
            [exe, "-L"],
            capture_output=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return res.returncode == 0 and b"GPU" in res.stdout
    except Exception:  # noqa: BLE001
        return False


def _probe_paddle_gpu() -> bool:
    """Is the installed PaddlePaddle build CUDA-compiled *and* is a GPU present?"""
    try:
        import paddle  # noqa: F401
    except Exception:  # noqa: BLE001
        return False
    try:
        if hasattr(paddle.device, "is_compiled_with_cuda") and paddle.device.is_compiled_with_cuda():
            return paddle.device.cuda.device_count() > 0
        # older API
        if hasattr(paddle, "is_compiled_with_cuda") and paddle.is_compiled_with_cuda():
            return True
    except Exception as exc:  # noqa: BLE001
        logger.warning("paddle GPU probe failed: %s", exc)
    return False


def detect() -> dict:
    """
    Detect available compute. Cached after first call. Returns a dict:
      {
        "cuda": bool,               # any CUDA GPU usable at all
        "device": "cuda" | "cpu",   # preferred torch device string
        "dtype": "bfloat16" | "float16" | "float32",
        "device_name": str,
        "paddle_gpu": bool,         # paddlepaddle-gpu build present AND gpu available
        "source": str,              # how CUDA was detected
      }
    """
    global _cache
    if _cache is not None:
        return _cache

    if _FORCE_CPU:
        _cache = {
            "cuda": False, "device": "cpu", "dtype": "float32",
            "device_name": "", "paddle_gpu": False, "source": "forced_cpu",
        }
        logger.info("Device detection: forced CPU via INV_FORCE_CPU.")
        return _cache

    torch_info = _probe_torch_cuda()
    cuda = bool(torch_info.get("cuda"))
    source = "torch" if cuda else ""

    if not cuda and not torch_info.get("torch"):
        # torch absent — still detect a physical GPU so we can pick CUDA llama.cpp builds.
        if _probe_nvidia_smi():
            cuda = True
            source = "nvidia-smi"

    paddle_gpu = _probe_paddle_gpu()

    info = {
        "cuda": cuda,
        "device": "cuda" if cuda else "cpu",
        "dtype": torch_info.get("dtype", "float32") if cuda else "float32",
        "device_name": torch_info.get("device_name", ""),
        "paddle_gpu": paddle_gpu,
        "source": source or ("nvidia-smi" if cuda else "none"),
    }
    _cache = info

    if cuda:
        logger.info(
            "Device detection: CUDA available (%s) via %s. torch dtype=%s, paddle_gpu=%s.",
            info["device_name"] or "unknown GPU", info["source"], info["dtype"], paddle_gpu,
        )
    else:
        logger.info("Device detection: no CUDA GPU found — running on CPU.")
    return info


def torch_dtype():
    """Return the actual torch dtype object for the detected device, or None."""
    info = detect()
    try:
        import torch
    except Exception:  # noqa: BLE001
        return None
    return {
        "bfloat16": getattr(torch, "bfloat16", None),
        "float16": getattr(torch, "float16", None),
        "float32": getattr(torch, "float32", None),
    }.get(info["dtype"])


def reset_cache() -> None:
    """Clear the cached probe (mainly for tests)."""
    global _cache
    _cache = None
