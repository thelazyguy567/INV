# Intelligent Invoice Processing & Inventory Automation System

This is a production-grade system for processing invoices, validating them against Indian GST rules, and automatically updating inventory records. It supports dual ingestion channels (Mobile App uploads with edge perspective correction and Web Portal direct uploads), dynamic text/image routing, PaddleOCR PP-Structure extraction, human-in-the-loop (HITL) split-screen verification, and background worker queues.

---

## Project Structure

```
invoice/
├── app/
│   ├── main.py                  # FastAPI Application Entry
│   ├── celery_app.py            # Celery Worker Configuration
│   ├── api/
│   │   ├── dependencies.py      # Mock DB, JWT auth, preloading stubs
│   │   └── routes/
│   │       ├── auth.py          # JWT, Argon2 login, registration & logout
│   │       ├── ingestion.py     # File upload, status polling & reprocess
│   │       └── dashboard.py     # Dashboard console statistics
│   ├── services/
│   │   ├── document_router.py   # Page-level classifier (digital vs scanned)
│   │   ├── ocr_engine.py        # PaddleOCR PP-Structure table parser
│   │   ├── gst_validator.py     # Indian Rule 46 GST validations
│   │   ├── field_mapper.py      # OCR block mapping logic
│   │   └── inventory_updater.py # Auto-adjusting inventory quantities
│   └── tasks/
│       └── processing.py        # Background execution pipeline
├── database/
│   └── schema.sql               # PostgreSQL 16+ DDL schema script
├── frontend/
│   ├── index.html               # Bento Dashboard & HITL UI SPA
│   ├── css/                     # Modulated Design System sheets
│   └── js/app.js                # Interactive controllers & calculation engines
├── tests/
│   ├── test_gst_validator.py    # Unit tests for tax rules
│   ├── test_processing_pipeline.py # Full integration tests
│   └── test_security.py         # Unit and Integration Security tests
├── requirements.txt             # Project dependencies
├── doc.md                       # Comprehensive workflow & features documentation
└── README.md                    # Installation & Operations manual (this file)
```

---

## Installation & Setup

### Prerequisite Setup

1. **Python 3.10+**: Ensure Python is installed.
2. **Redis**: Redis is required to act as the Celery broker.
   - For Windows, you can run Redis via WSL (`sudo service redis-server start`) or use a native Windows Redis port.
3. **Poppler (Optional, for scanned PDFs)**: Required by `pdf2image` to convert PDFs to PNGs.
   - For Windows: Download Poppler from `https://github.com/oschwartz10612/poppler-windows/releases` and add the `/bin` folder to your system PATH.

### One-Click Automated Launch (Windows)

We have automated the complete application startup (FastAPI Backend, HTTP Frontend Server, Poppler bypass, and Local Llama.cpp structured extractor). Double-click the launcher script in the project root:

```bash
# Double-click to run:
run_app.bat
```

This batch script:
1. Starts the FastAPI server at `http://127.0.0.1:8000`.
2. Serves the Frontend console at `http://localhost:3000/frontend/`.
3. Downloads the precompiled CPU-optimized `llama.cpp` server binaries and the **Qwen2.5-0.5B-Instruct-GGUF** model, and runs the local llama-server in the background on port `8080` (with 0 GPU/build dependencies).
4. Automatically opens your default web browser to the console!

---

## Running the Application (Manual Setup)

### 1. Install Python Dependencies
Install all required libraries using pip:
```bash
pip install -r requirements.txt
```

### 2. Start Redis Server (Optional)
If running asynchronous worker jobs via Celery:
```bash
redis-server
```
*Note: If Redis is unavailable, the application automatically handles task routing through local FastAPI BackgroundTasks synchronously, preventing any block.*

---

## In-Depth: Local Llama.cpp structured Extraction
When **GLM-OCR** is selected, the raw text output from the OCR pipeline is passed directly to the local `llama.cpp` server. Qwen2.5-0.5B-Instruct uses strict JSON schema constraints to parse and align GSTINs, supplier names, invoice dates, numbers, and currency codes on your local machine without any external API calls.

### 3. Open the Frontend Console Manually
If not using the launcher, serve the project root:
```bash
# Start a simple local server in the project folder
python -m http.server 3000
```
Then visit: `http://localhost:3000/frontend/` in your browser.

---

## Testing & Verification

### Run Automated Tests
Run unit, integration, and security tests using pytest:
```bash
# Run GST unit tests
python -m pytest tests/test_gst_validator.py -v

# Run Integration Pipeline test
python -m pytest tests/test_processing_pipeline.py -v

# Run Security validation tests
python -m pytest tests/test_security.py -v
```

---

## How to Test the Pipeline Manually

1. **Start the Application**: Double-click `run_app.bat` or run:
   ```bash
   python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
2. **Access the Console**: Open `http://localhost:3000/frontend/` in your browser.
3. **Register/Login**:
   - Create a new operator account under the **Sign Up** tab. Passwords must be at least 8 characters and contain at least one digit.
   - Or, log in under the **Sign In** tab using your registered credentials.
4. **Upload Invoices**:
   - Go to the **Upload Invoice** tab.
   - Choose or drop a document, select the OCR engine, and submit.
   - The document status will update progressively in the bento dashboard.
5. **Human-in-the-Loop (HITL) Verification**:
   - Click **Verify** or **View** on the dashboard invoice list.
   - Switch to **Bounding Boxes** view to interactively click and focus matching fields in the form.
   - Modify form rates; GST aggregates will recalculate programmatically.
   - Click **Reprocess** to rerun the pipeline on the backend, or **Approve & Update** to finalize.
