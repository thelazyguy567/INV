import re
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from enum import Enum
from typing import Optional, List

from app.services.tax_validator import (
    validate_universal_tax_invoice,
    detect_tax_regime,
    audit_and_heal_arithmetic,
)

class GSTSupplyType(Enum):
    INTRA_STATE = "intra_state"   # CGST + SGST
    INTER_STATE = "inter_state"   # IGST
    UNION_TERRITORY = "union_territory"  # CGST + UTGST

class ValidationSeverity(Enum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"

@dataclass
class ValidationResult:
    field: str
    severity: ValidationSeverity
    message: str
    expected: Optional[str] = None
    actual: Optional[str] = None
    confidence: float = 0.0

@dataclass
class LineItem:
    sl_no: int
    description: str
    hsn_sac: str
    quantity: Decimal
    unit: str
    unit_price: Decimal
    discount: Decimal
    taxable_value: Decimal
    cgst_rate: Decimal
    cgst_amount: Decimal
    sgst_rate: Decimal
    sgst_amount: Decimal
    igst_rate: Decimal
    igst_amount: Decimal
    total_amount: Decimal
    confidence: float
    currency: str = "INR"
    tax_rate: Optional[Decimal] = None
    tax_amount: Optional[Decimal] = None

    def __post_init__(self):
        if self.tax_rate is None:
            self.tax_rate = (self.cgst_rate or Decimal("0")) + (self.sgst_rate or Decimal("0")) + (self.igst_rate or Decimal("0"))
        if self.tax_amount is None:
            self.tax_amount = (self.cgst_amount or Decimal("0")) + (self.sgst_amount or Decimal("0")) + (self.igst_amount or Decimal("0"))

@dataclass
class InvoiceData:
    supplier_name: str
    supplier_gstin: str
    supplier_address: str
    supplier_state_code: str

    recipient_name: str
    recipient_gstin: Optional[str]
    recipient_address: str
    recipient_state_code: str

    invoice_number: str
    invoice_date: str
    place_of_supply: str
    reverse_charge: bool

    line_items: List[LineItem]

    total_taxable_value: Decimal
    total_cgst: Decimal
    total_sgst: Decimal
    total_igst: Decimal
    total_invoice_value: Decimal
    currency: str = "INR"
    round_off: Decimal = Decimal('0.00')

GSTIN_PATTERN = re.compile(
    r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$"
)
HSN_PATTERN = re.compile(r"^\d{4}(\d{2})?(\d{2})?$")
SAC_PATTERN = re.compile(r"^99\d{4}$")

VALID_STATE_CODES = {
    "01", "02", "03", "04", "05", "06", "07", "08", "09", "10",
    "11", "12", "13", "14", "15", "16", "17", "18", "19", "20",
    "21", "22", "23", "24", "25", "26", "27", "28", "29", "30",
    "31", "32", "33", "34", "35", "36", "37", "38", "96", "97",
}

ROUNDING_TOLERANCE = Decimal("1.00")


def resolve_supply_type(
    supplier_state: str,
    recipient_state: str = "",
    place_of_supply: str = "",
) -> GSTSupplyType:
    """Single source of truth for intra- vs inter-state classification.

    Both the extraction pipeline (which stamps CGST/SGST vs IGST on line items)
    and the validator (which checks those stamps) MUST call this so they never
    disagree. Previously the pipeline defaulted a missing recipient state to
    intra-state while the validator treated supplier-only as inter-state, so
    every B2C / missing-GSTIN invoice was force-flagged.

    Resolution order for the recipient's state:
      1. explicit recipient_state code (from GSTIN or state field),
      2. the first two digits of place_of_supply if it looks like a state code,
      3. otherwise assume the recipient is in the supplier's state (intra-state).
    This last default matches how the pipeline stamps taxes, so a B2C invoice
    with no recipient details is treated as intra-state by both sides.
    """
    supplier_state = (supplier_state or "").strip()[:2]
    recipient_state = (recipient_state or "").strip()[:2]

    if not recipient_state and place_of_supply:
        pos = place_of_supply.strip()
        if len(pos) >= 2 and pos[:2].isdigit():
            recipient_state = pos[:2]

    # Unknown recipient state -> assume same state as supplier (intra-state).
    if not recipient_state:
        recipient_state = supplier_state

    if supplier_state and supplier_state == recipient_state:
        return GSTSupplyType.INTRA_STATE
    if not supplier_state:
        # Can't tell without a supplier state; default to intra-state so we
        # don't fabricate inter-state validation errors.
        return GSTSupplyType.INTRA_STATE
    return GSTSupplyType.INTER_STATE


def validate_gstin_checksum(gstin: str) -> bool:
    """Validate GSTIN using Luhn-like mod 36 checksum (digit 15)."""
    if not gstin or len(gstin) != 15:
        return False
    chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    total = 0
    factor = 1
    for ch in gstin[:14]:
        val = chars.find(ch.upper())
        if val == -1:
            return False
        digit = val * factor
        digit = (digit // 36) + (digit % 36)
        total += digit
        factor = 2 if factor == 1 else 1
    remainder = total % 36
    check_val = (36 - remainder) % 36
    return chars[check_val] == gstin[14].upper()

class GSTValidator:
    def validate(self, invoice: InvoiceData) -> List[ValidationResult]:
        results = []
        results.extend(self._validate_gstin(invoice))
        supply_type = self._determine_supply_type(invoice)
        results.extend(self._validate_tax_components(invoice, supply_type))
        results.extend(self._validate_hsn_sac(invoice))
        results.extend(self._validate_line_item_math(invoice))
        results.extend(self._validate_totals(invoice))
        results.extend(self._validate_invoice_number(invoice))
        return results

    def _validate_gstin(self, inv: InvoiceData) -> List[ValidationResult]:
        results = []
        if not inv.supplier_gstin:
            return results

        if not GSTIN_PATTERN.match(inv.supplier_gstin):
            results.append(ValidationResult(
                field="supplier_gstin",
                severity=ValidationSeverity.ERROR,
                message=f"Invalid GSTIN format: {inv.supplier_gstin}",
                expected="15-char alphanumeric (e.g., 27AAACR5055K1Z5)",
                actual=inv.supplier_gstin,
            ))
        else:
            state_code = inv.supplier_gstin[:2]
            if state_code not in VALID_STATE_CODES:
                results.append(ValidationResult(
                    field="supplier_gstin",
                    severity=ValidationSeverity.ERROR,
                    message=f"Invalid state code '{state_code}' in supplier GSTIN",
                ))
            
            if not validate_gstin_checksum(inv.supplier_gstin):
                results.append(ValidationResult(
                    field="supplier_gstin",
                    severity=ValidationSeverity.WARNING,
                    message=f"Supplier GSTIN checksum validation failed: {inv.supplier_gstin}",
                    actual=inv.supplier_gstin,
                ))

        if inv.recipient_gstin:
            if not GSTIN_PATTERN.match(inv.recipient_gstin):
                results.append(ValidationResult(
                    field="recipient_gstin",
                    severity=ValidationSeverity.WARNING,
                    message=f"Invalid recipient GSTIN format: {inv.recipient_gstin}",
                    actual=inv.recipient_gstin,
                ))
            else:
                if not validate_gstin_checksum(inv.recipient_gstin):
                    results.append(ValidationResult(
                        field="recipient_gstin",
                        severity=ValidationSeverity.WARNING,
                        message=f"Recipient GSTIN checksum validation failed: {inv.recipient_gstin}",
                        actual=inv.recipient_gstin,
                    ))
        return results

    def _determine_supply_type(self, inv: InvoiceData) -> GSTSupplyType:
        supplier_state = (
            inv.supplier_gstin[:2] if inv.supplier_gstin and len(inv.supplier_gstin) >= 2
            else (inv.supplier_state_code or "")
        )
        recipient_state = (
            inv.recipient_gstin[:2]
            if inv.recipient_gstin and len(inv.recipient_gstin) >= 2
            else (inv.recipient_state_code or "")
        )
        return resolve_supply_type(
            supplier_state, recipient_state, inv.place_of_supply or ""
        )

    def _validate_tax_components(
        self, inv: InvoiceData, supply_type: GSTSupplyType
    ) -> List[ValidationResult]:
        results = []
        for item in inv.line_items:
            if supply_type == GSTSupplyType.INTRA_STATE:
                if item.igst_amount > 0:
                    results.append(ValidationResult(
                        field=f"line_item_{item.sl_no}.igst",
                        severity=ValidationSeverity.ERROR,
                        message=(
                            f"Intra-state supply but IGST present on item {item.sl_no}. "
                            f"Expected CGST+SGST."
                        ),
                        expected="IGST=0",
                        actual=str(item.igst_amount),
                    ))
                if item.cgst_rate != item.sgst_rate:
                    results.append(ValidationResult(
                        field=f"line_item_{item.sl_no}.tax_rate_mismatch",
                        severity=ValidationSeverity.ERROR,
                        message=(
                            f"CGST rate ({item.cgst_rate}%) ≠ SGST rate ({item.sgst_rate}%) "
                            f"on item {item.sl_no}"
                        ),
                    ))
            elif supply_type == GSTSupplyType.INTER_STATE:
                if item.cgst_amount > 0 or item.sgst_amount > 0:
                    results.append(ValidationResult(
                        field=f"line_item_{item.sl_no}.cgst_sgst",
                        severity=ValidationSeverity.ERROR,
                        message=(
                            f"Inter-state supply but CGST/SGST present on item {item.sl_no}. "
                            f"Expected IGST only."
                        ),
                    ))
        return results

    def _validate_hsn_sac(self, inv: InvoiceData) -> List[ValidationResult]:
        results = []
        for item in inv.line_items:
            code = item.hsn_sac.strip()
            if not code:
                results.append(ValidationResult(
                    field=f"line_item_{item.sl_no}.hsn_sac",
                    severity=ValidationSeverity.WARNING,
                    message=f"Missing HSN/SAC code on item {item.sl_no}",
                ))
                continue
            is_hsn = HSN_PATTERN.match(code)
            is_sac = SAC_PATTERN.match(code)
            if not is_hsn and not is_sac:
                results.append(ValidationResult(
                    field=f"line_item_{item.sl_no}.hsn_sac",
                    severity=ValidationSeverity.WARNING,
                    message=f"Invalid HSN/SAC format '{code}' on item {item.sl_no}",
                    expected="4/6/8-digit HSN or 6-digit SAC (99xxxx)",
                    actual=code,
                ))
        return results

    def _validate_line_item_math(self, inv: InvoiceData) -> List[ValidationResult]:
        results = []
        for item in inv.line_items:
            expected_taxable = (item.quantity * item.unit_price) - item.discount
            diff = abs(expected_taxable - item.taxable_value)
            if diff > ROUNDING_TOLERANCE:
                results.append(ValidationResult(
                    field=f"line_item_{item.sl_no}.taxable_value",
                    severity=ValidationSeverity.ERROR,
                    message=(
                        f"Taxable value mismatch on item {item.sl_no}: "
                        f"expected ₹{expected_taxable}, got ₹{item.taxable_value}"
                    ),
                    expected=str(expected_taxable),
                    actual=str(item.taxable_value),
                    confidence=item.confidence,
                ))

            if item.cgst_rate > 0:
                expected_cgst = (item.taxable_value * item.cgst_rate / 100).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                if abs(expected_cgst - item.cgst_amount) > ROUNDING_TOLERANCE:
                    results.append(ValidationResult(
                        field=f"line_item_{item.sl_no}.cgst_amount",
                        severity=ValidationSeverity.ERROR,
                        message=(
                            f"CGST mismatch on item {item.sl_no}: "
                            f"expected ₹{expected_cgst}, got ₹{item.cgst_amount}"
                        ),
                        expected=str(expected_cgst),
                        actual=str(item.cgst_amount),
                    ))

            if item.sgst_rate > 0:
                expected_sgst = (item.taxable_value * item.sgst_rate / 100).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                if abs(expected_sgst - item.sgst_amount) > ROUNDING_TOLERANCE:
                    results.append(ValidationResult(
                        field=f"line_item_{item.sl_no}.sgst_amount",
                        severity=ValidationSeverity.ERROR,
                        message=(
                            f"SGST mismatch on item {item.sl_no}: "
                            f"expected ₹{expected_sgst}, got ₹{item.sgst_amount}"
                        ),
                        expected=str(expected_sgst),
                        actual=str(item.sgst_amount),
                    ))

            if item.igst_rate > 0:
                expected_igst = (item.taxable_value * item.igst_rate / 100).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                if abs(expected_igst - item.igst_amount) > ROUNDING_TOLERANCE:
                    results.append(ValidationResult(
                        field=f"line_item_{item.sl_no}.igst_amount",
                        severity=ValidationSeverity.ERROR,
                        message=(
                            f"IGST mismatch on item {item.sl_no}: "
                            f"expected ₹{expected_igst}, got ₹{item.igst_amount}"
                        ),
                        expected=str(expected_igst),
                        actual=str(item.igst_amount),
                    ))
        return results

    def _validate_totals(self, inv: InvoiceData) -> List[ValidationResult]:
        results = []
        sum_taxable = sum(i.taxable_value for i in inv.line_items)
        sum_cgst = sum(i.cgst_amount for i in inv.line_items)
        sum_sgst = sum(i.sgst_amount for i in inv.line_items)
        sum_igst = sum(i.igst_amount for i in inv.line_items)
        sum_total = sum_taxable + sum_cgst + sum_sgst + sum_igst

        if abs(sum_taxable - inv.total_taxable_value) > ROUNDING_TOLERANCE:
            results.append(ValidationResult(
                field="total_taxable_value",
                severity=ValidationSeverity.ERROR,
                message=(
                    f"Total taxable value mismatch: "
                    f"sum of items = ₹{sum_taxable}, "
                    f"invoice total = ₹{inv.total_taxable_value}"
                ),
                expected=str(sum_taxable),
                actual=str(inv.total_taxable_value),
            ))

        grand_total_diff = abs(sum_total - (inv.total_invoice_value - inv.round_off))
        if grand_total_diff > ROUNDING_TOLERANCE:
            results.append(ValidationResult(
                field="total_invoice_value",
                severity=ValidationSeverity.ERROR,
                message=(
                    f"Grand total mismatch: computed ₹{sum_total}, "
                    f"invoice states ₹{inv.total_invoice_value} "
                    f"(round-off: ₹{inv.round_off})"
                ),
                expected=str(sum_total),
                actual=str(inv.total_invoice_value),
            ))
        return results

    def _validate_invoice_number(self, inv: InvoiceData) -> List[ValidationResult]:
        results = []
        if len(inv.invoice_number) > 16:
            results.append(ValidationResult(
                field="invoice_number",
                severity=ValidationSeverity.WARNING,
                message=f"Invoice number exceeds 16-char limit: '{inv.invoice_number}'",
            ))
        if not re.search(r"[A-Za-z0-9]", inv.invoice_number):
            results.append(ValidationResult(
                field="invoice_number",
                severity=ValidationSeverity.ERROR,
                message="Invoice number contains no alphanumeric characters",
            ))
        return results
