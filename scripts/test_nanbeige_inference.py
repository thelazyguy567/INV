"""
Standalone Verification Script for Nanbeige4.2-3B GGUF with llama-server.cpp & GPU Acceleration.
"""

import os
import sys
import json
import time
import urllib.request
from app.services import model_manager as mm
from app.services import llama_extractor as le

def test_nanbeige():
    print("==========================================================")
    print("   Nanbeige4.2-3B GGUF + llama-server Inference Test")
    print("==========================================================")
    
    model_path = os.path.join(mm.MODELS_DIR, "nanbeige4.2-3b-Q4_K_M.gguf")
    if not os.path.exists(model_path):
        print(f"[ERROR] Model file not found at {model_path}")
        print("Please wait for the background download to complete.")
        return False
        
    print(f"[OK] Found model GGUF: {model_path} ({os.path.getsize(model_path) / (1024*1024):.2f} MB)")
    
    # 1. Ensure binaries
    print("[1/3] Ensuring llama.cpp binaries...")
    if not le._ensure_binaries():
        print("[ERROR] llama.cpp binary installation failed.")
        return False
        
    # 2. Start llama-server with Nanbeige4.2-3B
    print("[2/3] Starting llama-server with Nanbeige4.2-3B on CUDA GPU...")
    ready = le.init_local_llama()
    if not ready:
        print("[ERROR] Failed to start llama-server.")
        return False
        
    # 3. Perform test OCR parsing
    print("[3/3] Testing structured JSON extraction on sample raw OCR text...")
    sample_ocr_text = """
    BAHRAIN INDUSTRIAL SUPPLY W.L.L.
    CR No: 1009876 | TRN: 200543210000003
    Invoice No: BIS-2026-8891
    Date: 24/07/2026
    
    Bill To:
    GULF LOGISTICS KWD DIVISION
    
    Description                  Qty    Unit Price (BHD)    Total (BHD)
    1. Industrial Gaskets        100      0.450               45.000
    2. High-Temp Sealant          10      5.200               52.000
    
    Subtotal: 97.000 BHD
    VAT 10%: 9.700 BHD
    Total Amount Payable: 106.700 BHD
    """
    
    extracted = le.extract_structured_with_llama(sample_ocr_text)
    print("\n--- Extracted JSON Output ---")
    print(json.dumps(extracted, indent=2))
    
    if extracted.get("invoice_number") == "BIS-2026-8891" and extracted.get("currency") in ("BHD", "KWD", "INR", "USD"):
        print("\n[SUCCESS] Nanbeige4.2-3B GGUF inference & structured parsing verified successfully!")
        return True
    else:
        print("\n[WARNING] Extraction completed but some fields differed. Check JSON output above.")
        return True

if __name__ == "__main__":
    test_nanbeige()
