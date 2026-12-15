# INV-INTEL — Frontend Element & Feature Report

> **Purpose:** Complete, exhaustive specification of every screen, button, input, and interactive element in the INV-INTEL frontend. Use this document to regenerate the frontend from scratch in any framework without losing a single feature.

---

## 1. Application Overview

| Property | Value |
|---|---|
| **Product name** | INV-INTEL — Intelligent Invoice Processing Console |
| **Type** | Single-Page Application (SPA), tab-based, no router |
| **Stack (current)** | Plain HTML + CSS + vanilla JS (IIFE), **no framework** |
| **Entry HTML** | `frontend/index.html` |
| **Main script** | `frontend/js/app.js` (v3.0) |
| **Backend API base** | `http://127.0.0.1:8000/api/v1` |
| **Default theme** | Dark (`<html data-theme="dark">`) |
| **Fonts** | Inter (UI), JetBrains Mono (numeric/mono) |
| **Domain** | Indian GST invoice OCR extraction + verification + inventory sync |

### Stylesheets loaded (in order)
1. `css/design-tokens.css` — CSS variables (colors, spacing, typography scale)
2. `css/components.css` — buttons, badges, fields, tiles
3. `css/dashboard.css` — bento grid, metrics
4. `css/hitl.css` — Human-in-the-loop verification workspace
5. `css/skeleton.css` — loading skeletons
6. `css/accessibility.css` — a11y helpers
7. `css/login.css` — auth page

### Design tokens referenced (must exist in regenerated app)
`--accent-primary` (#6366f1 indigo), `--success` (#10b981), `--error` (#ef4444), `--warning` (#f59e0b), `--bg-primary/secondary/tertiary`, `--surface-glass`, `--surface-glass-border`, `--text-primary/secondary/tertiary`, `--space-1…8`, `--radius-sm/md`, `--text-xs/sm/base/xl/3xl`, `--font-mono`, `--duration-normal`, `--ease-out`.

---

## 2. Top-Level Structure

The DOM has **two mutually exclusive root containers**:

| Container | ID | Visible when |
|---|---|---|
| Auth page | `#login-page` | Not authenticated |
| Main app | `#main-app` | Authenticated (`display:none` until login) |

Plus one global floating element:

| Element | ID | Notes |
|---|---|---|
| Toast notification | `#toast` | Fixed bottom-right, auto-hides after 4s |

---

## 3. AUTH PAGE (`#login-page`)

A single card with a **Sign In / Sign Up** tab toggle. Logo lockup at top (`INV-INTEL` + document SVG icon).

### 3.1 Tab Bar (`.auth-tab-bar`)

| Element | ID | Type | Label | Behavior |
|---|---|---|---|---|
| Sign In tab | `#tab-signin-btn` | `button` | **Sign In** | Activates `#signin-panel`, hides sign-up panel, clears login error. Starts `active`. |
| Sign Up tab | `#tab-signup-btn` | `button` | **Sign Up** | Activates `#signup-panel`, hides sign-in panel. |

### 3.2 Error Banners

| Element | ID | Notes |
|---|---|---|
| Login error | `#login-error` / text `#login-error-text` | `role="alert"`; toggled via `.visible` class |
| Signup error | `#signup-error` / text `#signup-error-text` | `role="alert"`; toggled via inline `display` |

### 3.3 Sign In Panel (`#signin-panel`, form `#login-form`)

| Field | ID | Type | Placeholder / attrs | Validation |
|---|---|---|---|---|
| Email Address | `#login-email` | `email` | `operator@company.com`, autocomplete=email, required | Must be non-empty |
| Password | `#login-password` | `password` | `••••••••••`, autocomplete=current-password, required | **≥ 4 chars** |

| Button | ID | Label | Action |
|---|---|---|---|
| Submit | `#login-btn` | **Sign In** | `POST /auth/login` `{email,password}` with 4s timeout. On success: store `_currentUser` `{email,token,name,role}`, transition to app. On failure: show error text. **Demo fallback:** on network error/timeout, logs in anyway with `token:'demo-token'`, role `operator`. Button shows "Signing in…" + disabled while pending. |

Demo hint text below form: *"Demo: any email + any password (≥4 chars)"*.

### 3.4 Sign Up Panel (`#signup-panel`, form `#signup-form`)

| Field | ID | Type | Placeholder | Validation |
|---|---|---|---|---|
| Full Name | `#signup-name` | `text` | `Jane Smith`, required | Non-empty |
| Email Address | `#signup-email` | `email` | `jane@company.com`, required | Non-empty |
| Password | `#signup-password` | `password` | `Min. 6 characters`, required | **≥ 6 chars** |
| Confirm Password | `#signup-confirm` | `password` | `Re-enter password`, required | Must equal password |

| Button | ID | Label | Action |
|---|---|---|---|
| Submit | `#signup-btn` | **Create Account** | `POST /auth/register` `{full_name,email,password}` (4s timeout). On success: toast "Account created!", auto-fills login form, clicks Sign In tab, auto-submits login after 600ms. **Demo fallback:** creates account + logs in locally. Button shows "Creating account…" + disabled while pending. |

---

## 4. MAIN APP HEADER (`.app-header`)

Persistent across all tabs. Three zones: logo · nav · user profile.

### 4.1 Logo group
Document SVG icon + text **INV-INTEL** (`.logo-text`). Not clickable.

### 4.2 Primary Navigation (`nav > ul.nav-links`)

SPA tab switcher. Each item is `<a role="button" tabindex="0">`, keyboard-activatable (Enter / Space). Active item gets `.active`.

| Nav item | ID | Label | Target pane |
|---|---|---|---|
| Dashboard | `#nav-dashboard` | **Dashboard** | `#tab-dashboard` (default active) |
| Verification | `#nav-verification` | **Verification Panel** | `#tab-verification` |
| Upload | `#nav-upload` | **Upload Invoice** | `#tab-upload` |
| Analytics | `#nav-analytics` | **Analytics** | `#tab-analytics` (triggers `renderAnalytics()` on switch) |

> Tab-switch logic (`switchTab`): toggles `.active` on nav link and `display:block/none` on the matching pane. Selecting Analytics re-renders charts.

### 4.3 User Profile zone (`.user-profile`)

| Element | ID | Type | Label / content | Behavior |
|---|---|---|---|---|
| Theme toggle | `#btn-theme-toggle` | `button` | 🌙 / ☀️ | Toggles `data-theme` dark↔light, persists to `localStorage['inv_theme']`, swaps icon. `title="Toggle theme"`, `aria-label`. |
| Avatar | `#avatar-display` | div | initials (e.g. `OP`) | Derived from user name/email initials |
| User name | `#user-name-display` | span | e.g. "Operator" | Set from `_currentUser` |
| User role | `#user-role-display` | span | e.g. "operator" | Set from JWT `role` |
| Logout | `#btn-logout` | `button` | **Logout** | `POST /auth/logout`, clears user, `location.reload()`. |

---

## 5. TAB 1 — DASHBOARD (`#tab-dashboard`)

Bento-grid layout (`.dashboard-bento`) of metric tiles + a recent-invoices table.

### 5.1 Metric Tiles (`.bento-tile.tile-metric`)

| Tile | Value ID | Label | Subtitle | Source |
|---|---|---|---|---|
| Pipeline Volume | `#dash-pipeline-volume` | Pipeline Volume | "invoices this week" | `data.pipeline_volume.current_week` ← fallback invoice count |
| STP Rate | `#dash-stp-rate` | STP Rate | "straight-through processing" | `data.stp_rate.current` ← fallback `87.3%` |
| Review Queue | `#dash-review-queue` | Review Queue | "pending human review" | `data.review_queue.total` ← fallback count of `status:review` |
| Inventory Sync | *(static)* | Inventory Sync | "avg latency 142ms" | Hardcoded "Live" (green) |

Metrics load from `GET /dashboard/metrics` via `loadDashboardMetrics()`. Values start as `—`.

### 5.2 Recent Invoices Table tile (`.tile-table`)

**Header controls:**

| Element | ID | Type | Label | Behavior |
|---|---|---|---|---|
| Export CSV | `#btn-export-csv` | `button` | **⬇ Export CSV** | Builds CSV from `invoices[]` (columns: Invoice #, Supplier, Status, Confidence%, Amount, Currency, OCR Engine, Date), triggers download `inv-intel-export-YYYY-MM-DD.csv`, toast "CSV exported!". |
| Search box | `#invoice-search` | `text` input | placeholder: *"Search or type: over ₹10000, status:review…"* | Natural-language filter on input (see below). |
| Search hint | *(static)* | text | *Tip: "status:completed", "over 5000", "tata steel"* | — |

**NL Search grammar** (`searchInput` `input` handler):
- `over <n>` → invoices with `val >` n (commas stripped)
- `under <n>` → invoices with `val <` n
- `status:<word>` → status contains word
- otherwise → substring match on invoice no / supplier / date
- empty → show all

**Table columns:** Invoice # · Supplier · Status · Confidence · Amount · OCR Engine · Date · Actions.
Body `#recent-invoices-tbody` rendered by `renderTable()`. Empty state: *"No invoices yet. Upload one to get started."*

**Per-row rendered cells:**
- Invoice # (bold) + optional `⚠ Dupe` **fraud badge** (`.fraud-badge`) when `isFraud()` detects a duplicate invoice number
- Supplier
- Status badge: `COMPLETED` (`.confidence-badge.high`) or `REVIEW` (`.confidence-badge.warning`)
- Confidence % (mono)
- Amount (mono, currency-formatted via `Intl.NumberFormat`)
- OCR Engine pill (uppercased, e.g. PADDLE / GLM)
- Date
- **Actions** (per row):

| Row button | Class | Label | Behavior |
|---|---|---|---|
| Verify / View | `.verify-btn` (data-id, data-no) | **Verify** (or **View** if completed) | Loads invoice into verification panel (`loadInvoiceIntoVerification`), switches to Verification tab. |
| Delete | `.delete-btn` (`.btn-delete`) | **🗑** | `confirm()` prompt → removes from `invoices[]` + localStorage, removes row, toast, `DELETE /invoices/{id}` on backend, decrements volume counter. |

---

## 6. TAB 2 — VERIFICATION PANEL (`#tab-verification`)

Human-in-the-loop (HITL) workspace: split view — **left = document viewer**, **right = extraction form** — separated by a draggable divider (`#hitl-divider` with `.divider-grip`).

### 6.1 Left Panel — Invoice Viewer (`#hitl-viewer-panel`)

Header title: `#hitl-invoice-label` → "Invoice Document" (updates to `Invoice Document (<invoice#>)`).

**Viewer control buttons:**

| Button | ID | Label | Behavior |
|---|---|---|---|
| PDF View | `#btn-view-pdf` | **📄 PDF View** | Sets `currentViewMode="pdf"`; renders PDF in `<iframe>` from `GET /invoices/{id}/file` (blob → object URL). Active by default (indigo bg). |
| Bounding Boxes | `#btn-view-ocr` | **🎯 Bounding Boxes** | Sets `currentViewMode="ocr"`; renders OCR word/region overlay with SVG highlight rectangles for key fields. |
| Zoom Out | `#btn-zoom-out` | **−** | `zoomLevel -= 0.15` (min 0.5), `transform:scale()` on canvas. |
| Zoom In | `#btn-zoom-in` | **+** | `zoomLevel += 0.15` (max 2.5). |

**Viewer canvas:** `#viewer-canvas` — empty state text "Select an invoice to preview".

**OCR bounding-box mode** (`renderOCRBoundingBoxes`): draws words/regions from `metadata`, scales to 500px width, overlays SVG `<rect>` highlights for Supplier GSTIN, Supplier Name, Recipient GSTIN, Invoice Number, Invoice Date, Grand Total. **Clicking a highlight** focuses the matching form input and flashes a colored box-shadow. Recipient GSTIN highlighted amber (`bbox-warning`), others indigo.

### 6.2 Right Panel — Verification Form (`#hitl-form-panel`, form `#verification-form`)

**Header action buttons:**

| Button | ID | Label | Behavior |
|---|---|---|---|
| Reprocess | `#btn-reprocess` | **Reprocess** | `POST /invoices/{id}/reprocess`; toast progress; after 3s reloads invoice into panel. Warns if no active invoice. |
| Approve & Update | `#btn-approve-invoice` | **Approve & Update** | If currency=INR, validates Supplier GSTIN against regex; marks invoice `completed` (conf 98), re-renders table, saves LS, toast, returns to Dashboard after 600ms. |

**Form sections (fieldsets):**

#### Supplier Details
| Field | ID | Type | Notes |
|---|---|---|---|
| Supplier Name | `#field-supplier-name` | text | default "TATA STEEL LTD" |
| Supplier GSTIN | `#field-supplier-gstin` | text | maxlength 15, mono; **live GSTIN regex validation** (border green/red) |

#### Recipient Details
| Field | ID | Type | Notes |
|---|---|---|---|
| Recipient GSTIN | `#field-recipient-gstin` (group `#fg-recipient-gstin`) | text | maxlength 15, mono; live GSTIN validation |

#### Invoice Details
| Field | ID | Type | Notes |
|---|---|---|---|
| Invoice Number | `#field-invoice-number` | text | default "GST/2026/0042" |
| Invoice Date | `#field-invoice-date` | date | — |
| Currency | `#field-currency` | select | Options: **INR (₹)**, **USD ($)**, **KWD (د.ك)**. On change: if non-INR, clears + un-validates GSTIN fields; recalculates line items. |

#### Line Items (table `#line-items-table`, body `#li-rows`)
Columns: # · Description · HSN · Qty · Price · GST% · Total.
Row 1 default: "Steel Rods Grade A", HSN 7214, qty 10, price 500, GST 18, total ₹5,900.00.

Per-row inputs: `#li-desc`, `#li-hsn`, `.li-qty`, `.li-price`, `.li-gst`. Editing qty/price/gst triggers `recalcLineItems()`.

| Button | ID | Label | Behavior |
|---|---|---|---|
| Add Row | `#btn-add-row` | **+ Add Row** | Appends a new line-item row (default Item N, HSN 9999, qty 1, price 100, GST 18 for INR else 0), wires recalc listeners. |
| Remove Row | `#btn-remove-row` | **− Remove Row** | Removes last row (keeps ≥1), recalcs. |

#### GST Aggregations (read-only, `.tax-grid`, mono, right-aligned)
| Field | ID |
|---|---|
| Total Taxable Value | `#field-total-taxable` |
| Total CGST | `#field-total-cgst` |
| Total SGST | `#field-total-sgst` |
| **Grand Total** | `#field-grand-total` (bold, larger) |

**Calculation logic** (`recalcLineItems`): per row `taxable = qty×price`; `cgst = sgst = taxable×(gst/2)/100`; row total = taxable+cgst+sgst. Grand total sums all. Formatted in selected currency.

**GSTIN regex:** `^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$`

---

## 7. TAB 3 — UPLOAD INVOICE (`#tab-upload`)

Centered card (max 680px). Form `#upload-form`.

### 7.1 Document Source
| Field | ID | Type | Options |
|---|---|---|---|
| Document Source | `#upload-source` | select | **Desktop Web Portal (PDF / Image)** (`desktop`), **Mobile App Capture (Corrected Image)** (`mobile`) |

### 7.2 OCR Engine Selector (`.ocr-engine-selector`)
Two clickable radio cards; clicking a card selects it (`.selected`) and checks its hidden radio (`name="ocr_engine"`).

| Card | ID | Radio ID / value | Name | Badge | Description |
|---|---|---|---|---|---|
| PaddleOCR 🏓 | `#card-paddle` | `#ocr-paddle` = `paddle` (checked default) | PaddleOCR | **Default** (badge-primary) | "Fast, structured layout detection. Best for native PDFs & clear images." |
| GLM-OCR 0.9B 🤖 | `#card-glm` | `#ocr-glm` = `glm` | GLM-OCR 0.9B | **AI Powered** (badge-green) | "Zhipu AI multimodal model. Best for noisy scans, handwriting & complex layouts." |

### 7.3 Drop Zone (`#drop-zone`)
`role="button"`, `tabindex="0"`, `aria-label="Click or drag to upload invoice"`.
- **Click / Enter / Space** → opens hidden file picker `#file-input`.
- **Dragover** → highlights border (indigo) + tinted bg.
- **Dragleave / drop** → resets border.
- **Drop** → takes first file into `#file-input`, updates label.
- Text: "Drag & Drop invoice file here" / "Supported: PDF, JPEG, PNG, WebP, TIFF — max 25 MB".
- Hidden file input accepts `.pdf,.jpg,.jpeg,.png,.webp,.tiff`.

Selected-file label `#selected-file-name` (hidden until a file chosen): shows `✔ Selected: <name> (<size> MB)`.

### 7.4 Submit
| Button | ID | Label | Behavior |
|---|---|---|---|
| Start pipeline | `#btn-submit-upload` | **Start Extraction Pipeline** | Validates a file is chosen and ≤25 MB; shows progress; disables + "Processing…"; runs `runUploadPipeline()`. |

### 7.5 Upload Progress (`#upload-progress-container`, hidden initially)
- State label `#progress-state`, percent `#progress-percent`, fill bar `#upload-progress-fill` (`.progress-ring`), detail `#progress-detail`.
- **Pipeline** (`runUploadPipeline`): `POST /invoices/upload` (multipart: `file`, `source`, `ocr_engine_name`). Then animated staged progress (10→30→40→55→70→82→90%) with labels: Uploading → Classifying → OCR extraction → Validating GST → Field mapping → Syncing inventory.
- **Polls** `GET /invoices/{id}/status` every 2s (max 30) until status ∈ `completed | flagged_for_review | error`, or timeout.
- On finish (`finishUpload`): `GET /invoices/{id}` → builds invoice object, prepends to `invoices[]`, re-renders table + saves LS, toast, resets form, returns to Dashboard after 1.2s.

---

## 8. TAB 4 — ANALYTICS (`#tab-analytics`)

Heading "Analytics & Insights". Rendered on tab activation via `renderAnalytics()`.

### 8.1 Bar-chart tiles (`.analytics-grid`)
Each is a horizontal bar chart (`renderBarChart`, animated grow) computed from `invoices[]` via `groupBy` (top 6).

| Chart | Container ID | Grouping | Metric |
|---|---|---|---|
| Spend by Supplier | `#chart-supplier` | supplier | sum of value (currency) |
| Currency Distribution | `#chart-currency` | currency | count |
| Status Distribution | `#chart-status` | status | count |
| OCR Engine Usage | `#chart-ocr` | ocr engine | count |

Empty state per chart: "No data yet. Upload invoices to see analytics."

### 8.2 Summary tile (`#analytics-summary`)
Grid of stat cards computed live:
| Stat | Value |
|---|---|
| Total Invoices | count |
| Total Spend | Σ value (formatted) |
| Avg Confidence | mean conf % |
| Completed | count status=completed |
| Pending Review | total − completed |
| ⚠ Duplicates | count where `isFraud` |

---

## 9. Global — Toast (`#toast`)
Fixed bottom-right. Icon `#toast-icon`, message `#toast-msg`, manual close **✕** button (inline `onclick` hides it). Types: `success ✔` (green), `error ✖` (red), `warning ⚠` (amber), `info ℹ` (indigo). Auto-hides after 4s.

---

## 10. Cross-Cutting Behaviors

### 10.1 Authentication / session
- `authFetch()` wrapper: attaches `Authorization: Bearer <token>`, `credentials:'include'`. On **401** → tries `POST /auth/refresh`; on success retries request, else logs out.
- `checkSession()` on boot: `POST /auth/refresh`; if ok, decodes JWT payload (email/role) and enters app, else shows auth page.
- **Demo mode**: any auth network failure silently logs in with `token:'demo-token'`.

### 10.2 Persistence (localStorage)
- Invoice history key: `inv_history_<email>` (or `inv_history_guest`).
- Theme key: `inv_theme`.
- Dashboard merges LS history with backend (`backend wins`, LS fills gaps).

### 10.3 Fraud detection
`isFraud(inv)` → true if another invoice shares the same non-UNKNOWN invoice number. Surfaces as `⚠ Dupe` badge in table + Duplicates count in analytics.

### 10.4 Currency formatting
`fmt(n, curr)` uses `Intl.NumberFormat('en-IN', {style:'currency'})`; falls back to `<CURR> <n>`.

### 10.5 XSS safety
`esc()` escapes `& < > " '` for all interpolated table content.

---

## 11. Complete Backend API Surface (used by frontend)

| Method | Endpoint | Used by |
|---|---|---|
| POST | `/auth/login` | Sign In |
| POST | `/auth/register` | Sign Up |
| POST | `/auth/refresh` | Session check + 401 retry |
| POST | `/auth/logout` | Logout |
| GET | `/dashboard/metrics` | Dashboard tiles + recent invoices |
| POST | `/invoices/upload` | Upload pipeline (multipart) |
| GET | `/invoices/{id}/status` | Upload polling |
| GET | `/invoices/{id}` | Full invoice detail (verification + finish) |
| GET | `/invoices/{id}/file` | PDF blob for viewer |
| POST | `/invoices/{id}/reprocess` | Reprocess button |
| DELETE | `/invoices/{id}` | Delete invoice |

---

## 12. Full Interactive-Element Checklist (nothing omitted)

**Auth:** Sign In tab · Sign Up tab · login email · login password · Sign In submit · signup name · signup email · signup password · signup confirm · Create Account submit.

**Header:** Dashboard nav · Verification nav · Upload nav · Analytics nav · Theme toggle · Logout.

**Dashboard:** Export CSV · Invoice search (NL) · per-row Verify/View · per-row Delete 🗑.

**Verification:** PDF View · Bounding Boxes · Zoom − · Zoom + · draggable divider · Reprocess · Approve & Update · supplier name · supplier GSTIN · recipient GSTIN · invoice number · invoice date · currency select · line-item desc/HSN/qty/price/GST inputs · Add Row · Remove Row · (read-only) taxable/CGST/SGST/grand-total · clickable OCR bbox highlights.

**Upload:** Document Source select · PaddleOCR card · GLM-OCR card · Drop zone (click/drag/keyboard) · hidden file input · Start Extraction Pipeline submit.

**Analytics:** 4 bar charts (supplier/currency/status/OCR) · 6 summary stat cards.

**Global:** Toast close ✕.

---

*End of report — generated from `frontend/index.html` and `frontend/js/app.js`.*
