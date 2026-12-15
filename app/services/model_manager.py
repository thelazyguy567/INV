"""
Central model manager.

Owns the on-disk ``models/`` directory and guarantees that once a model
(the local LLM GGUF and the GLM-OCR weights) has been installed it is *saved*
and never re-downloaded on subsequent runs.

Robustness guarantees:
  * Downloads stream to a ``*.part`` temp file and are atomically renamed on
    success, so an interrupted download never leaves a half-written file that
    later looks "installed".
  * A JSON manifest (``models/.manifest.json``) records the expected byte size
    of each installed artifact. A file is considered installed only when it
    exists *and* its size matches the manifest, so truncated files are healed
    automatically on the next run.
  * All operations are safe to call repeatedly and concurrently.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import urllib.request
from typing import Optional

logger = logging.getLogger(__name__)

# --- Canonical, portable paths (never hardcode absolute user paths) ----------
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MODELS_DIR = os.environ.get("INV_MODELS_DIR", os.path.join(BASE_DIR, "models"))
LLAMA_BIN_DIR = os.path.join(BASE_DIR, "llama_bin")
GLM_OCR_DIR = os.path.join(MODELS_DIR, "glm-ocr")
MANIFEST_PATH = os.path.join(MODELS_DIR, ".manifest.json")

_manifest_lock = threading.Lock()
# One lock per absolute path so two threads never download the same file twice.
_download_locks: dict[str, threading.Lock] = {}
_download_locks_guard = threading.Lock()
_download_progress: dict[str, int] = {}


def ensure_dirs() -> None:
    os.makedirs(MODELS_DIR, exist_ok=True)
    os.makedirs(LLAMA_BIN_DIR, exist_ok=True)


def _load_manifest() -> dict:
    with _manifest_lock:
        try:
            with open(MANIFEST_PATH, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except (FileNotFoundError, json.JSONDecodeError):
            return {}


def _update_manifest(key: str, size: int) -> None:
    with _manifest_lock:
        data = {}
        try:
            with open(MANIFEST_PATH, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (FileNotFoundError, json.JSONDecodeError):
            data = {}
        data[key] = {"size": size}
        tmp = MANIFEST_PATH + ".part"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
        os.replace(tmp, MANIFEST_PATH)


def _lock_for(path: str) -> threading.Lock:
    with _download_locks_guard:
        lock = _download_locks.get(path)
        if lock is None:
            lock = threading.Lock()
            _download_locks[path] = lock
        return lock


def is_installed(dest_path: str) -> bool:
    """A file counts as installed only if it exists and matches its recorded size."""
    if not os.path.exists(dest_path):
        return False
    manifest = _load_manifest()
    recorded = manifest.get(os.path.basename(dest_path))
    if not recorded:
        # Present but unmanaged (e.g. shipped alongside the repo) -> trust it if non-empty.
        return os.path.getsize(dest_path) > 0
    return os.path.getsize(dest_path) == recorded.get("size")


def download_to(url: str, dest_path: str, label: str, min_bytes: int = 1024) -> bool:
    """
    Download ``url`` to ``dest_path`` atomically. Returns True if the file is
    present and valid after the call (either freshly downloaded or already
    installed). Never re-downloads a file that is already valid.
    """
    ensure_dirs()
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)

    lock = _lock_for(dest_path)
    with lock:
        if is_installed(dest_path):
            logger.info("%s already installed at %s (skipping download).", label, dest_path)
            return True

        # Clean up any stale/partial artifact before starting fresh.
        for stale in (dest_path, dest_path + ".part"):
            if os.path.exists(stale):
                try:
                    os.remove(stale)
                except OSError:
                    pass

        tmp_path = dest_path + ".part"
        logger.info("Downloading %s from %s ...", label, url)

        def _report(count, block_size, total_size):
            if total_size > 0:
                pct = min(100, int(count * block_size * 100 / total_size))
                _download_progress[dest_path] = pct
                if count % 200 == 0:
                    logger.info("Downloading %s: %d%%", label, pct)

        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=60) as resp, open(tmp_path, "wb") as out:
                total_size = int(resp.headers.get("Content-Length", 0))
                downloaded = 0
                block = 1024 * 256
                count = 0
                while True:
                    chunk = resp.read(block)
                    if not chunk:
                        break
                    out.write(chunk)
                    downloaded += len(chunk)
                    count += 1
                    _report(count, block, total_size)

            if downloaded < min_bytes:
                raise IOError(f"Downloaded file too small ({downloaded} bytes) — likely an error page.")

            os.replace(tmp_path, dest_path)  # atomic
            _update_manifest(os.path.basename(dest_path), os.path.getsize(dest_path))
            logger.info("Installed %s -> %s (%.1f MB)", label, dest_path, downloaded / 1_048_576)
            return True
        except Exception as exc:  # noqa: BLE001 - report and clean up any partial file
            logger.error("Failed to download %s: %s", label, exc)
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass
            return False
        finally:
            _download_progress.pop(dest_path, None)


def glm_is_installed() -> bool:
    """True if the GLM-OCR weights appear present in the local cache dir."""
    if not os.path.isdir(GLM_OCR_DIR):
        return False
    # HF snapshots store weights under a hub layout; treat any *.safetensors/*.bin
    # under the cache dir as evidence the model was downloaded.
    for root, _dirs, files in os.walk(GLM_OCR_DIR):
        for name in files:
            if name.endswith((".safetensors", ".bin")):
                return True
    return False


def get_download_progress(dest_path: str) -> Optional[int]:
    """Returns the current download progress percentage (0-100) or None if not actively downloading."""
    return _download_progress.get(dest_path)
