"""
Unit Tests for Universal Tax Regime Detection, Dinar Currency Math, and LLM Arithmetic Self-Healing Engine.
"""

from app.services.tax_validator import (
    detect_tax_regime,
    audit_and_heal_arithmetic,
    validate_universal_tax_invoice,
)
from app.services.currency import detect_currency, display_symbol


def test_tax_regime_detection():
    # GST Invoice
    assert detect_tax_regime({"currency": "INR", "supplier_gstin": "27AAACA1234A1Z1"}) == "GST"
    
    # UAE / EU VAT Invoice
    assert detect_tax_regime({"currency": "AED", "tax_id": "100123456789000"}) == "VAT"
    assert detect_tax_regime({"currency": "EUR", "tax_id": "DE123456789"}) == "VAT"
    
    # Dinar VAT Invoice
    assert detect_tax_regime({"currency": "KWD", "tax_id": "KD-998877"}) == "VAT"
    
    # US Sales Tax Invoice
    assert detect_tax_regime({"currency": "USD"}) == "SALES_TAX"


def test_dinar_currency_detection():
    assert detect_currency("Total Amount: 150.500 KWD") == "KWD"
    assert detect_currency("Bahraini Dinar 45.250 BHD") == "BHD"
    assert detect_currency("Iraqi Dinar 15000 IQD") == "IQD"
    assert display_symbol("KWD") == "KWD"
    assert display_symbol("INR") == "₹"


def test_arithmetic_self_healing():
    invoice_data = {
        "currency": "KWD",
        "subtotal": 100.000,
        "tax_total": 5.000,
        "total_amount": 105.000, # Correct arithmetic
        "line_items": [
            {"description": "Item A", "quantity": 2, "unit_price": 50.000, "total_amount": 100.000}
        ]
    }
    
    validated = validate_universal_tax_invoice(invoice_data)
    assert validated["is_valid"] is True
    assert validated["tax_regime"] == "VAT"
    assert validated["overall_confidence"] >= 0.90


def test_arithmetic_minor_discrepancy_healing():
    invoice_data = {
        "currency": "INR",
        "subtotal": 500.00,
        "tax_total": 90.00,
        "total_amount": 589.98, # Minor OCR rounding discrepancy (should heal to 590.00)
        "line_items": [
            {"description": "Widget", "quantity": 5, "unit_price": 100.00, "total_amount": 500.00}
        ]
    }
    
    healed, warnings, penalty = audit_and_heal_arithmetic(invoice_data)
    assert healed["total_amount"] == 590.00
    assert any("self-healed" in w for w in warnings)
