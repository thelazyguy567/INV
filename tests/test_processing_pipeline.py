import pytest
from unittest.mock import patch, MagicMock
from decimal import Decimal
from app.tasks.processing import process_invoice_task
from app.api.dependencies import get_db

@pytest.mark.asyncio
async def test_full_processing_pipeline():
    """
    Integration test validating the end-to-end flow:
    Classify -> Extract -> Validate -> Sync Inventory
    """
    transaction_id = "test-pipeline-uuid"
    file_path = "dummy.pdf"
    
    # 1. Mock document classification (mocking pdfplumber open)
    mock_classification = MagicMock()
    mock_classification.doc_type.value = "native_digital"
    mock_classification.image_pages = []
    mock_classification.digital_pages = [1]
    
    # 2. Mock pdfplumber extracted page text and table structure
    mock_page = MagicMock()
    mock_page.chars = [MagicMock()] * 50  # More than threshold
    mock_page.width = 612
    mock_page.height = 792
    mock_page.images = []
    mock_page.extract_text.return_value = (
        "TATA STEEL LTD\n"
        "GSTIN: 27AAACR5055K1Z5\n"
        "Invoice No: GST/2026/0042\n"
        "Date: 2026-07-06\n"
        "Bill To: RECIPIENT INDUSTRIAL PVT LTD\n"
        "GSTIN: 27BBBCR9087H1Z4\n"
    )
    mock_page.extract_tables.return_value = [
        [
            ["S.No", "Description", "HSN", "Qty", "Price", "Taxable", "GST", "Total"],
            ["1", "Steel Rods Grade A", "7214", "10", "500.00", "5000.00", "18%", "5900.00"]
        ]
    ]
    mock_page.extract_words.return_value = [
        {"text": "TATA", "x0": 50, "top": 50, "x1": 80, "bottom": 60}
    ]

    mock_pdf = MagicMock()
    mock_pdf.pages = [mock_page]
    mock_pdf.__enter__.return_value = mock_pdf

    # Patching dependencies
    with patch("pdfplumber.open", return_value=mock_pdf), \
         patch("app.tasks.processing.update_inventory_from_invoice", return_value={
             "invoice_id": transaction_id,
             "updates": [{"item": "Steel Rods Grade A", "delta": "10"}],
             "created": [],
             "errors": [],
             "summary": {"items_updated": 1, "items_created": 0, "errors": 0}
         }) as mock_inv_sync:

        # Force initialize mock DB
        db = await get_db()
        db.invoices[transaction_id] = {
            "transaction_id": transaction_id,
            "status": "received",
            "current_state": "RECEIVED",
            "created_at": "2026-07-06T18:12:25"
        }

        # Run pipeline task synchronously
        process_invoice_task(
            transaction_id=transaction_id,
            file_path=file_path,
            source="desktop",
            user_id="test-user-id",
            original_filename="invoice.pdf",
            mime_type="application/pdf"
        )

        # Assertions
        assert transaction_id in db.invoices
        invoice = db.invoices[transaction_id]
        
        # Verify status transitions through the pipeline completed successfully
        assert invoice["status"] == "completed"
        assert invoice["validation_errors"] == 0
        assert invoice["inventory_synced"] is True
        assert invoice["sync_result"]["summary"]["items_updated"] == 1
        
        # Check overall confidence score
        assert invoice["overall_confidence"] == 1.0
