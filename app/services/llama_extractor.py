"""
Local LLM (llama.cpp + Qwen2.5-1.5B GGUF) field extractor.

The llama.cpp binaries and the GGUF weights are installed *once* into the
project (``llama_bin/`` and ``models/``) via :mod:`app.services.model_manager`
and are never re-downloaded on subsequent runs. The local ``llama-server`` is
started on demand and reused if already running.

Upgrades over 0.5B:
  * 1.5B model — significantly better extraction accuracy for invoices.
  * Context window raised from 2 048 → 8 192 tokens (handles multi-page docs).
  * Full line-item extraction added to the structured prompt.
  * All available CPU cores used (``-t`` flag).
"""
import os
import sys
import json
import time
import socket
import zipfile
import threading
import subprocess
import urllib.request
import logging

from app.services import model_manager as mm

logger = logging.getLogger(__name__)

# Paths (portable — derived from the project root, no hardcoded user paths)
BASE_DIR = mm.BASE_DIR
LLAMA_DIR = mm.LLAMA_BIN_DIR
MODEL_DIR = mm.MODELS_DIR
# --- SOTA Primary LLM Model: Qwen2.5-1.5B-Instruct GGUF ---
MODEL_FILENAME = "qwen2.5-1.5b-instruct-q4_k_m.gguf"
MODEL_PATH = os.path.join(MODEL_DIR, MODEL_FILENAME)
MODEL_URL = (
    "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/"
    "qwen2.5-1.5b-instruct-q4_k_m.gguf"
)

# Optional alternative models
NANBEIGE_MODEL_PATH = os.path.join(MODEL_DIR, "nanbeige4.2-3b-Q4_K_M.gguf")
FALLBACK_MODEL_PATH = os.path.join(MODEL_DIR, "qwen2.5-0.5b-instruct-q4_k_m.gguf")

# 3B/1.5B Vision & Agentic Model - Context Window set to 12k tokens
CONTEXT_SIZE = int(os.environ.get("LLAMA_CTX", "12000"))

LLAMA_HOST = os.environ.get("LLAMA_HOST", "127.0.0.1")
LLAMA_PORT = int(os.environ.get("LLAMA_PORT", "8080"))

_llama_process = None
_init_lock = threading.Lock()


def _server_exe() -> str:
    return os.path.join(LLAMA_DIR, "llama-server.exe" if sys.platform == "win32" else "llama-server")


def _want_cuda() -> bool:
    """Should we fetch/run the CUDA llama.cpp build? True only if a GPU is present."""
    try:
        from app.services import device as device_mod
        return bool(device_mod.detect().get("cuda"))
    except Exception:  # noqa: BLE001
        return False


def get_latest_llama_url() -> tuple:
    """
    Query the llama.cpp GitHub releases API for the latest Windows build.

    When a CUDA GPU is present we pick the CUDA (``bin-win-cuda-*-x64.zip``) asset
    for a large speedup; otherwise the CPU build. Falls back progressively so a
    missing/renamed asset never hard-fails the download.
    """
    want_cuda = _want_cuda()
    url = "https://api.github.com/repos/ggml-org/llama.cpp/releases/latest"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            tag = data.get("tag_name", "b9886")
            assets = [a.get("name", "") for a in data.get("assets", [])]
            by_name = {a.get("name", ""): a.get("browser_download_url") for a in data.get("assets", [])}

            def _find(predicate):
                for name in assets:
                    if predicate(name):
                        return by_name.get(name)
                return None

            chosen = None
            if want_cuda:
                # CUDA build (naming varies: bin-win-cuda-cu12.x-x64.zip etc.)
                chosen = _find(lambda n: "bin-win-cuda" in n and n.endswith("x64.zip"))
                if chosen:
                    logger.info("Selecting CUDA llama.cpp build (%s).", tag)
            if not chosen:
                # CPU build
                chosen = _find(
                    lambda n: "bin-win-cpu-x64.zip" in n
                    or ("bin-win-x64.zip" in n and "cuda" not in n and "vulkan" not in n)
                )
                if want_cuda and chosen:
                    logger.warning(
                        "No CUDA llama.cpp asset found for %s — using CPU build. "
                        "LLM parsing will not be GPU-accelerated.",
                        tag,
                    )
            if chosen:
                return chosen, tag

            # Last-resort constructed URL.
            variant = "cuda-cu12.4-x64" if want_cuda else "cpu-x64"
            return (
                f"https://github.com/ggml-org/llama.cpp/releases/download/{tag}/"
                f"llama-{tag}-bin-win-{variant}.zip",
                tag,
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to query llama.cpp releases API: %s. Using fallback URL.", exc)
        variant = "cuda-cu12.4-x64" if want_cuda else "cpu-x64"
        return (
            f"https://github.com/ggml-org/llama.cpp/releases/download/b9886/"
            f"llama-b9886-bin-win-{variant}.zip",
            "b9886",
        )


def _port_open(host: str, port: int, timeout: float = 0.5) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect((host, port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def _get_cudart_url(tag: str) -> str | None:
    """Find the CUDA runtime DLL bundle asset for a given release tag.

    The CUDA llama.cpp build does NOT include the CUDA runtime DLLs
    (cudart64_*.dll, cublas64_*.dll, ...). They ship as a separate
    ``cudart-llama-bin-win-cuda-*-x64.zip`` asset that must be extracted next to
    llama-server.exe or the process fails to start. Returns None if not found.
    """
    url = "https://api.github.com/repos/ggml-org/llama.cpp/releases/latest"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            for asset in data.get("assets", []):
                name = asset.get("name", "")
                if "cudart" in name and name.endswith("x64.zip"):
                    return asset.get("browser_download_url")
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to locate cudart asset: %s", exc)
    return None


def _ensure_binaries() -> bool:
    """Install llama.cpp binaries once (skip entirely if already present)."""
    if os.path.exists(_server_exe()):
        return True
    zip_path = os.path.join(BASE_DIR, "llama_bin.zip")
    download_url, tag = get_latest_llama_url()
    if not mm.download_to(download_url, zip_path, f"llama.cpp Windows binary ({tag})", min_bytes=100_000):
        return False
    try:
        logger.info("Extracting llama.cpp binaries...")
        os.makedirs(LLAMA_DIR, exist_ok=True)
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(LLAMA_DIR)
        os.remove(zip_path)
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to extract llama.cpp: %s", exc)
        return False

    # If we pulled the CUDA build, it needs the CUDA runtime DLLs alongside it.
    if _want_cuda() and "cuda" in (download_url or "").lower():
        # Skip if runtime DLLs already extracted (e.g. bundled in the build).
        has_cudart = any(
            f.lower().startswith("cudart64") or f.lower().startswith("cublas64")
            for f in os.listdir(LLAMA_DIR)
        )
        if not has_cudart:
            cudart_url = _get_cudart_url(tag)
            if cudart_url:
                cudart_zip = os.path.join(BASE_DIR, "cudart.zip")
                if mm.download_to(cudart_url, cudart_zip, f"CUDA runtime DLLs ({tag})", min_bytes=100_000):
                    try:
                        with zipfile.ZipFile(cudart_zip, "r") as zf:
                            zf.extractall(LLAMA_DIR)
                        os.remove(cudart_zip)
                        logger.info("CUDA runtime DLLs installed for llama.cpp.")
                    except Exception as exc:  # noqa: BLE001
                        logger.error("Failed to extract CUDA runtime DLLs: %s", exc)
            else:
                logger.warning(
                    "CUDA llama.cpp build installed but no cudart asset found — "
                    "the server may fail to start. Set LLAMA_NGL=0 to force CPU."
                )
    return os.path.exists(_server_exe())


NANBEIGE_MODEL_FILENAME = "nanbeige4.2-3b-Q4_K_M.gguf"
NANBEIGE_MODEL_PATH = os.path.join(MODEL_DIR, NANBEIGE_MODEL_FILENAME)
NANBEIGE_MODEL_URL = "https://huggingface.co/owao/Nanbeige4.2-3B-GGUF/resolve/main/nanbeige4.2-3b-Q4_K_M.gguf"


def _ensure_model() -> bool:
    """
    Install Nanbeige4.2-3B GGUF or Qwen GGUF once.
    """
    if mm.is_installed(NANBEIGE_MODEL_PATH):
        return True
    if mm.is_installed(MODEL_PATH):
        return True
    if mm.is_installed(FALLBACK_MODEL_PATH):
        logger.info("Nanbeige4.2-3B not yet installed — downloading in background.")
        def _bg_download():
            mm.download_to(NANBEIGE_MODEL_URL, NANBEIGE_MODEL_PATH, "Nanbeige4.2-3B GGUF", min_bytes=500_000_000)
        threading.Thread(target=_bg_download, daemon=True).start()
        return True
    return mm.download_to(NANBEIGE_MODEL_URL, NANBEIGE_MODEL_PATH, "Nanbeige4.2-3B GGUF", min_bytes=500_000_000)


def _active_model_path() -> str:
    """Return the best available model (prefer Nanbeige4.2-3B, then 1.5B Qwen, then 0.5B Qwen)."""
    if mm.is_installed(NANBEIGE_MODEL_PATH):
        return NANBEIGE_MODEL_PATH
    if mm.is_installed(MODEL_PATH):
        return MODEL_PATH
    if mm.is_installed(FALLBACK_MODEL_PATH):
        return FALLBACK_MODEL_PATH
    return NANBEIGE_MODEL_PATH


def _wait_until_ready(timeout: float = 60.0) -> bool:
    """Poll the server health endpoint instead of sleeping a fixed amount."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _port_open(LLAMA_HOST, LLAMA_PORT):
            try:
                with urllib.request.urlopen(
                    f"http://{LLAMA_HOST}:{LLAMA_PORT}/health", timeout=2
                ) as resp:
                    if resp.status == 200:
                        return True
            except Exception:  # noqa: BLE001 - server up but model still loading
                pass
        time.sleep(0.5)
    # Fall back to a plain port check — older builds lack /health.
    return _port_open(LLAMA_HOST, LLAMA_PORT)


def init_local_llama() -> bool:
    """Download (once) and start the local llama-server. Idempotent and thread-safe."""
    global _llama_process
    with _init_lock:
        if _port_open(LLAMA_HOST, LLAMA_PORT):
            logger.info("llama-server already running on %s:%s.", LLAMA_HOST, LLAMA_PORT)
            return True

        if not _ensure_binaries():
            logger.error("llama.cpp binaries unavailable; cannot start local LLM.")
            return False
        if not _ensure_model():
            logger.error("Qwen GGUF unavailable; cannot start local LLM.")
            return False

        # Try models in order of preference (Qwen 1.5B -> Qwen 0.5B -> Nanbeige 3B).
        candidates = []
        if mm.is_installed(MODEL_PATH):
            candidates.append(MODEL_PATH)
        if mm.is_installed(FALLBACK_MODEL_PATH):
            candidates.append(FALLBACK_MODEL_PATH)
        if mm.is_installed(NANBEIGE_MODEL_PATH):
            candidates.append(NANBEIGE_MODEL_PATH)

        if not candidates:
            candidates = [MODEL_PATH]

        use_gpu = _want_cuda()
        default_ngl = "999" if use_gpu else "0"
        ngl = os.environ.get("LLAMA_NGL", default_ngl)

        for model_path in candidates:
            model_label = "Nanbeige 3B" if "nanbeige" in model_path.lower() else ("Qwen 1.5B" if "1.5b" in model_path.lower() else "Qwen 0.5B")
            logger.info(
                "Attempting to start local llama-server with %s (%s, ctx=%d, ngl=%s, device=%s)...",
                model_label, os.path.basename(model_path), CONTEXT_SIZE, ngl, "gpu" if use_gpu else "cpu",
            )
            try:
                cmd = [
                    _server_exe(),
                    "-m", model_path,
                    "-c", str(CONTEXT_SIZE),
                    "--port", str(LLAMA_PORT),
                    "--host", LLAMA_HOST,
                    "-ngl", ngl,
                    "-t", str(max(1, os.cpu_count() or 4)),
                    "-b", "512",
                ]
                if not use_gpu:
                    cmd.append("--no-mmap")
                log_file = open(os.path.join(BASE_DIR, "llama_server.log"), "a")
                _llama_process = subprocess.Popen(
                    cmd,
                    stdout=log_file,
                    stderr=log_file,
                    creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
                )
            except Exception as exc:  # noqa: BLE001
                logger.error("Failed to launch llama-server process for %s: %s", model_label, exc)
                continue

            if _wait_until_ready(timeout=15.0):
                logger.info("llama-server is ready on %s:%s with %s.", LLAMA_HOST, LLAMA_PORT, model_label)
                return True

            logger.warning("llama-server failed to start with %s (unsupported architecture or startup error). Falling back...", model_label)
            shutdown_llama()

        logger.error("llama-server did not start with any available model.")
        return False


# ─── Structured extraction prompt ────────────────────────────────────────────

_SYSTEM_PROMPT = """\
You are a precise invoice data extraction engine. Extract ALL fields from the invoice text.

Return ONLY a valid JSON object with exactly this schema — no explanations, no markdown fences:

{
  "supplier_name": "string or null",
  "supplier_gstin": "string or null",
  "supplier_address": "string or null",
  "recipient_name": "string or null",
  "recipient_gstin": "string or null",
  "recipient_address": "string or null",
  "invoice_number": "string or null",
  "invoice_date": "YYYY-MM-DD or null",
  "place_of_supply": "string or null",
  "currency": "3-letter ISO 4217 code (e.g. INR/USD/EUR/GBP/AED/SAR/KWD/JPY/CNY/AUD/CAD/SGD) or null",
  "total_taxable_value": "number or null",
  "total_cgst": "number or null",
  "total_sgst": "number or null",
  "total_igst": "number or null",
  "total_invoice_value": "number or null",
  "round_off": "number or null",
  "line_items": [
    {
      "sl_no": "integer",
      "description": "string",
      "hsn_sac": "string or null",
      "quantity": "number",
      "unit": "string or null",
      "unit_price": "number",
      "discount": "number or null",
      "taxable_value": "number",
      "cgst_rate": "number or null",
      "cgst_amount": "number or null",
      "sgst_rate": "number or null",
      "sgst_amount": "number or null",
      "igst_rate": "number or null",
      "igst_amount": "number or null",
      "total_amount": "number"
    }
  ]
}

Example Input:
---
Acme Corp
123 industrial road, Mumbai
GSTIN: 27AAACA1234A1Z1
Invoice No: INV-9988
Date: 12/04/2026

Bill To:
Client Ltd
GSTIN: 27BBBCB5678B2Z2
Delhi

Line Items:
1. Widget A | HSN: 8471 | Qty: 5 | Rate: 100.00 | Taxable: 500.00 | CGST 9%: 45.00 | SGST 9%: 45.00 | Total: 590.00
2. Service B | Qty: 1 | Rate: 200.00 | Taxable: 200.00 | IGST 18%: 36.00 | Total: 236.00

Totals:
Total Taxable: 700.00
CGST: 45.00
SGST: 45.00
IGST: 36.00
Total invoice: 826.00
---

Example Output:
{
  "supplier_name": "Acme Corp",
  "supplier_gstin": "27AAACA1234A1Z1",
  "supplier_address": "123 industrial road, Mumbai",
  "recipient_name": "Client Ltd",
  "recipient_gstin": "27BBBCB5678B2Z2",
  "recipient_address": "Delhi",
  "invoice_number": "INV-9988",
  "invoice_date": "2026-04-12",
  "place_of_supply": "Delhi",
  "currency": "INR",
  "total_taxable_value": 700.0,
  "total_cgst": 45.0,
  "total_sgst": 45.0,
  "total_igst": 36.0,
  "total_invoice_value": 826.0,
  "round_off": 0.0,
  "line_items": [
    {
      "sl_no": 1,
      "description": "Widget A",
      "hsn_sac": "8471",
      "quantity": 5.0,
      "unit": "Nos",
      "unit_price": 100.0,
      "discount": 0.0,
      "taxable_value": 500.0,
      "cgst_rate": 9.0,
      "cgst_amount": 45.0,
      "sgst_rate": 9.0,
      "sgst_amount": 45.0,
      "igst_rate": 0.0,
      "igst_amount": 0.0,
      "total_amount": 590.0
    },
    {
      "sl_no": 2,
      "description": "Service B",
      "hsn_sac": null,
      "quantity": 1.0,
      "unit": "Nos",
      "unit_price": 200.0,
      "discount": 0.0,
      "taxable_value": 200.0,
      "tax_rate": 18.0,
      "cgst_rate": 0.0,
      "cgst_amount": 0.0,
      "sgst_rate": 0.0,
      "sgst_amount": 0.0,
      "igst_rate": 18.0,
      "igst_amount": 36.0,
      "tax_amount": 36.0,
      "total_amount": 236.0
    }
  ]
}

Rules (strictly follow):
- Use null for any field not found in the document. Never invent, guess, assume, or fabricate values.
- Extract the EXACT tax rate / percentage (e.g., 18%, 12%, 5%, 28%, 0%) visible in the invoice table or tax summary into "tax_rate". Do NOT default to 18% if another rate is specified.
- Dates MUST be YYYY-MM-DD. Parse any format correctly.
- GSTIN is 15 characters (e.g. 27AAACR5055K1Z5). Only include if clearly present.
- All monetary amounts must be plain numbers, no currency symbols.
- line_items must be an array — empty [] if no items are explicitly found, never null or missing.
- CRITICAL: If the invoice text does not contain an explicit itemized table with columns like Description, Qty, Rate, Amount — then line_items MUST be an empty array []. A single total amount does NOT constitute a line item.
- Strictly do NOT invent, assume, or fill in fake data for line items. If no table or itemized list is present in the text, you MUST return "line_items": []. Do not guess or hallucinate line items based on company names.
- Verify each line item: if you cannot point to exact text in the input for its description AND quantity AND unit_price, do NOT include it.
- Extract ALL visible line items from the invoice table.
- If GST rate is given as combined (e.g. 18%), split equally: CGST=9%, SGST=9%.
- Currency: return the correct 3-letter ISO 4217 code based on the symbol or code
  in the document (₹/Rs=INR, $=USD, €=EUR, £=GBP, ¥=JPY, AED/د.إ=AED, SAR/ر.س=SAR,
  KWD/د.ك=KWD, etc.). If a currency hint is provided below, prefer it unless the
  document text clearly contradicts it. Default to INR only when there is no symbol,
  code, or hint at all.
- CGST/SGST/IGST apply only to Indian (INR) GST invoices. For non-INR invoices these
  are typically null or 0 unless the document explicitly states them.
"""


def extract_structured_with_llama(text: str, tables_text: str = "") -> dict:
    """Use the local llama-server to extract all structured fields from invoice text."""
    if not text or not text.strip():
        return {}
    if not init_local_llama():
        logger.warning("Local llama-server is not initialized/running.")
        return {}

    # Pre-detect currency with the shared detector and pass it as a hint so the
    # model does not default everything to INR. The detector and prompt agree on
    # ISO 4217 codes, so this only strengthens a correct answer.
    currency_hint = ""
    try:
        from app.services import currency as currency_mod
        detected = currency_mod.detect_currency(f"{text}\n{tables_text}", default="")
        if detected:
            currency_hint = detected
    except Exception:  # noqa: BLE001 - hint is best-effort
        pass

    user_content = f"Extract all invoice fields from this document:\n\n{text}"
    if tables_text:
        user_content += f"\n\nHere are the structured tables extracted directly from the native text layer of the PDF:\n\n{tables_text}"
    if currency_hint:
        user_content += (
            f"\n\nCurrency hint (from symbol/code detection): {currency_hint}. "
            f"Use this ISO code unless the document text clearly indicates another currency."
        )

    url = f"http://{LLAMA_HOST}:{LLAMA_PORT}/v1/chat/completions"
    payload = {
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        "temperature": 0.6,          # Nanbeige4.2 recommended temperature for reasoning/chat
        "top_p": 0.95,
        "top_k": 20,
        "max_tokens": 1024,
    }
    try:
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=90) as response:
            res_data = json.loads(response.read().decode("utf-8"))
            content_str = res_data["choices"][0]["message"]["content"]
            logger.info("Local LLM extraction output: %s", content_str)
            cleaned = _strip_fences(content_str)
            return json.loads(cleaned)
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to query local llama-server: %s", exc)
        return {}


def _strip_fences(text: str) -> str:
    """Remove markdown code fences, reasoning tokens, and extract clean JSON."""
    cleaned = text.strip()
    if "<think>" in cleaned and "</think>" in cleaned:
        cleaned = cleaned.split("</think>")[-1].strip()
    if cleaned.startswith("```"):
        first_nl = cleaned.find("\n")
        if first_nl != -1:
            cleaned = cleaned[first_nl:].strip()
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3].strip()
    import re
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if match:
        return match.group(0)
    return cleaned


def shutdown_llama() -> None:
    """Terminate the local llama-server process on app exit."""
    global _llama_process
    if _llama_process:
        logger.info("Stopping local llama-server...")
        try:
            _llama_process.terminate()
        except Exception:  # noqa: BLE001
            pass
        _llama_process = None
