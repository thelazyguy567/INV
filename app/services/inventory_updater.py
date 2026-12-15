from decimal import Decimal
from datetime import datetime
from typing import Optional, List, Dict, Any
import logging

logger = logging.getLogger(__name__)

async def update_inventory_from_invoice(
    db_session,
    invoice_id: str,
    line_items: List[Any],
    transaction_type: str = "purchase",
) -> Dict[str, Any]:
    """
    Automatically updates inventory quantities based on validated invoice line items.
    """
    updates = []
    created = []
    errors = []

    for raw in line_items:
        desc = _get_field(raw, "description", "name", default="Item")
        hsn = _get_field(raw, "hsn_sac", "hsn", default="")
        try:
            qty = float(_get_field(raw, "quantity", default=1))
        except (ValueError, TypeError):
            qty = 1.0
        unit = str(_get_field(raw, "unit", default="Nos"))
        try:
            price = float(_get_field(raw, "unit_price", "rate", default=0))
        except (ValueError, TypeError):
            price = 0.0

        try:
            # Check if executing with a MockDatabase or PersistentDatabase
            if not hasattr(db_session, "execute") or hasattr(db_session, "invoices"):
                if not hasattr(db_session, "inventory_items"):
                    setattr(db_session, "inventory_items", {})
                inv_dict = getattr(db_session, "inventory_items")
                key = (hsn, _normalize(desc))
                multiplier = 1 if transaction_type == "purchase" else -1
                if key in inv_dict:
                    existing = inv_dict[key]
                    new_qty = existing["current_quantity"] + (qty * multiplier)
                    existing["current_quantity"] = new_qty
                    existing["last_purchase_price"] = price
                    existing["last_invoice_id"] = invoice_id
                    existing["last_updated"] = datetime.utcnow()
                    updates.append({
                        "item": desc,
                        "hsn": hsn,
                        "previous_qty": str(new_qty - (qty * multiplier)),
                        "new_qty": str(new_qty),
                        "delta": str(qty * multiplier),
                    })
                else:
                    inv_dict[key] = {
                        "hsn_code": hsn,
                        "normalized_name": _normalize(desc),
                        "description": desc,
                        "current_quantity": qty,
                        "unit": unit,
                        "last_purchase_price": price,
                        "last_invoice_id": invoice_id,
                        "created_at": datetime.utcnow(),
                        "last_updated": datetime.utcnow()
                    }
                    created.append({
                        "item": desc,
                        "hsn": hsn,
                        "initial_qty": str(qty),
                    })
            else:
                # Real Database execution
                inventory_record = await db_session.execute(
                    """
                    SELECT id, current_quantity, unit, last_purchase_price
                    FROM core.inventory
                    WHERE hsn_code = :hsn AND normalized_name = :name
                    """,
                    {"hsn": item.hsn_sac, "name": _normalize(item.description)},
                )
                existing = inventory_record.fetchone()

                if existing:
                    multiplier = 1 if transaction_type == "purchase" else -1
                    new_qty = existing.current_quantity + (item.quantity * multiplier)

                    await db_session.execute(
                        """
                        UPDATE core.inventory
                        SET current_quantity = :qty,
                            last_purchase_price = :price,
                            last_updated = :now,
                            last_invoice_id = :inv_id
                        WHERE id = :id
                        """,
                        {
                            "qty": new_qty,
                            "price": item.unit_price,
                            "now": datetime.utcnow(),
                            "inv_id": invoice_id,
                            "id": existing.id,
                        },
                    )
                    updates.append({
                        "item": item.description,
                        "hsn": item.hsn_sac,
                        "previous_qty": str(existing.current_quantity),
                        "new_qty": str(new_qty),
                        "delta": str(item.quantity * multiplier),
                    })
                else:
                    await db_session.execute(
                        """
                        INSERT INTO core.inventory (
                            hsn_code, normalized_name, description,
                            current_quantity, unit, last_purchase_price,
                            last_invoice_id, created_at, last_updated
                        ) VALUES (
                            :hsn, :name, :desc, :qty, :unit, :price,
                            :inv_id, :now, :now
                        )
                        """,
                        {
                            "hsn": item.hsn_sac,
                            "name": _normalize(item.description),
                            "desc": item.description,
                            "qty": item.quantity,
                            "unit": item.unit,
                            "price": item.unit_price,
                            "inv_id": invoice_id,
                            "now": datetime.utcnow(),
                        },
                    )
                    created.append({
                        "item": item.description,
                        "hsn": item.hsn_sac,
                        "initial_qty": str(item.quantity),
                    })
        except Exception as e:
            logger.error(f"Inventory update failed for item: {e}")
            errors.append({"item": desc, "error": str(e)})

    return {
        "invoice_id": invoice_id,
        "updates": updates,
        "created": created,
        "errors": errors,
        "summary": {
            "items_updated": len(updates),
            "items_created": len(created),
            "errors": len(errors),
        },
    }

def _get_field(item: Any, *keys: str, default: Any = "") -> Any:
    for k in keys:
        if isinstance(item, dict) and k in item:
            val = item[k]
            if val is not None and str(val).strip() != "":
                return val
        elif hasattr(item, k):
            val = getattr(item, k)
            if val is not None and str(val).strip() != "":
                return val
    return default

def _normalize(text: str) -> str:
    import re
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9\s]", "", text)
    text = re.sub(r"\s+", " ", text)
    return text
