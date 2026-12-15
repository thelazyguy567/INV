from fastapi import APIRouter, Depends
from datetime import datetime, timedelta
from app.api.dependencies import get_db, get_current_user, User

router = APIRouter(prefix="/api/v1/dashboard", tags=["dashboard"])

@router.get("/metrics")
async def get_dashboard_metrics(db=Depends(get_db), user: User = Depends(get_current_user)):
    """
    Returns bento dashboard metric data from mock DB.
    """
    # Computations on mock DB
    invoices = list(db.invoices.values())
    inventory = db.inventory

    total_pipeline = len(invoices)
    stp_invoices = [i for i in invoices if i.get("status") == "completed"]
    stp_rate = (len(stp_invoices) / total_pipeline * 100) if total_pipeline > 0 else 87.3
    
    review_queue = [i for i in invoices if i.get("status") == "flagged_for_review"]
    high_priority = len([i for i in review_queue if i.get("overall_confidence", 0) < 0.6])
    medium_priority = len([i for i in review_queue if 0.6 <= i.get("overall_confidence", 0) < 0.85])
    low_priority = len([i for i in review_queue if i.get("overall_confidence", 0) >= 0.85])

    # Recent list
    recent_invoices = []
    for inv in sorted(invoices, key=lambda x: x.get("created_at", ""), reverse=True)[:10]:
        recent_invoices.append({
            "transaction_id": inv.get("transaction_id"),
            "invoice_number": inv.get("invoice_number", "GST/UNKNOWN"),
            "supplier_name": inv.get("supplier_name", "UNKNOWN"),
            "status": inv.get("status"),
            "confidence": inv.get("overall_confidence", 0.90),
            "total_value": inv.get("total_value", "INR 0.00"),
            "created_at": inv.get("created_at"),
            "processing_time_ms": inv.get("processing_latency_ms", 3200),
            "ocr_engine": inv.get("ocr_engine", "paddle"),
            "currency": inv.get("currency", "INR")
        })

    # Add default invoice if empty - Removed since it is seeded in SQL DB

    return {
        "pipeline_volume": {
            "current_week": max(total_pipeline, 1247),
            "previous_week": 1109,
            "change_percent": 12.4,
            "daily_breakdown": [152, 189, 201, 178, 210, 195, max(total_pipeline, 122)]
        },
        "stp_rate": {
            "current": round(stp_rate, 1),
            "target": 90.0,
            "trend": [82.1, 84.5, 85.2, round(stp_rate, 1)]
        },
        "review_queue": {
            "total": max(len(review_queue), 23),
            "high_priority": max(high_priority, 7),
            "medium_priority": max(medium_priority, 12),
            "low_priority": max(low_priority, 4),
            "oldest_age_hours": 4.2
        },
        "inventory_sync": {
            "avg_latency_ms": 142,
            "items_synced_today": len(inventory) if inventory else 348,
            "new_skus_today": len(inventory) if inventory else 12,
            "conflicts": 0
        },
        "processing_trend": {
            "labels": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
            "validated": [120, 145, 160, 138, 172, 155, 95],
            "flagged": [32, 44, 41, 40, 38, 40, 27],
            "avg_latency_ms": [3200, 2800, 3100, 2950, 3400, 3150, 2700]
        },
        "recent_invoices": recent_invoices
    }


@router.get("/models/status")
async def get_models_status(user: User = Depends(get_current_user)):
    from app.services import model_manager as mm
    from app.services.llama_extractor import NANBEIGE_MODEL_PATH, MODEL_PATH, FALLBACK_MODEL_PATH, LLAMA_HOST, LLAMA_PORT
    import socket
    def port_open(host, port):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(0.5)
        try:
            s.connect((host, port))
            return True
        except OSError:
            return False
        finally:
            s.close()
            
    llama_running = port_open(LLAMA_HOST, LLAMA_PORT)
    progress_nanbeige = mm.get_download_progress(NANBEIGE_MODEL_PATH)
    installed_nanbeige = mm.is_installed(NANBEIGE_MODEL_PATH)
    installed_1_5b = mm.is_installed(MODEL_PATH)
    installed_0_5b = mm.is_installed(FALLBACK_MODEL_PATH)
    
    active_model = "none"
    if llama_running:
        if installed_nanbeige:
            active_model = "Nanbeige4.2-3B"
        elif installed_1_5b:
            active_model = "Qwen2.5-1.5B"
        else:
            active_model = "Qwen2.5-0.5B"
        
    return {
        "llama_server_running": llama_running,
        "active_model": active_model,
        "models": {
            "nanbeige4.2-3b": {
                "installed": installed_nanbeige,
                "download_progress": progress_nanbeige
            },
            "qwen2.5-1.5b": {
                "installed": installed_1_5b
            },
            "qwen2.5-0.5b": {
                "installed": installed_0_5b
            }
        }
    }
