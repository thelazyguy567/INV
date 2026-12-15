from fastapi import APIRouter, UploadFile, File, Form, Depends, HTTPException, BackgroundTasks
from fastapi import status as http_status
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool
import uuid
import os
from datetime import datetime
import logging
from app.api.dependencies import get_current_user, get_db, User
from app.tasks.processing import _run_pipeline

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/invoices", tags=["ingestion"])

ALLOWED_MIME_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/tiff",
}
MAX_FILE_SIZE_MB = 25

# Portable upload dir derived from the project root (overridable via env).
_BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
UPLOAD_DIR = os.environ.get("INV_UPLOAD_DIR", os.path.join(_BASE_DIR, "uploads"))
os.makedirs(UPLOAD_DIR, exist_ok=True)

# Cache Redis availability so every upload doesn't pay a 500ms socket probe.
# Redis state doesn't change mid-run (it's either up or not when the server
# starts), so checking once is sufficient for the process lifetime.
_redis_available: bool | None = None


def _check_redis() -> bool:
    """Synchronous Redis probe — run in a thread, never on the event loop."""
    import socket
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(0.5)
        s.connect(("127.0.0.1", 6379))
        s.close()
        return True
    except Exception:
        return False


async def _redis_is_available() -> bool:
    """Return (cached) Redis availability, probing off the event loop."""
    global _redis_available
    if _redis_available is None:
        _redis_available = await run_in_threadpool(_check_redis)
    return _redis_available

async def save_raw_file(contents: bytes, filename: str, transaction_id: str) -> str:
    ext = os.path.splitext(filename)[1]
    if not ext:
        ext = ".pdf"
    dest_path = os.path.join(UPLOAD_DIR, f"{transaction_id}{ext}")
    with open(dest_path, "wb") as f:
        f.write(contents)
    return dest_path


@router.post("/upload", status_code=http_status.HTTP_202_ACCEPTED)
async def upload_invoice(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    source: str = Form(...),
    ocr_engine_name: str = Form("hybrid"),
    current_user: User = Depends(get_current_user),
    db=Depends(get_db),
):
    if source not in ("mobile", "desktop"):
        source = "desktop"

    if ocr_engine_name in ("nanbeige", "nanbeige-3b"):
        ocr_engine_name = "hybrid"
    elif ocr_engine_name not in ("hybrid", "paddle", "glm"):
        ocr_engine_name = "hybrid"

    # Some browsers send a generic content-type; fall back to the file extension.
    content_type = file.content_type
    _ext = os.path.splitext(file.filename or "")[1].lower()
    _EXT_TO_MIME = {
        ".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".png": "image/png", ".webp": "image/webp", ".tif": "image/tiff", ".tiff": "image/tiff",
    }
    if content_type not in ALLOWED_MIME_TYPES and _ext in _EXT_TO_MIME:
        content_type = _EXT_TO_MIME[_ext]

    if content_type not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "unsupported_format",
                "allowed": list(ALLOWED_MIME_TYPES),
                "received": file.content_type,
            },
        )

    contents = await file.read()
    if not contents:
        raise HTTPException(status_code=422, detail="Uploaded file is empty")
    size_mb = len(contents) / (1024 * 1024)
    if size_mb > MAX_FILE_SIZE_MB:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds {MAX_FILE_SIZE_MB}MB limit ({size_mb:.1f}MB)",
        )

    transaction_id = str(uuid.uuid4())
    raw_path = await save_raw_file(
        contents=contents,
        filename=file.filename or "upload.pdf",
        transaction_id=transaction_id,
    )

    # Store initial record
    db.invoices[transaction_id] = {
        "transaction_id": transaction_id,
        "status": "received",
        "created_at": datetime.utcnow().isoformat(),
        "source": source,
        "ocr_engine": ocr_engine_name,
        "original_filename": file.filename,
        "raw_file_path": raw_path,
        "user_id": current_user.id,
        "processing_latency_ms": 0,
        "overall_confidence": 0.0,
        "validation_errors": 0,
        "validation_warnings": 0,
        "validation_results": [],
        "metadata": None,
    }

    use_celery = await _redis_is_available()

    if use_celery:
        try:
            from app.tasks.processing import process_invoice_task
            await run_in_threadpool(
                process_invoice_task.delay,
                transaction_id=transaction_id,
                file_path=raw_path,
                source=source,
                user_id=str(current_user.id),
                original_filename=file.filename,
                mime_type=content_type,
                ocr_engine_name=ocr_engine_name,
            )
            logger.info(f"Dispatched invoice {transaction_id} to Celery queue.")
        except Exception as e:
            logger.warning(f"Celery dispatch failed ({e}), falling back to BackgroundTasks.")
            use_celery = False

    if not use_celery:
        logger.info(f"Using FastAPI BackgroundTasks for invoice {transaction_id} (Redis/Celery down).")
        background_tasks.add_task(
            _run_pipeline,
            transaction_id=transaction_id,
            file_path=raw_path,
            source=source,
            user_id=str(current_user.id),
            original_filename=file.filename,
            mime_type=content_type,
            ocr_engine_name=ocr_engine_name,
        )

    return {
        "transaction_id": transaction_id,
        "status": "processing",
        "message": "Invoice queued for extraction",
        "polling_url": f"/api/v1/invoices/{transaction_id}/status",
        "estimated_time_seconds": 8 if source == "desktop" else 5,
    }


@router.get("/{transaction_id}/status")
async def get_invoice_status(
    transaction_id: str,
    db=Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if transaction_id not in db.invoices:
        raise HTTPException(status_code=404, detail="Invoice not found")
    invoice = db.invoices[transaction_id]
    extracted = invoice.get("extracted_data") or {}
    # Build line_items list from extracted data
    raw_items = extracted.get("line_items") or []
    line_items = []
    for item in raw_items:
        if isinstance(item, dict):
            line_items.append(item)

    return {
        "transaction_id": transaction_id,
        "status": invoice.get("status"),
        "current_state": (invoice.get("status") or "").upper(),
        "processing_latency_ms": invoice.get("processing_latency_ms", 0),
        # Confidence — prefer float, fall back to confidence_score alias
        "overall_confidence": invoice.get("overall_confidence"),
        "confidence_score": invoice.get("overall_confidence", 0.0),
        "validation_errors": invoice.get("validation_errors", 0),
        "validation_warnings": invoice.get("validation_warnings", 0),
        "validation_results": invoice.get("validation_results", []),
        "created_at": invoice.get("created_at"),
        # --- Extracted invoice fields ---
        "supplier_name": invoice.get("supplier_name") or extracted.get("supplier_name"),
        "supplier_gstin": extracted.get("supplier_gstin"),
        "supplier_address": extracted.get("supplier_address"),
        "recipient_name": extracted.get("recipient_name"),
        "recipient_gstin": extracted.get("recipient_gstin"),
        "invoice_number": invoice.get("invoice_number") or extracted.get("invoice_number"),
        "invoice_date": extracted.get("invoice_date"),
        "place_of_supply": extracted.get("place_of_supply"),
        "currency": invoice.get("currency") or extracted.get("currency"),
        "total_value": invoice.get("total_value"),
        "total_taxable_value": extracted.get("total_taxable_value"),
        "total_cgst": extracted.get("total_cgst"),
        "total_sgst": extracted.get("total_sgst"),
        "total_igst": extracted.get("total_igst"),
        "total_invoice_value": extracted.get("total_invoice_value"),
        "round_off": extracted.get("round_off"),
        "line_items": line_items,
        # --- Source metadata ---
        "source": invoice.get("source"),
        "ocr_engine": invoice.get("ocr_engine"),
        "original_filename": invoice.get("original_filename"),
        "error_reason": invoice.get("error_reason"),
    }


@router.get("/{transaction_id}/file")
async def get_invoice_file(
    transaction_id: str,
    db=Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if transaction_id not in db.invoices:
        raise HTTPException(status_code=404, detail="Invoice not found")
    file_path = db.invoices[transaction_id].get("raw_file_path")
    if not file_path or not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="File not found on server")
    
    ext = os.path.splitext(file_path)[1].lower()
    _EXT_TO_MIME = {
        ".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".png": "image/png", ".webp": "image/webp", ".tif": "image/tiff", ".tiff": "image/tiff",
    }
    media_type = _EXT_TO_MIME.get(ext, "application/octet-stream")
    
    return FileResponse(
        file_path,
        media_type=media_type,
        headers={"Content-Disposition": f"inline; filename={os.path.basename(file_path)}"}
    )


@router.get("/{transaction_id}")
async def get_invoice(
    transaction_id: str,
    db=Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if transaction_id not in db.invoices:
        raise HTTPException(status_code=404, detail="Invoice not found")
    return db.invoices[transaction_id]


@router.delete("/{transaction_id}", status_code=http_status.HTTP_200_OK)
async def delete_invoice(
    transaction_id: str,
    db=Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if transaction_id not in db.invoices:
        raise HTTPException(status_code=404, detail="Invoice not found")

    invoice = db.invoices.pop(transaction_id)

    # Also delete the raw file from disk
    raw_path = invoice.get("raw_file_path")
    if raw_path and os.path.exists(raw_path):
        try:
            os.remove(raw_path)
        except Exception as e:
            logger.warning(f"Could not delete file {raw_path}: {e}")

    return {"message": "Invoice deleted", "transaction_id": transaction_id}


@router.post("/{transaction_id}/reprocess", status_code=http_status.HTTP_202_ACCEPTED)
async def reprocess_invoice(
    transaction_id: str,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db=Depends(get_db),
):
    if transaction_id not in db.invoices:
        raise HTTPException(status_code=404, detail="Invoice not found")
    invoice = db.invoices[transaction_id]
    
    invoice["status"] = "processing"
    invoice["overall_confidence"] = 0.0
    invoice["validation_errors"] = 0
    invoice["validation_warnings"] = 0
    invoice["validation_results"] = []
    
    raw_path = invoice.get("raw_file_path")
    source = invoice.get("source", "desktop")
    ocr_engine_name = invoice.get("ocr_engine", "hybrid")
    original_filename = invoice.get("original_filename", "invoice.pdf")
    
    _ext = os.path.splitext(original_filename)[1].lower()
    _EXT_TO_MIME = {
        ".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".png": "image/png", ".webp": "image/webp", ".tif": "image/tiff", ".tiff": "image/tiff",
    }
    content_type = _EXT_TO_MIME.get(_ext, "application/pdf")

    use_celery = await _redis_is_available()
    if use_celery:
        try:
            from app.tasks.processing import process_invoice_task
            await run_in_threadpool(
                process_invoice_task.delay,
                transaction_id=transaction_id,
                file_path=raw_path,
                source=source,
                user_id=str(current_user.id),
                original_filename=original_filename,
                mime_type=content_type,
                ocr_engine_name=ocr_engine_name,
            )
            logger.info(f"Dispatched reprocess task for {transaction_id} to Celery.")
        except Exception as e:
            logger.warning(f"Celery reprocess dispatch failed ({e}), falling back.")
            use_celery = False
            
    if not use_celery:
        from app.tasks.processing import _run_pipeline
        background_tasks.add_task(
            _run_pipeline,
            transaction_id=transaction_id,
            file_path=raw_path,
            source=source,
            user_id=str(current_user.id),
            original_filename=original_filename,
            mime_type=content_type,
            ocr_engine_name=ocr_engine_name,
        )
        
    return {
        "transaction_id": transaction_id,
        "status": "processing",
        "message": "Reprocessing started"
    }


from pydantic import BaseModel
from typing import Optional, List

class InvoiceUpdatePayload(BaseModel):
    invoice_number: Optional[str] = None
    invoice_date: Optional[str] = None
    supplier_name: Optional[str] = None
    supplier_gstin: Optional[str] = None
    currency: Optional[str] = None
    subtotal: Optional[float] = None
    tax_total: Optional[float] = None
    total_invoice_value: Optional[float] = None
    line_items: Optional[List[dict]] = None

@router.put("/{transaction_id}")
async def update_invoice(
    transaction_id: str,
    payload: InvoiceUpdatePayload,
    db=Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if transaction_id not in db.invoices:
        raise HTTPException(status_code=404, detail="Invoice not found")

    invoice = db.invoices[transaction_id]
    extracted = invoice.get("extracted_data") or {}

    if payload.invoice_number is not None:
        invoice["invoice_number"] = payload.invoice_number
        extracted["invoice_number"] = payload.invoice_number
    if payload.invoice_date is not None:
        invoice["invoice_date"] = payload.invoice_date
        extracted["invoice_date"] = payload.invoice_date
    if payload.supplier_name is not None:
        invoice["supplier_name"] = payload.supplier_name
        extracted["supplier_name"] = payload.supplier_name
    if payload.supplier_gstin is not None:
        invoice["supplier_gstin"] = payload.supplier_gstin
        extracted["supplier_gstin"] = payload.supplier_gstin
    if payload.currency is not None:
        invoice["currency"] = payload.currency
        extracted["currency"] = payload.currency
    if payload.total_invoice_value is not None:
        invoice["total_value"] = f"{payload.currency or invoice.get('currency', 'INR')} {payload.total_invoice_value:.2f}"
        extracted["total_invoice_value"] = payload.total_invoice_value
    if payload.subtotal is not None:
        invoice["subtotal"] = payload.subtotal
        extracted["total_taxable_value"] = payload.subtotal
    if payload.tax_total is not None:
        invoice["tax_total"] = payload.tax_total
        extracted["total_cgst"] = payload.tax_total / 2.0
        extracted["total_sgst"] = payload.tax_total / 2.0
        extracted["tax_total"] = payload.tax_total
    if payload.line_items is not None:
        extracted["line_items"] = payload.line_items

    invoice["extracted_data"] = extracted
    invoice["status"] = "completed"
    invoice["validation_errors"] = 0

    # Trigger inventory sync
    if payload.line_items:
        from app.services.inventory_updater import update_inventory_from_invoice
        await update_inventory_from_invoice(db, transaction_id, payload.line_items)
        invoice["inventory_synced"] = True

    return {"message": "Invoice updated and verified", "transaction_id": transaction_id, "status": "completed"}
