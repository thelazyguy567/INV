import os
os.environ.setdefault('FLAGS_use_mkldnn', '0')
os.environ.setdefault('PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT', '0')

from app.celery_app import celery_app
from app.services.document_router import (
    classify_document, DocumentType,
    rasterize_pages, extract_native_text,
)
from app.services.ocr_engine import InvoiceOCREngine, GLMOCREngine
from app.services.gst_validator import GSTValidator, ValidationSeverity
from app.services.field_mapper import parse_to_invoice_data
from app.services.inventory_updater import update_inventory_from_invoice
from app.api.dependencies import get_db
import time
import asyncio
import logging

logger = logging.getLogger(__name__)

# Single instance helpers.
# use_gpu=None => auto-detect (CUDA if available, else CPU) via app.services.device.
#
# The OCR engines eagerly construct PaddleOCR/PPStructure (and load/download
# models) in their __init__. Building them at *import* time is a footgun:
#   - the Celery worker imports this module at boot (celery_app include=), so a
#     model-load failure would crash the worker before it can start;
#   - the web app imports this module lazily inside a request handler on the
#     event loop, so eager construction would block the loop for the whole
#     multi-second model load on first upload.
# So construct them lazily, off the import path, guarded by a lock so concurrent
# BackgroundTasks / workers don't build duplicates.
import threading

gst_validator = GSTValidator()

_engine_lock = threading.Lock()
_paddle_ocr_engine = None
_glm_ocr_engine = None


def get_paddle_engine():
    """Lazily construct the PaddleOCR engine (thread-safe, build-once)."""
    global _paddle_ocr_engine
    if _paddle_ocr_engine is None:
        with _engine_lock:
            if _paddle_ocr_engine is None:
                _paddle_ocr_engine = InvoiceOCREngine(use_gpu=None)
    return _paddle_ocr_engine


def get_glm_engine():
    """Lazily construct the GLM-OCR engine (thread-safe, build-once)."""
    global _glm_ocr_engine
    if _glm_ocr_engine is None:
        with _engine_lock:
            if _glm_ocr_engine is None:
                _glm_ocr_engine = GLMOCREngine(use_gpu=None)
    return _glm_ocr_engine

def run_async(coro):
    """Helper to run async code inside sync Celery tasks safely, even if another event loop is already running."""
    try:
        asyncio.get_running_loop()
        loop_running = True
    except RuntimeError:
        loop_running = False

    if not loop_running:
        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
        return loop.run_until_complete(coro)

    result = None
    exception = None

    def worker():
        nonlocal result, exception
        new_loop = None
        try:
            new_loop = asyncio.new_event_loop()
            asyncio.set_event_loop(new_loop)
            result = new_loop.run_until_complete(coro)
        except Exception as e:
            exception = e
        finally:
            if new_loop is not None:
                new_loop.close()

    thread = threading.Thread(target=worker)
    thread.start()
    thread.join()

    if exception:
        raise exception
    return result

def extract_metadata_from_pdfplumber_tables(tables) -> dict:
    """
    Search lists of lists for keys like 'total', 'grand total', 'invoice number', 'date' etc.
    Returns a dict with parsed values.
    """
    extracted = {}
    from decimal import Decimal, InvalidOperation
    import re
    
    num_clean_re = re.compile(r"[^\d.-]")
    
    total_re = re.compile(r"^(?:grand\s*)?total$|^invoice\s*value$|^amount\s*due$|^total\s*amount$|^total$", re.IGNORECASE)
    cgst_re = re.compile(r"^cgst$|^total\s*cgst$", re.IGNORECASE)
    sgst_re = re.compile(r"^sgst$|^total\s*sgst$", re.IGNORECASE)
    igst_re = re.compile(r"^igst$|^total\s*igst$", re.IGNORECASE)
    taxable_re = re.compile(r"^taxable\s*value$|^taxable\s*amount$|^sub\s*total$", re.IGNORECASE)
    date_re = re.compile(r"invoice\s*date|date\s*of\s*issue", re.IGNORECASE)
    inv_num_re = re.compile(r"invoice\s*(?:no|number|num)", re.IGNORECASE)

    for table in tables:
        if not isinstance(table, list):
            continue
        for row in table:
            if not isinstance(row, list):
                continue
            for cell_idx, cell in enumerate(row):
                if not cell:
                    continue
                cell_str = str(cell).strip()
                if total_re.search(cell_str):
                    for val_cell in row[cell_idx + 1:]:
                        if not val_cell:
                            continue
                        val_str = num_clean_re.sub("", str(val_cell))
                        try:
                            val_dec = Decimal(val_str)
                            if val_dec > 0:
                                extracted["total_invoice_value"] = val_dec
                                break
                        except (InvalidOperation, ValueError):
                            continue
                elif cgst_re.search(cell_str):
                    for val_cell in row[cell_idx + 1:]:
                        if not val_cell:
                            continue
                        val_str = num_clean_re.sub("", str(val_cell))
                        try:
                            extracted["total_cgst"] = Decimal(val_str)
                            break
                        except (InvalidOperation, ValueError):
                            continue
                elif sgst_re.search(cell_str):
                    for val_cell in row[cell_idx + 1:]:
                        if not val_cell:
                            continue
                        val_str = num_clean_re.sub("", str(val_cell))
                        try:
                            extracted["total_sgst"] = Decimal(val_str)
                            break
                        except (InvalidOperation, ValueError):
                            continue
                elif igst_re.search(cell_str):
                    for val_cell in row[cell_idx + 1:]:
                        if not val_cell:
                            continue
                        val_str = num_clean_re.sub("", str(val_cell))
                        try:
                            extracted["total_igst"] = Decimal(val_str)
                            break
                        except (InvalidOperation, ValueError):
                            continue
                elif taxable_re.search(cell_str):
                    for val_cell in row[cell_idx + 1:]:
                        if not val_cell:
                            continue
                        val_str = num_clean_re.sub("", str(val_cell))
                        try:
                            extracted["total_taxable_value"] = Decimal(val_str)
                            break
                        except (InvalidOperation, ValueError):
                            continue
                elif date_re.search(cell_str):
                    for val_cell in row[cell_idx + 1:]:
                        if not val_cell:
                            continue
                        val_str = str(val_cell).strip()
                        if len(val_str) >= 6:
                            extracted["invoice_date"] = val_str
                            break
                elif inv_num_re.search(cell_str):
                    for val_cell in row[cell_idx + 1:]:
                        if not val_cell:
                            continue
                        val_str = str(val_cell).strip()
                        if len(val_str) >= 2:
                            extracted["invoice_number"] = val_str
                            break
    return extracted

def update_invoice_status(transaction_id: str, status: str):
    logger.info(f"Invoice [{transaction_id}] status transition to: {status}")
    db = run_async(get_db())
    if transaction_id not in db.invoices:
        db.invoices[transaction_id] = {}
    db.invoices[transaction_id]["status"] = status

def save_error_reason(transaction_id: str, reason: str):
    """Record a human-readable failure reason so the UI can explain the error."""
    logger.info(f"Invoice [{transaction_id}] error reason: {reason}")
    db = run_async(get_db())
    if transaction_id not in db.invoices:
        db.invoices[transaction_id] = {}
    db.invoices[transaction_id]["error_reason"] = reason

def save_extraction_metadata(transaction_id: str, all_page_results: list):
    logger.info(f"Invoice [{transaction_id}] saving extraction metadata.")
    db = run_async(get_db())
    db.invoices[transaction_id]["metadata"] = all_page_results

def save_validation_results(transaction_id: str, validation_results: list, overall_confidence: float, errors: int, warnings: int, invoice_data=None):
    logger.info(f"Invoice [{transaction_id}] validation completed. Errors: {errors}, Warnings: {warnings}, Confidence: {overall_confidence}")
    db = run_async(get_db())
    invoice = db.invoices[transaction_id]
    invoice["validation_errors"] = errors
    invoice["validation_warnings"] = warnings
    invoice["overall_confidence"] = overall_confidence
    invoice["validation_results"] = [
        {
            "field": v.field,
            "severity": v.severity.value,
            "message": v.message,
            "expected": v.expected,
            "actual": v.actual,
            "confidence": v.confidence
        }
        for v in validation_results
    ]

    if invoice_data:
        inv_dict = vars(invoice_data).copy()
        if "line_items" in inv_dict and inv_dict["line_items"]:
            inv_dict["line_items"] = [vars(item) if hasattr(item, "__dict__") else item for item in inv_dict["line_items"] if item is not None]
        from decimal import Decimal
        for k, v in inv_dict.items():
            if isinstance(v, Decimal):
                inv_dict[k] = float(v)
        for item in inv_dict.get("line_items", []):
            for k, v in item.items():
                if isinstance(v, Decimal):
                    item[k] = float(v)

        invoice["extracted_data"] = inv_dict
        invoice["invoice_number"] = invoice_data.invoice_number
        invoice["supplier_name"] = invoice_data.supplier_name
        invoice["total_value"] = f"{invoice_data.currency} {float(invoice_data.total_invoice_value):.2f}"
        invoice["currency"] = invoice_data.currency

def sync_inventory(transaction_id: str, line_items: list) -> dict:
    logger.info(f"Invoice [{transaction_id}] syncing to inventory.")
    db = run_async(get_db())
    sync_result = run_async(update_inventory_from_invoice(db, transaction_id, line_items))
    return sync_result

def finalize_invoice(transaction_id: str, elapsed_ms: int, sync_result: dict):
    logger.info(f"Invoice [{transaction_id}] finalized in {elapsed_ms}ms.")
    db = run_async(get_db())
    invoice = db.invoices[transaction_id]
    invoice["processing_latency_ms"] = elapsed_ms
    invoice["inventory_synced"] = True
    invoice["sync_result"] = sync_result

def calculate_overall_confidence(all_page_results: list) -> float:
    scores = []
    for page in all_page_results:
        if "confidence" in page:
            scores.append(page["confidence"])
        elif "words" in page:
            scores.append(1.0)
    return sum(scores) / len(scores) if scores else 0.95


# ================================================================
#  CORE PIPELINE — plain Python callable (no Celery decorator)
#  so it works with FastAPI BackgroundTasks AND Celery alike.
# ================================================================
def _run_pipeline(
    transaction_id: str,
    file_path: str,
    source: str,
    user_id: str,
    original_filename: str,
    mime_type: str,
    ocr_engine_name: str = "paddle",
):
    """
    Full pipeline: Classify → Extract → Validate → Sync Inventory.
    Callable from both FastAPI BackgroundTasks and the Celery wrapper below.
    """
    start_time = time.perf_counter()

    # Normalize engine selection. "hybrid" (default) routes automatically:
    #   digital PDF pages -> native text (pdfplumber);
    #   scanned/image pages -> vision model (GLM-OCR) primary, PaddleOCR fallback.
    # Explicit "paddle"/"glm" force a single engine for the image path.
    engine = (ocr_engine_name or "hybrid").lower()
    if engine not in ("hybrid", "paddle", "glm"):
        engine = "hybrid"

    # For the image/scanned path, pick the primary + fallback engines.
    # Engines are constructed lazily here (first real use), never at import time.
    paddle_engine = get_paddle_engine()
    glm_engine = get_glm_engine()
    if engine == "paddle":
        chosen_primary, chosen_fallback = paddle_engine, glm_engine
    else:
        # hybrid and glm both prefer the vision model on scanned pages.
        chosen_primary, chosen_fallback = glm_engine, paddle_engine

    try:
        # --- State: CLASSIFYING ---
        update_invoice_status(transaction_id, "classifying")

        if mime_type in ("image/jpeg", "image/png", "image/webp", "image/tiff"):
            image_pages = [1]
            digital_pages = []
        else:
            try:
                classification = classify_document(file_path)
                image_pages = classification.image_pages
                digital_pages = classification.digital_pages
            except Exception as e:
                logger.error(f"Error classifying document, falling back to scanned: {e}")
                image_pages = [1]
                digital_pages = []

        # --- State: PROCESSING ---
        update_invoice_status(transaction_id, "processing")
        all_page_results = []

        # Hybrid routing: digital PDF pages always go through the fast, exact
        # native-text layer (pdfplumber); only genuinely scanned/image pages are
        # sent to the OCR engines. Forcing a single engine ("paddle"/"glm") still
        # honours native text for digital pages — there is no accuracy reason to
        # OCR a page whose text is already embedded.
        if digital_pages:
            try:
                native_results = extract_native_text(file_path, digital_pages)
                for nr in native_results:
                    all_page_results.append({
                        "page": nr["page_number"],
                        "source": "pdfplumber",
                        "text": nr["text"],
                        "raw_text": nr["text"],
                        "tables": nr["tables"],
                        "words": nr["words"],
                        "confidence": 1.0
                    })
            except Exception as e:
                logger.error(f"pdfplumber extraction failed, routing those pages to OCR: {e}")
                image_pages = sorted(set(list(image_pages) + list(digital_pages)))

        # OCR image/scanned pages. In hybrid mode this runs *in addition to* the
        # native-text pages above (a PDF may mix digital and scanned pages); when
        # native extraction failed for a page it was routed here too.
        primary_label = "glm" if chosen_primary is _glm_ocr_engine else "paddle"
        if image_pages:
            try:
                if mime_type.startswith("image/"):
                    from PIL import Image
                    images = [Image.open(file_path)]
                else:
                    images = rasterize_pages(file_path, image_pages, dpi=300)

                for i, img in enumerate(images):
                    page_num = image_pages[i] if i < len(image_pages) else i + 1
                    try:
                        # Both PP-Structure's detector and the GLM vision model read
                        # gray/colour better than a hard-thresholded bitmap, so use
                        # the non-binarizing vision pipeline (includes low-res
                        # super-resolution).
                        from app.services.image_preprocessor import preprocess_for_vision
                        img = preprocess_for_vision(img)
                    except Exception as prep_e:
                        logger.warning(f"Failed to preprocess image for page {page_num}: {prep_e}")
                    try:
                        ocr_result = chosen_primary.extract_page(img, page_num)
                    except Exception as prim_e:
                        logger.warning(
                            f"Primary OCR ({primary_label}) failed on page {page_num}: {prim_e}. "
                            f"Falling back to secondary engine for this page."
                        )
                        ocr_result = chosen_fallback.extract_page(img, page_num)
                    all_page_results.append({
                        "page": page_num,
                        "source": f"{primary_label}_ocr",
                        "regions": [
                            {
                                "type": r.region_type,
                                "content": r.content,
                                "bbox": vars(r.bbox) if r.bbox else None,
                            }
                            for r in ocr_result.regions
                        ],
                        "tables": [
                            {
                                "html": t.html,
                                "rows": t.row_count,
                                "cols": t.col_count,
                                "confidence": t.avg_confidence,
                                "cells": [vars(c) for c in t.cells]
                            }
                            for t in ocr_result.tables
                        ],
                        "raw_text": ocr_result.raw_text,
                        "confidence": ocr_result.overall_confidence,
                        "processing_time_ms": ocr_result.processing_time_ms,
                    })
            except Exception as e:
                logger.error(f"Primary OCR extraction failed: {e}. Trying fallback OCR...")
                try:
                    fallback_results = chosen_fallback.extract_structured_data(file_path)
                    all_page_results.extend(fallback_results)
                except Exception as fb_e:
                    logger.error(f"Fallback OCR also failed: {fb_e}")
                    # Do NOT inject fake invoice data — that silently poisons real
                    # results and downstream inventory. Surface a hard error so the
                    # upload is visibly marked failed instead of "successful" with
                    # fabricated numbers.
                    raise RuntimeError(
                        f"OCR extraction failed on all engines "
                        f"(primary={ocr_engine_name}): {e}; fallback: {fb_e}"
                    ) from fb_e

        # Ensure we always have something to parse
        if not all_page_results:
            all_page_results.append({
                "page": 1,
                "source": "empty_fallback",
                "raw_text": "NO_CONTENT",
                "confidence": 0.5
            })

        # --- State: EXTRACTION_COMPLETE ---
        update_invoice_status(transaction_id, "extraction_complete")
        save_extraction_metadata(transaction_id, all_page_results)

        # --- State: GST_VALIDATION ---
        update_invoice_status(transaction_id, "gst_validation")
        invoice_data = parse_to_invoice_data(all_page_results)

        # Run local Llama extractor to improve field quality (all OCR modes)
        combined_text = "\n".join((r.get("raw_text") or "") for r in all_page_results)
        if combined_text.strip() and combined_text != "NO_CONTENT":
            try:
                from app.services.llama_extractor import extract_structured_with_llama
                from decimal import Decimal, InvalidOperation
                from app.services.gst_validator import LineItem as _LineItem

                def _to_dec(val, default=Decimal("0.00")):
                    if val is None or str(val).strip().lower() in ("null", "", "none"):
                        return default
                    try:
                        d = Decimal(str(val)).quantize(Decimal("0.01"))
                        if abs(d) > Decimal("1000000000.00"):
                            return default
                        return d
                    except (InvalidOperation, ValueError):
                        return default

                pdfplumber_tables = []
                for r in all_page_results:
                    if r.get("source") == "pdfplumber" and "tables" in r:
                        pdfplumber_tables.extend(r["tables"])
                
                tables_text = ""
                if pdfplumber_tables:
                    tables_formatted = []
                    for table in pdfplumber_tables:
                        if isinstance(table, list):
                            tables_formatted.append("\n".join(" | ".join(str(cell or "") for cell in row) for row in table))
                    tables_text = "\n\n".join(tables_formatted)

                llama_data = extract_structured_with_llama(combined_text, tables_text=tables_text)
                if llama_data:
                    # Cross-validate with pdfplumber native table data if available
                    pdfplumber_tables = []
                    for r in all_page_results:
                        if r.get("source") == "pdfplumber" and "tables" in r:
                            pdfplumber_tables.extend(r["tables"])
                    if pdfplumber_tables:
                        pdf_meta = extract_metadata_from_pdfplumber_tables(pdfplumber_tables)
                        if pdf_meta:
                            logger.info(f"Cross-validating LLM output against native PDF metadata: {pdf_meta}")
                            for k, v in pdf_meta.items():
                                if k in ("total_invoice_value", "total_taxable_value", "total_cgst", "total_sgst", "total_igst"):
                                    llama_data[k] = float(v)
                                elif k in ("invoice_date", "invoice_number") and v:
                                    llama_data[k] = v

                    logger.info(f"Local Llama successfully extracted fields: {llama_data}")

                    # --- Header fields ---
                    if llama_data.get("supplier_name"):
                        invoice_data.supplier_name = llama_data["supplier_name"]
                    if llama_data.get("supplier_gstin"):
                        invoice_data.supplier_gstin = llama_data["supplier_gstin"]
                        invoice_data.supplier_state_code = llama_data["supplier_gstin"][:2]
                    if llama_data.get("supplier_address"):
                        invoice_data.supplier_address = llama_data["supplier_address"]
                    if llama_data.get("recipient_name"):
                        invoice_data.recipient_name = llama_data["recipient_name"]
                    if llama_data.get("recipient_gstin"):
                        invoice_data.recipient_gstin = llama_data["recipient_gstin"]
                        invoice_data.recipient_state_code = llama_data["recipient_gstin"][:2]
                    if llama_data.get("recipient_address"):
                        invoice_data.recipient_address = llama_data["recipient_address"]
                    if llama_data.get("invoice_number"):
                        invoice_data.invoice_number = llama_data["invoice_number"]
                    if llama_data.get("invoice_date"):
                        invoice_data.invoice_date = llama_data["invoice_date"]
                    if llama_data.get("place_of_supply"):
                        invoice_data.place_of_supply = llama_data["place_of_supply"]
                    _curr = str(llama_data.get("currency") or "").upper()
                    if _curr and _curr not in ("NULL", "NONE", ""):
                        # Only accept a supported ISO code; otherwise keep the
                        # currency already detected by the regex/symbol layer.
                        from app.services import currency as _cur_mod
                        if _cur_mod.is_supported(_curr):
                            invoice_data.currency = _curr

                    # --- Totals ---
                    invoice_data.total_taxable_value = _to_dec(llama_data.get("total_taxable_value"))
                    invoice_data.total_cgst = _to_dec(llama_data.get("total_cgst"))
                    invoice_data.total_sgst = _to_dec(llama_data.get("total_sgst"))
                    invoice_data.total_igst = _to_dec(llama_data.get("total_igst"))
                    invoice_data.round_off = _to_dec(llama_data.get("round_off"))
                    if llama_data.get("total_invoice_value"):
                        invoice_data.total_invoice_value = _to_dec(llama_data["total_invoice_value"])

                    # --- Line items (only override if LLM found actual items) ---
                    raw_items = llama_data.get("line_items") or []
                    if raw_items and isinstance(raw_items, list):
                        parsed_items = []
                        for i, item in enumerate(raw_items):
                            if not isinstance(item, dict):
                                continue
                            try:
                                qty       = _to_dec(item.get("quantity"),   Decimal("1"))
                                u_price   = _to_dec(item.get("unit_price"), Decimal("0"))
                                taxable   = _to_dec(item.get("taxable_value"), qty * u_price)
                                
                                # Enforce interstate vs intrastate correctness.
                                # Use the SAME resolver the validator uses so the
                                # two never disagree (was the source of spurious
                                # inter-state ERRORs on B2C / missing-GSTIN invoices).
                                from app.services.gst_validator import (
                                    resolve_supply_type as _resolve_supply_type,
                                    GSTSupplyType as _GSTSupplyType,
                                )
                                supplier_state = invoice_data.supplier_state_code or (invoice_data.supplier_gstin[:2] if invoice_data.supplier_gstin else "")
                                recipient_state = invoice_data.recipient_state_code or (invoice_data.recipient_gstin[:2] if invoice_data.recipient_gstin else "")
                                is_interstate = _resolve_supply_type(
                                    supplier_state, recipient_state,
                                    invoice_data.place_of_supply or "",
                                ) == _GSTSupplyType.INTER_STATE

                                # Determine actual extracted tax rate dynamically (tax_rate, vat_rate, cgst+sgst, igst, or ratio)
                                raw_tax_rate = _to_dec(item.get("tax_rate") or item.get("vat_rate") or item.get("gst_rate"), None)
                                raw_cgst_rate = _to_dec(item.get("cgst_rate"), None)
                                raw_sgst_rate = _to_dec(item.get("sgst_rate"), None)
                                raw_igst_rate = _to_dec(item.get("igst_rate"), None)

                                if raw_cgst_rate is not None or raw_sgst_rate is not None:
                                    eff_tax_rate = (raw_cgst_rate or Decimal("0")) + (raw_sgst_rate or Decimal("0"))
                                elif raw_igst_rate is not None and raw_igst_rate > 0:
                                    eff_tax_rate = raw_igst_rate
                                elif raw_tax_rate is not None:
                                    eff_tax_rate = raw_tax_rate
                                elif item.get("tax_amount") and taxable > 0:
                                    item_tax_amt = _to_dec(item.get("tax_amount"))
                                    eff_tax_rate = (item_tax_amt / taxable) * Decimal("100.00")
                                elif invoice_data.total_taxable_value and invoice_data.total_taxable_value > 0:
                                    tot_tax = (invoice_data.total_cgst or Decimal("0")) + (invoice_data.total_sgst or Decimal("0")) + (invoice_data.total_igst or Decimal("0"))
                                    if tot_tax > 0:
                                        eff_tax_rate = (tot_tax / invoice_data.total_taxable_value) * Decimal("100.00")
                                    else:
                                        eff_tax_rate = Decimal("18.00")
                                else:
                                    eff_tax_rate = Decimal("18.00")

                                if is_interstate:
                                    cgst_rate = Decimal("0.00")
                                    cgst_amt  = Decimal("0.00")
                                    sgst_rate = Decimal("0.00")
                                    sgst_amt  = Decimal("0.00")
                                    igst_rate = eff_tax_rate
                                    igst_amt  = (taxable * igst_rate / Decimal("100.00")).quantize(Decimal("0.01"))
                                else:
                                    igst_rate = Decimal("0.00")
                                    igst_amt  = Decimal("0.00")
                                    cgst_rate = (eff_tax_rate / Decimal("2.00")).quantize(Decimal("0.01"))
                                    sgst_rate = (eff_tax_rate / Decimal("2.00")).quantize(Decimal("0.01"))
                                    cgst_amt  = (taxable * cgst_rate / Decimal("100.00")).quantize(Decimal("0.01"))
                                    sgst_amt  = (taxable * sgst_rate / Decimal("100.00")).quantize(Decimal("0.01"))

                                total_amt = taxable + cgst_amt + sgst_amt + igst_amt
                                parsed_items.append(_LineItem(
                                    sl_no=int(item.get("sl_no") or i + 1),
                                    description=str(item.get("description") or ""),
                                    hsn_sac=str(item.get("hsn_sac") or ""),
                                    quantity=qty, unit=str(item.get("unit") or "Nos"),
                                    unit_price=u_price,
                                    discount=_to_dec(item.get("discount")),
                                    taxable_value=taxable,
                                    cgst_rate=cgst_rate, cgst_amount=cgst_amt,
                                    sgst_rate=sgst_rate, sgst_amount=sgst_amt,
                                    igst_rate=igst_rate, igst_amount=igst_amt,
                                    total_amount=total_amt, confidence=0.92,
                                ))
                            except Exception as item_ex:
                                logger.warning(f"Skipping line item {i}: {item_ex}")
                        if parsed_items:
                            # Verify each line item: if description keyword is not in combined_text, reject it
                            validated_items = []
                            for item in parsed_items:
                                desc_lower = item.description.lower().strip()
                                # Only keep items whose description actually appears in the source text
                                if desc_lower and any(word in combined_text.lower() for word in desc_lower.split() if len(word) > 2):
                                    validated_items.append(item)
                                else:
                                    logger.warning(f"Discarding hallucinated line item: {item.description}")
                            
                            if validated_items:
                                invoice_data.line_items = validated_items
                                # Recalculate totals from line items to guarantee 100% mathematical consistency
                                invoice_data.total_taxable_value = sum(li.taxable_value for li in validated_items)
                                invoice_data.total_cgst = sum(li.cgst_amount for li in validated_items)
                                invoice_data.total_sgst = sum(li.sgst_amount for li in validated_items)
                                invoice_data.total_igst = sum(li.igst_amount for li in validated_items)
                                invoice_data.total_invoice_value = (
                                    invoice_data.total_taxable_value + invoice_data.total_cgst
                                    + invoice_data.total_sgst + invoice_data.total_igst
                                )
                            else:
                                invoice_data.line_items = []
            except Exception as ex:
                logger.error(f"Failed local llama extraction step: {ex}", exc_info=True)

        validation_results = gst_validator.validate(invoice_data)

        # Check duplicate invoices
        db = run_async(get_db())
        from app.services.gst_validator import ValidationResult, ValidationSeverity
        for existing_inv in db.invoices.values():
            existing_id = existing_inv.get("transaction_id")
            if existing_id and existing_id != transaction_id:
                ext_data = existing_inv.get("extracted_data") or {}
                existing_number = existing_inv.get("invoice_number") or ext_data.get("invoice_number")
                existing_supplier_gstin = ext_data.get("supplier_gstin")
                if (existing_number and invoice_data.invoice_number and str(existing_number).strip().lower() == str(invoice_data.invoice_number).strip().lower()
                        and existing_supplier_gstin and invoice_data.supplier_gstin and str(existing_supplier_gstin).strip().lower() == str(invoice_data.supplier_gstin).strip().lower()):
                    validation_results.append(ValidationResult(
                        field="invoice_number",
                        severity=ValidationSeverity.WARNING,
                        message=f"Potential duplicate: matches existing invoice {existing_number} from supplier {existing_supplier_gstin} (ID: {existing_id})",
                        expected="Unique Invoice",
                        actual=f"Duplicate of {existing_id}"
                    ))
                    break

        errors = [v for v in validation_results if v.severity == ValidationSeverity.ERROR]
        warnings = [v for v in validation_results if v.severity == ValidationSeverity.WARNING]
        overall_confidence = calculate_overall_confidence(all_page_results)

        save_validation_results(
            transaction_id, validation_results,
            overall_confidence, len(errors), len(warnings),
            invoice_data
        )

        # --- Decision: Validated or Flagged? ---
        if errors or overall_confidence < 0.85:
            update_invoice_status(transaction_id, "flagged_for_review")
        else:
            update_invoice_status(transaction_id, "validated")
            update_invoice_status(transaction_id, "inventory_sync")
            sync_result = sync_inventory(transaction_id, invoice_data.line_items)
            elapsed_ms = int((time.perf_counter() - start_time) * 1000)
            finalize_invoice(transaction_id, elapsed_ms, sync_result)
            update_invoice_status(transaction_id, "completed")

    except Exception as exc:
        logger.exception(f"Processing failed for {transaction_id}: {exc}")
        # A hard pipeline failure is a genuine error, not a soft validation flag.
        # Mark it "failed" (with the reason) so it is not mistaken for a
        # successfully-processed invoice awaiting review.
        try:
            update_invoice_status(transaction_id, "failed")
            save_error_reason(transaction_id, str(exc))
        except Exception:  # noqa: BLE001 - status/reason best-effort
            update_invoice_status(transaction_id, "flagged_for_review")


# ================================================================
#  CELERY WRAPPER — delegates to _run_pipeline()
# ================================================================
@celery_app.task(
    bind=True,
    name="app.tasks.processing.process_invoice_task",
    queue="ocr_processing",
    max_retries=2,
    default_retry_delay=30,
)
def process_invoice_task(
    self,
    transaction_id: str,
    file_path: str,
    source: str,
    user_id: str,
    original_filename: str,
    mime_type: str,
    ocr_engine_name: str = "paddle",
):
    try:
        _run_pipeline(
            transaction_id=transaction_id,
            file_path=file_path,
            source=source,
            user_id=user_id,
            original_filename=original_filename,
            mime_type=mime_type,
            ocr_engine_name=ocr_engine_name,
        )
    except Exception as exc:
        logger.exception(f"Celery task failed for {transaction_id}: {exc}")
        raise self.retry(exc=exc)
