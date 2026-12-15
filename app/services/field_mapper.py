import re
from decimal import Decimal
from datetime import datetime
from typing import List, Dict, Any, Tuple
from app.services.gst_validator import InvoiceData, LineItem
from app.services import currency as currency_mod

GSTIN_RE = re.compile(r"\b([0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1})\b")
DATE_RE = re.compile(
    r"\b(\d{1,2}[-/.\s]+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[-/.\s]+\d{2,4})\b"
    r"|\b(\d{1,2}[-/.\s]\d{1,2}[-/.\s]\d{2,4})\b"
    r"|\b(\d{4}[-/.\s]\d{1,2}[-/.\s]\d{1,2})\b",
    re.IGNORECASE,
)
# Context-aware date: looks for "Invoice Date", "Date:", "Dt:", "Print Date" etc. followed by a date
LABELED_DATE_RE = re.compile(
    r"(?:invoice\s*date|date\s*of\s*issue|date\s*:|dt\s*:|print\s*date|billing\s*date)"
    r"[:\s.,-]*"
    r"(\d{1,2}[-/.\s]+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[-/.\s]+\d{2,4}"
    r"|\d{1,2}[-/.\s]\d{1,2}[-/.\s]\d{2,4}"
    r"|\d{4}[-/.\s]\d{1,2}[-/.\s]\d{1,2})",
    re.IGNORECASE,
)
NUMBER_RE = re.compile(
    r"(?:invoice\s*no\.?\s*:?\s*#?\s*|inv\.?\s*no\.?\s*:?\s*#?\s*|invoice\s*number\s*:?\s*#?\s*|bill\s*no\.?\s*:?\s*#?\s*)([A-Za-z0-9/._-]+(?:\s*[A-Za-z0-9/._-]+)?)",
    re.IGNORECASE,
)
# Common company suffixes/keywords for smarter supplier name extraction from OCR text
_COMPANY_KEYWORDS_RE = re.compile(
    r"\b(?:pvt|private|ltd|limited|llp|llc|inc|corp|corporation|enterprise|enterprises|"
    r"traders|trading|industries|agency|co\b|company|freight|tools|supplies|solutions|"
    r"services|international|exports|imports)\b",
    re.IGNORECASE,
)

def parse_to_invoice_data(pages_results: List[Dict[str, Any]]) -> InvoiceData:
    """
    Parses OCR / Text extraction results into an InvoiceData structure.
    Uses regex patterns and table parsing heuristics.
    """
    # Combine text from all pages
    combined_text = ""
    tables_found = []
    
    for page in pages_results:
        # raw_text/text can be stored as None (e.g. pdfplumber's extract_text()
        # returns None for a page with no extractable text). `.get(k, default)`
        # returns that stored None, so coerce explicitly to avoid None + str.
        combined_text += (page.get("raw_text") or page.get("text") or "") + "\n"
        page_tables = page.get("tables", [])
        if page_tables:
            tables_found.extend(page_tables)

    # Detect Currency via the unified currency module (broad ISO/symbol support).
    currency = currency_mod.detect_currency(combined_text, default="INR")

    # 1. Extract GSTINs whenever the pattern appears — decoupled from currency so
    #    a GST invoice priced in USD/AED still gets its GSTIN captured.
    gstins = GSTIN_RE.findall(combined_text)
    supplier_gstin = gstins[0] if len(gstins) > 0 else ""
    recipient_gstin = gstins[1] if len(gstins) > 1 else None

    # 2. Extract Invoice Number
    inv_num_match = NUMBER_RE.search(combined_text)
    invoice_number = inv_num_match.group(1).strip() if inv_num_match else ""

    # 3. Extract Invoice Date — prefer labeled matches ("Invoice Date: 22/07/2025")
    invoice_date = ""
    labeled_date_match = LABELED_DATE_RE.search(combined_text)
    if labeled_date_match:
        invoice_date = labeled_date_match.group(1).strip()
    if not invoice_date:
        date_match = DATE_RE.search(combined_text)
        if date_match:
            invoice_date = (date_match.group(1) or date_match.group(2) or date_match.group(3) or "").strip()

    # 4. Supplier/Recipient Names — smarter extraction for OCR text
    lines = [l.strip() for l in combined_text.split("\n") if l.strip() and len(l.strip()) > 2]
    supplier_name = ""
    # First try: find a line containing company indicators (Ltd, Pvt, etc.)
    for line in lines[:15]:  # search first 15 lines
        if _COMPANY_KEYWORDS_RE.search(line) and len(line) > 4:
            supplier_name = line
            break
    # Fallback: first line that's > 4 chars and isn't just a label/number
    if not supplier_name:
        for line in lines[:10]:
            if len(line) > 4 and not re.match(r'^(invoice|tax\s*invoice|original|bill|date|gstin|page|retail\s*invoice|proforma|credit\s*note|debit\s*note)\b', line, re.IGNORECASE):
                supplier_name = line
                break
    if not supplier_name and lines:
        supplier_name = lines[0]

    recipient_name = ""
    for i, line in enumerate(lines):
        if "to:" in line.lower() or "bill to" in line.lower() or "consignee" in line.lower():
            if i + 1 < len(lines):
                recipient_name = lines[i+1]
                break


    # 5. Extract Line Items
    line_items: List[LineItem] = []
    
    # Process tables if found
    if tables_found:
        # Check if table has rows
        table = tables_found[0]
        # In mock or digital mode, table could be a list of lists (pdfplumber) or dict (ocr)
        rows = []
        if isinstance(table, list):
            rows = table
        elif isinstance(table, dict) and "cells" in table:
            # Reconstruct grid from cells.
            # Cells may be plain dicts (from GLM pdfplumber fallback) OR
            # dataclass TableCell objects (from PaddleOCR path) — handle both.
            max_r = table["rows"]
            max_c = table["cols"]
            grid = [["" for _ in range(max_c)] for _ in range(max_r)]
            for cell in table["cells"]:
                if isinstance(cell, dict):
                    r = cell.get("row", 0)
                    c = cell.get("col", 0)
                    t = cell.get("text", "")
                else:
                    r = getattr(cell, "row", 0)
                    c = getattr(cell, "col", 0)
                    t = getattr(cell, "text", "")
                if r < max_r and c < max_c:
                    grid[r][c] = t
            rows = grid

        # Parse rows
        sl_no = 1
        for row in rows:
            # Skip header rows
            if not row or any(h in str(row[0]).lower() for h in ["sl", "s.no", "serial", "item", "particulars", "description"]):
                continue
            
            # Simple column parsing heuristics:
            # [sl, desc, hsn, qty, rate, taxable, gst_rate, total]
            try:
                desc = str(row[1]).strip() if len(row) > 1 and row[1] else ""
                hsn = str(row[2]).strip() if len(row) > 2 and row[2] else ""
                qty_str = re.sub(r"[^\d.]", "", str(row[3])) if len(row) > 3 and row[3] else ""
                price_str = re.sub(r"[^\d.]", "", str(row[4])) if len(row) > 4 and row[4] else ""

                # Skip rows that carry no usable quantity/price — do not invent values.
                if not qty_str or not price_str:
                    continue
                qty = Decimal(qty_str)
                price = Decimal(price_str)
                
                taxable = qty * price
                
                # Check row cells for explicit tax rate (e.g., 18%, 12%, 5%, 28%, 0%)
                detected_tax_rate = None
                for cell in row:
                    c_str = str(cell or "").strip()
                    pct_match = re.search(r"\b(\d+(?:\.\d+)?)\s*%", c_str)
                    if pct_match:
                        try:
                            rate_val = Decimal(pct_match.group(1))
                            if Decimal("0.00") <= rate_val <= Decimal("50.00"):
                                detected_tax_rate = rate_val
                                break
                        except Exception:
                            pass
                
                if detected_tax_rate is None:
                    # Search text for tax rate hint (e.g. GST 12% or 5% or 18% or 28%)
                    text_rate_match = re.search(r"(?:gst|vat|tax)\s*@?\s*(\d+(?:\.\d+)?)\s*%", combined_text, re.IGNORECASE)
                    if text_rate_match:
                        try:
                            detected_tax_rate = Decimal(text_rate_match.group(1))
                        except Exception:
                            detected_tax_rate = Decimal("18.00")
                    else:
                        detected_tax_rate = Decimal("18.00")

                if currency == "INR":
                    cgst_rate = detected_tax_rate / Decimal("2.00")
                    sgst_rate = detected_tax_rate / Decimal("2.00")
                    cgst = taxable * (cgst_rate / Decimal("100.00"))
                    sgst = taxable * (sgst_rate / Decimal("100.00"))
                else:
                    cgst = Decimal("0.00")
                    sgst = Decimal("0.00")
                    cgst_rate = Decimal("0.00")
                    sgst_rate = Decimal("0.00")
                total = taxable + cgst + sgst
                
                line_items.append(LineItem(
                    sl_no=sl_no,
                    description=desc,
                    hsn_sac=hsn,
                    quantity=qty,
                    unit="Nos",
                    unit_price=price,
                    discount=Decimal("0.00"),
                    taxable_value=taxable,
                    cgst_rate=cgst_rate,
                    cgst_amount=cgst,
                    sgst_rate=sgst_rate,
                    sgst_amount=sgst,
                    igst_rate=Decimal("0.00"),
                    igst_amount=Decimal("0.00"),
                    total_amount=total,
                    confidence=0.95
                ))
                sl_no += 1
            except Exception:
                continue

    # Fallback default item if none parsed - REMOVED (do not populate fake data)
    pass

    # Calculate Totals
    total_taxable = sum(item.taxable_value for item in line_items)
    total_cgst = sum(item.cgst_amount for item in line_items)
    total_sgst = sum(item.sgst_amount for item in line_items)
    total_igst = sum(item.igst_amount for item in line_items)
    total_invoice = total_taxable + total_cgst + total_sgst + total_igst

    return InvoiceData(
        supplier_name=supplier_name,
        supplier_gstin=supplier_gstin,
        supplier_address="",
        supplier_state_code=supplier_gstin[:2] if len(supplier_gstin) >= 2 else "",
        recipient_name=recipient_name,
        recipient_gstin=recipient_gstin,
        recipient_address="",
        recipient_state_code=recipient_gstin[:2] if recipient_gstin and len(recipient_gstin) >= 2 else "",
        invoice_number=invoice_number,
        invoice_date=invoice_date,
        place_of_supply="",
        reverse_charge=False,
        line_items=line_items,
        total_taxable_value=total_taxable,
        total_cgst=total_cgst,
        total_sgst=total_sgst,
        total_igst=total_igst,
        total_invoice_value=total_invoice,
        currency=currency,
        round_off=Decimal("0.00")
    )
