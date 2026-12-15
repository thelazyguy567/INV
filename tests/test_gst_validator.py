import pytest
from decimal import Decimal
from app.services.gst_validator import GSTValidator, InvoiceData, LineItem, ValidationSeverity

def test_valid_gst_invoice():
    validator = GSTValidator()
    
    # Correct intra-state invoice
    inv = InvoiceData(
        supplier_name="TATA STEEL LTD",
        supplier_gstin="27AAACR5055K1Z5", # State code 27
        supplier_address="Mumbai Yard",
        supplier_state_code="27",
        recipient_name="RECIPIENT INDUSTRIAL PVT LTD",
        recipient_gstin="27BBBCR9087H1Z4", # State code 27 (Intra-state)
        recipient_address="Pune Plant",
        recipient_state_code="27",
        invoice_number="GST/2026/0042",
        invoice_date="2026-07-06",
        place_of_supply="Maharashtra",
        reverse_charge=False,
        line_items=[
            LineItem(
                sl_no=1,
                description="Steel Rods Grade A",
                hsn_sac="7214",
                quantity=Decimal("10"),
                unit="Nos",
                unit_price=Decimal("500.00"),
                discount=Decimal("0.00"),
                taxable_value=Decimal("5000.00"),
                cgst_rate=Decimal("9.00"),
                cgst_amount=Decimal("450.00"),
                sgst_rate=Decimal("9.00"),
                sgst_amount=Decimal("450.00"),
                igst_rate=Decimal("0.00"),
                igst_amount=Decimal("0.00"),
                total_amount=Decimal("5900.00"),
                confidence=0.95
            )
        ],
        total_taxable_value=Decimal("5000.00"),
        total_cgst=Decimal("450.00"),
        total_sgst=Decimal("450.00"),
        total_igst=Decimal("0.00"),
        total_invoice_value=Decimal("5900.00"),
        round_off=Decimal("0.00")
    )
    
    results = validator.validate(inv)
    # Filter only errors (severity == ERROR)
    errors = [r for r in results if r.severity == ValidationSeverity.ERROR]
    assert len(errors) == 0, f"Expected no errors, got: {errors}"

def test_invalid_gstin_format():
    validator = GSTValidator()
    
    inv = InvoiceData(
        supplier_name="TATA STEEL LTD",
        supplier_gstin="INVALID_GSTIN", # Invalid
        supplier_address="Mumbai Yard",
        supplier_state_code="27",
        recipient_name="RECIPIENT INDUSTRIAL",
        recipient_gstin=None,
        recipient_address="Pune Plant",
        recipient_state_code="27",
        invoice_number="GST-42",
        invoice_date="2026-07-06",
        place_of_supply="Maharashtra",
        reverse_charge=False,
        line_items=[
            LineItem(
                sl_no=1,
                description="Steel Rods Grade A",
                hsn_sac="7214",
                quantity=Decimal("10"),
                unit="Nos",
                unit_price=Decimal("500.00"),
                discount=Decimal("0.00"),
                taxable_value=Decimal("5000.00"),
                cgst_rate=Decimal("9.00"),
                cgst_amount=Decimal("450.00"),
                sgst_rate=Decimal("9.00"),
                sgst_amount=Decimal("450.00"),
                igst_rate=Decimal("0.00"),
                igst_amount=Decimal("0.00"),
                total_amount=Decimal("5900.00"),
                confidence=0.95
            )
        ],
        total_taxable_value=Decimal("5000.00"),
        total_cgst=Decimal("450.00"),
        total_sgst=Decimal("450.00"),
        total_igst=Decimal("0.00"),
        total_invoice_value=Decimal("5900.00"),
        round_off=Decimal("0.00")
    )
    
    results = validator.validate(inv)
    errors = [r for r in results if r.severity == ValidationSeverity.ERROR and r.field == "supplier_gstin"]
    assert len(errors) > 0, "Expected GSTIN format error"

def test_line_item_math_mismatch():
    validator = GSTValidator()
    
    inv = InvoiceData(
        supplier_name="TATA STEEL LTD",
        supplier_gstin="27AAACR5055K1Z5",
        supplier_address="Mumbai Yard",
        supplier_state_code="27",
        recipient_name="RECIPIENT INDUSTRIAL",
        recipient_gstin="27BBBCR9087H1Z4",
        recipient_address="Pune Plant",
        recipient_state_code="27",
        invoice_number="GST-42",
        invoice_date="2026-07-06",
        place_of_supply="Maharashtra",
        reverse_charge=False,
        line_items=[
            LineItem(
                sl_no=1,
                description="Steel Rods Grade A",
                hsn_sac="7214",
                quantity=Decimal("10"),
                unit="Nos",
                unit_price=Decimal("500.00"),
                discount=Decimal("0.00"),
                taxable_value=Decimal("4000.00"), # Math mismatch: 10 * 500 = 5000, not 4000
                cgst_rate=Decimal("9.00"),
                cgst_amount=Decimal("450.00"),
                sgst_rate=Decimal("9.00"),
                sgst_amount=Decimal("450.00"),
                igst_rate=Decimal("0.00"),
                igst_amount=Decimal("0.00"),
                total_amount=Decimal("5900.00"),
                confidence=0.95
            )
        ],
        total_taxable_value=Decimal("4000.00"),
        total_cgst=Decimal("450.00"),
        total_sgst=Decimal("450.00"),
        total_igst=Decimal("0.00"),
        total_invoice_value=Decimal("5900.00"),
        round_off=Decimal("0.00")
    )
    
    results = validator.validate(inv)
    errors = [r for r in results if r.severity == ValidationSeverity.ERROR and "taxable_value" in r.field]
    assert len(errors) > 0, "Expected taxable value calculation error"
