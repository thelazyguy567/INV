# INV-INTEL: Intelligent Invoice Processing & Inventory Automation System
## Detailed Technical Documentation & System Workflow

This document provides a detailed breakdown of the architecture, workflow features, security mechanisms, and data schemas of the INV-INTEL platform.

---

## 🏛️ System Architecture Overview

INV-INTEL is an enterprise-grade intelligent invoice automation and inventory management console. The system processes invoices via dual ingestion channels, extracts key metadata, validates financial information against Indian GST rules, and syncs items directly to inventory.

```mermaid
graph TD
    A[Desktop/Mobile Client] -->|Upload Invoice| B[FastAPI Ingest API]
    B -->|Check Redis availability| C{Broker Status}
    C -->|Redis Up| D[Celery Worker Queue]
    C -->|Redis Down| E[FastAPI BackgroundTasks]
    D --> F[Extraction & Verification Pipeline]
    E --> F
    F -->|1. Document Routing| G[digital vs. scanned]
    F -->|2. Image Preprocessing| H[OpenCV Pipeline]
    F -->|3. Dual OCR/LLM Extraction| I[PaddleOCR / Qwen 1.5B Local LLM]
    F -->|4. GST Rule Validation| J[GSTValidator]
    F -->|5. Ledger Sync| K[Inventory Ledger]
```

---

## 🛠️ Core Functional Workflow & Modules

### 1. Document Routing & Classification
When an invoice is received, it is routed based on its native structure:
- **Digital PDFs**: Evaluated directly via `pdfplumber` to extract native text layers and structured vector tables. This avoids OCR computation time and ensures 100% text layer extraction accuracy.
- **Scanned Documents & Images**: Sent to the rasterization and OCR engines.

### 2. OpenCV Image Preprocessing (Scanned/Mobile Path)
To maximize OCR accuracy, raw images go through a pipeline in `app/services/image_preprocessor.py`:
1. **DPI Normalization**: Rescales low-res captures to target dimensions (max 2200px) using bicubic interpolation.
2. **Deskewing**: Detects paper orientation using contour orientation angles and rotates the image back to horizontal.
3. **Denoising**: Employs bilateral filtering to clean background noise while preserving edge gradients.
4. **CLAHE (Contrast Limited Adaptive Histogram Equalization)**: Smooths out shadow/lighting gradients across the document.
5. **Adaptive Binarization**: Applies localized Gaussian thresholding to prepare clean black-and-white images.

### 3. Dual Extraction Engine (OCR + Local LLM)
- **PaddleOCR Engine**: Extracts word coordinates and segments layout regions.
- **Local Llama.cpp Engine**: Hosts a CPU-optimized **Qwen2.5-1.5B-Instruct** GGUF model locally. Raw OCR text and tables are formatted into structured prompts containing few-shot JSON formatting examples. The model outputs validated JSON containing invoice details.

### 4. Indian GST Rule 46 Validator
Extracted details are validated in `app/services/gst_validator.py`:
- **GSTIN Validation**: Validates the 15-character alphanumeric format of GSTINs and checks state prefixes against valid codes.
- **Luhn Mod-36 Checksum**: programmatically computes the checksum of the 15th digit of the GSTIN to identify typing/OCR errors.
- **Tax Components Calculation**: Prevents LLM math hallucinations. Programmatically routes taxes based on state codes (Intra-state CGST + SGST vs Inter-state IGST) and recalculates totals:
  $$\text{Taxable Value} = (\text{Quantity} \times \text{Unit Price}) - \text{Discount}$$
  $$\text{Grand Total} = \text{Taxable Value} + \text{CGST} + \text{SGST} + \text{IGST}$$
- **Duplicate Detection**: Cross-references new invoice numbers and supplier GSTINs against the database to flag potential duplicate submissions.

### 5. Automated Inventory Sync
Once an invoice passes validation without errors and achieves a confidence score >= 0.85, it is transitioned to the `completed` state. Line items are automatically parsed and matched against current SKUs using normalized descriptions. Quantities are updated, and prices are synced.

---

## 🔒 Security Architecture & Hardening

INV-INTEL includes a robust, production-grade security architecture designed to prevent vulnerabilities listed in the OWASP Top 10:

### 1. Cryptographic Authentication & Sessions
- **Safe Password Hashing**: Utilizes `Argon2` for password hashing. If not available, it defaults to `PBKDF2-HMAC-SHA256` with a unique random salt and 100,000 rounds.
- **JWT RFC 7519 Claims**: Access tokens are signed using `HS256`. The backend strictly validates `exp` (expiration), `sub` (subject), and `email` claims on decode.
- **Automatic Account Lockout**: Lockout policies protect accounts against brute-force attacks. 5 failed login attempts lock the account for 15 minutes.

### 2. Frontend Access Token Protection
- **No Local/Session Storage**: Access tokens are stored inside a private JavaScript closure variable (`let _currentUser`). They are not visible to malicious browser scripts.
- **HttpOnly Refresh Cookies**: Long-term sessions utilize refresh tokens stored in HttpOnly, SameSite=Lax cookies, securing them from Cross-Site Scripting (XSS).
- **Auto-Refresh Interceptor**: The frontend `authFetch()` wrapper automatically refreshes expired access tokens in the background by calling `/auth/refresh` when a protected API call returns a `401 Unauthorized` response.

### 3. Server-Side Protection & Routing
- **Role Isolation**: Registration endpoints ignore request body role fields and enforce `operator` roles, mitigating privilege escalation.
- **Protected Paths**: Ingestion endpoints (`/status`, `/file`, `/{id}`, `/reprocess`) require authorization dependencies.
- **Path Traversal Protection**: Uploaded filenames are discarded and saved on the disk as generated UUID paths.
- **Content-Disposition Enforcement**: Serves files with `media_type="application/octet-stream"` and explicit attachment headers, preventing browsers from executing scripts under the guise of an HTML/PDF file.

---

## 🖥️ Frontend SPA Features

The SPA (Single Page Application) is styled with a modulated theme design system:
- **Bento Dashboard**: Displays real-time metrics (Pipeline Volume, STP Rate, active Review Queue).
- **Split-Screen Human-in-the-Loop (HITL) Console**:
  - **PDF / Bounding Box View**: Switches between raw PDF embeds and the interactive OCR coordinate canvas.
  - **Click-to-Focus Highlights**: Clicking an OCR word or block on the canvas automatically focuses, scrolls to, and highlights the matching text input field in the verification form.
  - **Dynamic Calculator**: Modifying line item rates or values automatically updates taxes and sums on the fly.
  - **Pipeline Reprocess**: Clicking **Reprocess** invokes the backend `/{id}/reprocess` POST endpoint, forcing workers to execute the OCR/LLM pipelines again.
- **Natural Language Search**: Supports syntax filters such as `over 10000`, `status:review`, or text searches.
- **CSV Export**: Compiles invoice records into spreadsheets.
