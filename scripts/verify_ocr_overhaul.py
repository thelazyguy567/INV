"""
Verification script for the OCR/parsing performance overhaul.

Run from the project root:

    python scripts/verify_ocr_overhaul.py

It performs static + import-level checks that don't require a GPU or the
llama-server to be running:

  1. Every changed module imports cleanly (syntax + import wiring).
  2. Device detection returns a well-formed dict and doesn't raise.
  3. Currency detection handles a spread of symbols/codes correctly.
  4. The image preprocessor's two pipelines run on a synthetic low-res image.
  5. GLM/Paddle engines expose the uniform extract_page interface.

Exit code is non-zero if any check fails, so it can gate CI.
"""
import sys
import traceback

# Windows consoles default to cp1252, which can't encode currency glyphs like ₹.
# Force UTF-8 so a Unicode symbol in a message can't abort the whole run.
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:  # noqa: BLE001 - older Pythons / non-reconfigurable streams
    pass

FAILURES = []


def check(name, fn):
    try:
        fn()
        print(f"  [PASS] {name}")
    except Exception as exc:  # noqa: BLE001
        FAILURES.append((name, exc))
        print(f"  [FAIL] {name}: {exc}")
        traceback.print_exc()


def test_imports():
    import app.services.device  # noqa: F401
    import app.services.currency  # noqa: F401
    import app.services.field_mapper  # noqa: F401
    import app.services.image_preprocessor  # noqa: F401
    import app.services.ocr_engine  # noqa: F401
    import app.services.llama_extractor  # noqa: F401
    import app.tasks.processing  # noqa: F401


def test_device():
    from app.services import device
    info = device.detect()
    assert set(["cuda", "device", "dtype", "paddle_gpu", "source"]).issubset(info)
    assert info["device"] in ("cuda", "cpu")
    print(f"      detected: {info}")


def test_currency():
    from app.services import currency as c
    cases = {
        "Total: $1,200.00 USD": "USD",
        "Grand Total ₹5,900": "INR",
        "Amount due: €480,00": "EUR",
        "Total AED 3,000": "AED",
        "الإجمالي 500 د.ك": "KWD",
        "Balance £99.50": "GBP",
        "no currency here at all": "INR",  # default
    }
    for text, expected in cases.items():
        got = c.detect_currency(text, default="INR")
        assert got == expected, f"{text!r} -> {got}, expected {expected}"


def test_preprocessor():
    import numpy as np
    from PIL import Image
    from app.services import image_preprocessor as pp
    # Synthetic small (low-res) image to exercise the upscale path.
    arr = (np.random.rand(200, 300, 3) * 255).astype("uint8")
    img = Image.fromarray(arr)
    vision = pp.preprocess_for_vision(img)
    binar = pp.preprocess_for_ocr(img)
    assert vision.size[0] >= img.size[0]  # upscaled or equal
    assert binar is not None


def test_engine_interfaces():
    from app.services.ocr_engine import InvoiceOCREngine, GLMOCREngine
    assert hasattr(InvoiceOCREngine, "extract_page")
    assert hasattr(GLMOCREngine, "extract_page")
    assert hasattr(GLMOCREngine, "extract_structured_data")


if __name__ == "__main__":
    print("Verifying OCR overhaul...\n")
    check("modules import cleanly", test_imports)
    check("device detection", test_device)
    check("currency detection", test_currency)
    check("image preprocessing pipelines", test_preprocessor)
    check("engine extract_page interfaces", test_engine_interfaces)

    print()
    if FAILURES:
        print(f"{len(FAILURES)} check(s) FAILED.")
        sys.exit(1)
    print("All static checks passed.")
    print(
        "\nNote: GPU acceleration, the llama-server, and real OCR accuracy still\n"
        "need a live run (upload a real invoice) to fully verify."
    )
