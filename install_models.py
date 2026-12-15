"""
One-shot model installer.

Downloads and caches BOTH local models into the project so they are saved and
never re-downloaded on subsequent runs:

  * Local LLM  : llama.cpp binaries (llama_bin/) + Qwen2.5-0.5B GGUF (models/)
  * GLM-OCR 0.9B: zai-org/GLM-OCR weights (models/glm-ocr/)

Usage:
    python install_models.py           # install both
    python install_models.py --llm     # only the local LLM
    python install_models.py --glm     # only GLM-OCR

Safe to re-run: anything already installed is skipped.
"""
import argparse
import logging
import sys

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger("install_models")


def install_llm() -> bool:
    from app.services.llama_extractor import _ensure_binaries, _ensure_model, MODEL_PATH
    logger.info("Installing local LLM (llama.cpp + Nanbeige4.2-3B GGUF)...")
    ok = _ensure_binaries() and _ensure_model()
    if ok:
        logger.info("Local LLM ready. Model at %s", MODEL_PATH)
    else:
        logger.error("Local LLM install failed. See logs above.")
    return ok


def install_glm() -> bool:
    from app.services import model_manager as mm
    if mm.glm_is_installed():
        logger.info("GLM-OCR already installed at %s (skipping).", mm.GLM_OCR_DIR)
        return True
    logger.info("Installing GLM-OCR 0.9B (zai-org/GLM-OCR) into %s ...", mm.GLM_OCR_DIR)
    try:
        from app.services.ocr_engine import GLMOCREngine
    except Exception as exc:  # noqa: BLE001
        logger.error("Cannot import OCR engine: %s", exc)
        return False
    engine = GLMOCREngine(use_gpu=False)
    if engine._ensure_loaded():  # triggers the cached download
        logger.info("GLM-OCR installed and cached at %s", mm.GLM_OCR_DIR)
        return True
    logger.error(
        "GLM-OCR install failed. Install optional deps first: "
        'pip install "transformers>=5.3.0" torch huggingface_hub'
    )
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Install local models (LLM + GLM-OCR).")
    parser.add_argument("--llm", action="store_true", help="Install only the local LLM.")
    parser.add_argument("--glm", action="store_true", help="Install only GLM-OCR.")
    args = parser.parse_args()

    do_llm = args.llm or not args.glm
    do_glm = args.glm or not args.llm

    results = []
    if do_llm:
        results.append(("Local LLM", install_llm()))
    if do_glm:
        results.append(("GLM-OCR 0.9B", install_glm()))

    print("\n=== Install summary ===")
    for name, ok in results:
        print(f"  {'OK ' if ok else 'FAIL'}  {name}")
    return 0 if all(ok for _, ok in results) else 1


if __name__ == "__main__":
    sys.exit(main())
