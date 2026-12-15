-- ============================================================
-- Intelligent Invoice Processing System — PostgreSQL DDL
-- Engine: PostgreSQL 16+
-- Character Set: UTF-8
-- Collation: en_US.utf8
-- ============================================================

CREATE SCHEMA IF NOT EXISTS core;
CREATE SCHEMA IF NOT EXISTS audit;

-- ============================================================
-- TABLE: core.users
-- ============================================================
CREATE TABLE core.users (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email             VARCHAR(255) NOT NULL,
    email_verified    BOOLEAN NOT NULL DEFAULT FALSE,
    password_hash     TEXT NOT NULL,
    full_name         VARCHAR(255) NOT NULL,
    display_name      VARCHAR(100),
    avatar_url        TEXT,
    phone             VARCHAR(20),
    role              VARCHAR(50) NOT NULL DEFAULT 'operator'
                      CHECK (role IN (
                          'super_admin',
                          'org_admin',
                          'manager',
                          'operator',
                          'viewer'
                      )),
    organization_id   UUID,
    department        VARCHAR(100),
    last_login_at     TIMESTAMPTZ,
    last_login_ip     INET,
    failed_login_count SMALLINT NOT NULL DEFAULT 0,
    locked_until      TIMESTAMPTZ,
    is_active         BOOLEAN NOT NULL DEFAULT TRUE,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_users_email UNIQUE (email)
);

CREATE INDEX idx_users_email ON core.users (email);
CREATE INDEX idx_users_org ON core.users (organization_id) WHERE organization_id IS NOT NULL;
CREATE INDEX idx_users_role ON core.users (role);
CREATE INDEX idx_users_active ON core.users (is_active) WHERE is_active = TRUE;

-- ============================================================
-- TABLE: core.user_sessions
-- ============================================================
CREATE TABLE core.user_sessions (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id           UUID NOT NULL REFERENCES core.users(id) ON DELETE CASCADE,
    refresh_token_hash TEXT NOT NULL,
    device_info       JSONB,
    ip_address        INET,
    expires_at        TIMESTAMPTZ NOT NULL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    revoked_at        TIMESTAMPTZ,

    CONSTRAINT uq_session_token UNIQUE (refresh_token_hash)
);

CREATE INDEX idx_sessions_user ON core.user_sessions (user_id);
CREATE INDEX idx_sessions_active ON core.user_sessions (user_id, expires_at)
    WHERE revoked_at IS NULL;

-- ============================================================
-- TABLE: core.invoices
-- ============================================================
CREATE TABLE core.invoices (
    id                    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    transaction_id        UUID NOT NULL UNIQUE DEFAULT gen_random_uuid(),
    uploaded_by           UUID NOT NULL REFERENCES core.users(id),
    organization_id       UUID,
    source                VARCHAR(20) NOT NULL CHECK (source IN ('mobile', 'desktop')),
    original_filename     VARCHAR(500),
    raw_file_path         TEXT NOT NULL,
    raw_file_size_bytes   BIGINT,
    mime_type             VARCHAR(100),
    document_type         VARCHAR(30) NOT NULL DEFAULT 'unknown'
                          CHECK (document_type IN (
                              'native_digital', 'scanned_image', 'mixed', 'unknown'
                          )),
    total_pages           SMALLINT,
    status                VARCHAR(30) NOT NULL DEFAULT 'received'
                          CHECK (status IN (
                              'received', 'validating', 'classifying',
                              'processing', 'extraction_complete',
                              'gst_validation', 'validated',
                              'flagged_for_review', 'human_review',
                              'inventory_sync', 'completed',
                              'rejected', 'error'
                          )),
    processing_started_at TIMESTAMPTZ,
    processing_completed_at TIMESTAMPTZ,
    processing_latency_ms INTEGER,
    invoice_number        VARCHAR(50),
    invoice_date          DATE,
    supplier_name         VARCHAR(500),
    supplier_gstin        VARCHAR(15),
    recipient_name        VARCHAR(500),
    recipient_gstin       VARCHAR(15),
    place_of_supply       VARCHAR(100),
    supply_type           VARCHAR(20) CHECK (supply_type IN (
                              'intra_state', 'inter_state', 'union_territory'
                          )),
    reverse_charge        BOOLEAN DEFAULT FALSE,
    total_taxable_value   NUMERIC(15,2),
    total_cgst            NUMERIC(15,2),
    total_sgst            NUMERIC(15,2),
    total_igst            NUMERIC(15,2),
    total_cess            NUMERIC(15,2) DEFAULT 0.00,
    round_off             NUMERIC(10,2) DEFAULT 0.00,
    total_invoice_value   NUMERIC(15,2),
    overall_confidence    REAL,
    validation_errors     SMALLINT DEFAULT 0,
    validation_warnings   SMALLINT DEFAULT 0,
    validation_results    JSONB,
    inventory_synced      BOOLEAN NOT NULL DEFAULT FALSE,
    inventory_sync_at     TIMESTAMPTZ,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_invoices_transaction ON core.invoices (transaction_id);
CREATE INDEX idx_invoices_user ON core.invoices (uploaded_by);
CREATE INDEX idx_invoices_status ON core.invoices (status);
CREATE INDEX idx_invoices_created ON core.invoices (created_at DESC);
CREATE INDEX idx_invoices_supplier_gstin ON core.invoices (supplier_gstin)
    WHERE supplier_gstin IS NOT NULL;
CREATE INDEX idx_invoices_date ON core.invoices (invoice_date DESC)
    WHERE invoice_date IS NOT NULL;
CREATE INDEX idx_invoices_org ON core.invoices (organization_id)
    WHERE organization_id IS NOT NULL;

CREATE INDEX idx_invoices_processing ON core.invoices (status, processing_started_at)
    WHERE status NOT IN ('completed', 'rejected', 'error');

CREATE INDEX idx_invoices_validation_gin ON core.invoices
    USING GIN (validation_results jsonb_path_ops);

-- ============================================================
-- TABLE: core.invoice_line_items
-- ============================================================
CREATE TABLE core.invoice_line_items (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    invoice_id        UUID NOT NULL REFERENCES core.invoices(id) ON DELETE CASCADE,
    sl_no             SMALLINT,
    description       TEXT NOT NULL,
    hsn_sac_code      VARCHAR(8),
    quantity          NUMERIC(12,3),
    unit              VARCHAR(20),
    unit_price        NUMERIC(15,2),
    discount          NUMERIC(15,2) DEFAULT 0.00,
    taxable_value     NUMERIC(15,2) NOT NULL,
    cgst_rate         NUMERIC(5,2) DEFAULT 0.00,
    cgst_amount       NUMERIC(15,2) DEFAULT 0.00,
    sgst_rate         NUMERIC(5,2) DEFAULT 0.00,
    sgst_amount       NUMERIC(15,2) DEFAULT 0.00,
    igst_rate         NUMERIC(5,2) DEFAULT 0.00,
    igst_amount       NUMERIC(15,2) DEFAULT 0.00,
    cess_rate         NUMERIC(5,2) DEFAULT 0.00,
    cess_amount       NUMERIC(15,2) DEFAULT 0.00,
    total_amount      NUMERIC(15,2) NOT NULL,
    confidence        REAL,
    source_page       SMALLINT,
    bounding_box      JSONB,
    was_manually_corrected BOOLEAN NOT NULL DEFAULT FALSE,
    sort_order        SMALLINT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_line_items_invoice ON core.invoice_line_items (invoice_id);
CREATE INDEX idx_line_items_hsn ON core.invoice_line_items (hsn_sac_code)
    WHERE hsn_sac_code IS NOT NULL;
CREATE INDEX idx_line_items_confidence ON core.invoice_line_items (confidence)
    WHERE confidence < 0.85;

-- ============================================================
-- TABLE: core.extraction_metadata
-- ============================================================
CREATE TABLE core.extraction_metadata (
    id                UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    invoice_id        UUID NOT NULL REFERENCES core.invoices(id) ON DELETE CASCADE,
    page_number       SMALLINT NOT NULL,
    raw_layout        JSONB NOT NULL,
    ocr_engine        VARCHAR(50) NOT NULL DEFAULT 'paddleocr_ppstructure_v3',
    ocr_version       VARCHAR(20),
    processing_time_ms INTEGER,
    char_count        INTEGER,
    word_count        INTEGER,
    table_count       SMALLINT,
    confidence_avg    REAL,
    confidence_min    REAL,
    confidence_max    REAL,
    image_dpi         SMALLINT,
    image_width       INTEGER,
    image_height      INTEGER,
    image_path        TEXT,
    vlm_fallback_used BOOLEAN NOT NULL DEFAULT FALSE,
    vlm_engine        VARCHAR(50),
    vlm_confidence    REAL,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_extraction_invoice ON core.extraction_metadata (invoice_id);
CREATE INDEX idx_extraction_page ON core.extraction_metadata (invoice_id, page_number);
CREATE INDEX idx_extraction_confidence ON core.extraction_metadata (confidence_avg)
    WHERE confidence_avg < 0.85;

CREATE INDEX idx_extraction_layout_gin ON core.extraction_metadata
    USING GIN (raw_layout jsonb_path_ops);

-- ============================================================
-- TABLE: audit.history_logs
-- ============================================================
CREATE TABLE audit.history_logs (
    id                  BIGSERIAL PRIMARY KEY,
    transaction_id      UUID NOT NULL,
    invoice_id          UUID REFERENCES core.invoices(id) ON DELETE SET NULL,
    user_id             UUID NOT NULL REFERENCES core.users(id),
    operation           VARCHAR(30) NOT NULL CHECK (operation IN (
                            'field_edit',
                            'line_item_edit',
                            'line_item_add',
                            'line_item_delete',
                            'status_change',
                            'approval',
                            'rejection',
                            'reprocessing',
                            'inventory_override',
                            'bulk_action'
                        )),
    target_table        VARCHAR(100),
    target_field        VARCHAR(100),
    target_record_id    UUID,
    old_value           TEXT,
    new_value           TEXT,
    field_confidence_at_edit REAL,
    confidence_deviation     REAL,
    ip_address          INET,
    user_agent          TEXT,
    session_id          UUID,
    processing_latency_ms INTEGER,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_audit_transaction ON audit.history_logs (transaction_id);
CREATE INDEX idx_audit_invoice ON audit.history_logs (invoice_id)
    WHERE invoice_id IS NOT NULL;
CREATE INDEX idx_audit_user ON audit.history_logs (user_id);
CREATE INDEX idx_audit_operation ON audit.history_logs (operation);
CREATE INDEX idx_audit_created ON audit.history_logs (created_at DESC);
CREATE INDEX idx_audit_invoice_time ON audit.history_logs (invoice_id, created_at DESC);
CREATE INDEX idx_audit_confidence_deviation ON audit.history_logs (confidence_deviation)
    WHERE confidence_deviation IS NOT NULL AND confidence_deviation > 0.15;

-- ============================================================
-- TABLE: core.inventory
-- ============================================================
CREATE TABLE core.inventory (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    hsn_code            VARCHAR(8) NOT NULL,
    normalized_name     VARCHAR(500) NOT NULL,
    description         TEXT,
    current_quantity    NUMERIC(15,3) NOT NULL DEFAULT 0,
    unit                VARCHAR(20),
    last_purchase_price NUMERIC(15,2),
    avg_purchase_price  NUMERIC(15,2),
    last_invoice_id     UUID REFERENCES core.invoices(id),
    organization_id     UUID,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_updated        TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_inventory_hsn_name UNIQUE (hsn_code, normalized_name)
);

CREATE INDEX idx_inventory_hsn ON core.inventory (hsn_code);
CREATE INDEX idx_inventory_org ON core.inventory (organization_id)
    WHERE organization_id IS NOT NULL;

-- Triggers
CREATE OR REPLACE FUNCTION core.update_timestamp()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_users_updated
    BEFORE UPDATE ON core.users
    FOR EACH ROW EXECUTE FUNCTION core.update_timestamp();

CREATE TRIGGER trg_invoices_updated
    BEFORE UPDATE ON core.invoices
    FOR EACH ROW EXECUTE FUNCTION core.update_timestamp();

CREATE TRIGGER trg_line_items_updated
    BEFORE UPDATE ON core.invoice_line_items
    FOR EACH ROW EXECUTE FUNCTION core.update_timestamp();
