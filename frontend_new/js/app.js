/**
 * INV-INTEL Operations Console - Client Application Logic
 * Universal Tax & Multi-Currency Engine
 */

document.addEventListener('DOMContentLoaded', () => {
  const state = {
    activeTab: 'dashboard',
    selectedEngine: 'hybrid',
    currentInvoice: null,
    invoicesList: [],
    charts: {}
  };

  const API_BASE = 'http://127.0.0.1:8000';

  const navItems = document.querySelectorAll('.nav-item');
  const tabContents = document.querySelectorAll('.tab-content');
  const pageTitle = document.getElementById('page-title');
  const btnSidebarUpload = document.getElementById('btn-sidebar-upload');
  const btnRefreshData = document.getElementById('btn-refresh-data');
  
  const tabTitles = {
    'dashboard': 'Dashboard Overview',
    'verification': 'Invoice Verification Workspace',
    'upload': 'Batch Upload Pipeline',
    'analytics': 'Analytics & Executive Insights'
  };

  init();

  function init() {
    setupNavigation();
    setupUploadDropzone();
    setupEngineSelector();
    setupVerificationForm();
    setupRefreshButton();
    setupTableSearch();
    setupReprocessButton();
    checkBackendHealth();
    fetchDashboardMetrics();
    initCharts();

    setInterval(fetchDashboardMetrics, 15000);
  }

  function setupNavigation() {
    navItems.forEach(item => {
      item.addEventListener('click', () => {
        switchTab(item.dataset.tab);
      });
    });

    if (btnSidebarUpload) {
      btnSidebarUpload.addEventListener('click', () => {
        switchTab('upload');
      });
    }
  }

  function switchTab(tabId) {
    state.activeTab = tabId;

    navItems.forEach(item => {
      item.classList.toggle('active', item.dataset.tab === tabId);
    });

    tabContents.forEach(content => {
      content.classList.toggle('active', content.id === `tab-${tabId}`);
    });

    if (pageTitle && tabTitles[tabId]) {
      pageTitle.textContent = tabTitles[tabId];
    }

    if (tabId === 'analytics') {
      updateCharts();
    }
  }

  async function checkBackendHealth() {
    const dot = document.getElementById('backend-status-dot');
    const text = document.getElementById('backend-status-text');

    try {
      const res = await fetch(`${API_BASE}/api/v1/dashboard/metrics`);
      if (res.ok) {
        if (dot) dot.style.backgroundColor = '#10b981';
        if (text) text.textContent = 'FastAPI Connected';
      } else {
        if (dot) dot.style.backgroundColor = '#f59e0b';
        if (text) text.textContent = 'Backend degraded';
      }
    } catch (e) {
      if (dot) dot.style.backgroundColor = '#ba1a1a';
      if (text) text.textContent = 'Backend Offline';
    }
  }

  async function fetchDashboardMetrics() {
    try {
      const res = await fetch(`${API_BASE}/api/v1/dashboard/metrics`);
      if (!res.ok) return;

      const data = await res.json();
      
      const elTotal = document.getElementById('metric-total-invoices');
      const elStp = document.getElementById('metric-stp-rate');
      const elPending = document.getElementById('metric-pending-review');
      const elInventory = document.getElementById('metric-inventory-items');
      const elHighPriority = document.getElementById('high-priority-count');

      if (elTotal && data.pipeline_volume) elTotal.textContent = data.pipeline_volume.current_week.toLocaleString();
      if (elStp && data.stp_rate) elStp.textContent = `${data.stp_rate.current}%`;
      if (elPending && data.review_queue) {
        elPending.textContent = data.review_queue.total;
        if (elHighPriority) elHighPriority.textContent = `${data.review_queue.high_priority} High Priority`;
      }
      if (elInventory && data.inventory_sync) elInventory.textContent = data.inventory_sync.items_synced_today;

      if (data.recent_invoices) {
        state.invoicesList = data.recent_invoices;
        renderInvoicesTable(data.recent_invoices);
      }
    } catch (err) {
      console.warn('Dashboard metrics fetch error:', err);
    }
  }

  function renderInvoicesTable(invoices) {
    const tbody = document.getElementById('invoices-table-body');
    if (!tbody) return;

    if (!invoices || invoices.length === 0) {
      tbody.innerHTML = `<tr><td colspan="8" style="text-align: center; color: var(--st-on-surface-variant); padding: 24px;">No invoices found. Use "New Invoice" to upload.</td></tr>`;
      return;
    }

    tbody.innerHTML = invoices.map(inv => {
      const statusBadge = getStatusBadgeHTML(inv.status);
      const confPercent = Math.round((inv.confidence || 0.94) * 100);
      const formattedDate = inv.created_at ? new Date(inv.created_at).toLocaleDateString() : 'Today';
      return `
        <tr data-invoice-id="${inv.transaction_id}">
          <td><strong style="font-family: 'JetBrains Mono', monospace;">${escapeHTML(inv.invoice_number || 'INV/2026/001')}</strong></td>
          <td>${escapeHTML(inv.supplier_name || 'Processing...')}</td>
          <td>${statusBadge}</td>
          <td><span style="font-weight: 600; color: #10b981;">${confPercent}%</span></td>
          <td><strong>${escapeHTML(inv.total_value || 'INR 0.00')}</strong></td>
          <td><span class="badge badge-info">${escapeHTML(inv.ocr_engine || 'Paddle').toUpperCase()}</span></td>
          <td style="color: var(--st-on-surface-variant);">${formattedDate}</td>
          <td style="display:flex; gap: 6px; align-items:center; flex-wrap: wrap;">
            <button class="btn-secondary btn-verify-invoice" data-id="${inv.transaction_id}" style="padding: 6px 12px; font-size: 0.8rem;">
              <span class="material-symbols-outlined" style="font-size: 14px;">visibility</span> Verify
            </button>
            <button class="btn-delete-invoice" data-id="${inv.transaction_id}" title="Delete invoice"
              style="padding: 6px 10px; font-size: 0.8rem; background: rgba(239,68,68,0.12); color: #ef4444;
                     border: 1px solid rgba(239,68,68,0.3); border-radius: 8px; cursor: pointer;
                     display:inline-flex; align-items:center; gap:4px; transition: background 0.2s;">
              <span class="material-symbols-outlined" style="font-size: 14px;">delete</span>
            </button>
          </td>
        </tr>
      `;
    }).join('');

    document.querySelectorAll('.btn-verify-invoice').forEach(btn => {
      btn.addEventListener('click', (e) => {
        const id = e.currentTarget.dataset.id;
        loadInvoiceIntoWorkspace(id);
      });
    });

    document.querySelectorAll('.btn-delete-invoice').forEach(btn => {
      btn.addEventListener('mouseenter', (e) => { e.currentTarget.style.background = 'rgba(239,68,68,0.25)'; });
      btn.addEventListener('mouseleave', (e) => { e.currentTarget.style.background = 'rgba(239,68,68,0.12)'; });
      btn.addEventListener('click', (e) => {
        const id = e.currentTarget.dataset.id;
        confirmDeleteInvoice(id);
      });
    });
  }

  function getStatusBadgeHTML(status) {
    switch (status) {
      case 'completed': return '<span class="badge badge-success">Completed</span>';
      case 'validated': return '<span class="badge badge-success">Validated</span>';
      case 'processing': return '<span class="badge badge-info">Processing</span>';
      case 'classifying': return '<span class="badge badge-info">Classifying</span>';
      case 'gst_validation': return '<span class="badge badge-info">Validating</span>';
      case 'flagged_for_review': return '<span class="badge badge-warning">Review Needed</span>';
      case 'failed': return '<span class="badge badge-error">Failed</span>';
      case 'rejected': return '<span class="badge badge-error">Rejected</span>';
      default: return `<span class="badge badge-info">${escapeHTML(status || 'Received')}</span>`;
    }
  }

  function setupTableSearch() {
    const input = document.getElementById('table-search-input');
    if (!input) return;
    input.addEventListener('input', (e) => {
      const term = (e.target.value || '').toLowerCase().trim();
      const rows = document.querySelectorAll('#invoices-table-body tr');
      rows.forEach(row => {
        const text = row.textContent.toLowerCase();
        row.style.display = text.includes(term) ? '' : 'none';
      });
    });
  }

  function confirmDeleteInvoice(invoiceId) {
    // Replace the row with an inline confirmation strip
    const row = document.querySelector(`tr[data-invoice-id="${invoiceId}"]`);
    if (!row) return;

    const colCount = row.querySelectorAll('td').length;
    const confirmRow = document.createElement('tr');
    confirmRow.id = `confirm-delete-${invoiceId}`;
    confirmRow.style.cssText = 'background: rgba(239,68,68,0.08); animation: fadeIn 0.2s ease;';
    confirmRow.innerHTML = `
      <td colspan="${colCount}" style="padding: 12px 16px; text-align:center;">
        <span style="color:#ef4444; font-weight:600; margin-right:12px;">
          <span class="material-symbols-outlined" style="vertical-align:middle; font-size:16px;">warning</span>
          Delete this invoice permanently?
        </span>
        <button id="confirm-yes-${invoiceId}" style="padding:6px 16px; border-radius:8px; border:none;
          background:#ef4444; color:#fff; font-weight:600; cursor:pointer; margin-right:8px; font-size:0.85rem;">
          Yes, Delete
        </button>
        <button id="confirm-no-${invoiceId}" style="padding:6px 16px; border-radius:8px; border:1px solid var(--st-outline);
          background:transparent; color: var(--st-on-surface); cursor:pointer; font-size:0.85rem;">
          Cancel
        </button>
      </td>
    `;

    row.insertAdjacentElement('afterend', confirmRow);
    row.style.opacity = '0.4';

    document.getElementById(`confirm-yes-${invoiceId}`).addEventListener('click', async () => {
      await deleteInvoice(invoiceId);
    });
    document.getElementById(`confirm-no-${invoiceId}`).addEventListener('click', () => {
      confirmRow.remove();
      row.style.opacity = '1';
    });
  }

  async function deleteInvoice(invoiceId) {
    try {
      const res = await fetch(`${API_BASE}/api/v1/invoices/${invoiceId}`, { method: 'DELETE' });
      if (res.ok) {
        // Animate row out then remove
        const row = document.querySelector(`tr[data-invoice-id="${invoiceId}"]`);
        const confirmRow = document.getElementById(`confirm-delete-${invoiceId}`);
        [row, confirmRow].forEach(el => {
          if (el) {
            el.style.transition = 'opacity 0.3s, transform 0.3s';
            el.style.opacity = '0';
            el.style.transform = 'translateX(-20px)';
            setTimeout(() => el.remove(), 310);
          }
        });
        showToast('Invoice deleted successfully.', 'success');
        // Refresh metrics after short delay
        setTimeout(() => fetchDashboardMetrics(), 400);
      } else {
        const err = await res.json().catch(() => ({}));
        showToast(`Delete failed: ${err.detail || res.statusText}`, 'error');
        // Restore row opacity and remove confirm strip
        const row = document.querySelector(`tr[data-invoice-id="${invoiceId}"]`);
        const confirmRow = document.getElementById(`confirm-delete-${invoiceId}`);
        if (row) row.style.opacity = '1';
        if (confirmRow) confirmRow.remove();
      }
    } catch (err) {
      showToast(`Delete error: ${err.message}`, 'error');
    }
  }



  function setupReprocessButton() {
    const btn = document.getElementById('btn-reprocess-ocr');
    if (!btn) return;
    btn.addEventListener('click', async () => {
      const txIdInput = document.getElementById('field-transaction-id');
      const txId = txIdInput ? txIdInput.value : '';
      if (!txId) {
        showToast('No invoice loaded to reprocess', 'warning');
        return;
      }
      showToast('Triggering re-process OCR pipeline...', 'info');
      try {
        const res = await fetch(`${API_BASE}/api/v1/invoices/${txId}/reprocess`, { method: 'POST' });
        if (res.ok) {
          showToast('Reprocessing started. Polling status...', 'info');
          pollInvoiceStatus(txId);
        } else {
          showToast('Failed to start reprocessing', 'error');
        }
      } catch (err) {
        showToast(`Reprocess request error: ${err.message}`, 'error');
      }
    });
  }

  async function loadInvoiceIntoWorkspace(transactionId) {
    switchTab('verification');
    showToast(`Loading invoice details...`, 'info');

    try {
      const res = await fetch(`${API_BASE}/api/v1/invoices/${transactionId}`);
      if (!res.ok) throw new Error('Invoice data not found');

      const inv = await res.json();
      state.currentInvoice = inv;

      const ext = inv.extracted_data || {};
      const meta = inv.metadata || {};

      const invNum = inv.invoice_number || ext.invoice_number || (Array.isArray(meta) ? '' : meta.invoice_number) || '';
      const invDate = inv.invoice_date || ext.invoice_date || (Array.isArray(meta) ? '' : meta.invoice_date) || '';
      const suppName = inv.supplier_name || ext.supplier_name || (Array.isArray(meta) ? '' : meta.vendor_name || meta.supplier_name) || '';
      const suppGstin = inv.supplier_gstin || ext.supplier_gstin || inv.tax_id || (Array.isArray(meta) ? '' : meta.supplier_gstin) || '';
      const curr = (inv.currency || ext.currency || (Array.isArray(meta) ? 'INR' : meta.currency) || 'INR').toUpperCase();

      const subtotalVal = parseFloat(ext.total_taxable_value !== undefined ? ext.total_taxable_value : (inv.subtotal || 0));
      const cgst = parseFloat(ext.total_cgst || 0);
      const sgst = parseFloat(ext.total_sgst || 0);
      const igst = parseFloat(ext.total_igst || 0);
      const taxVal = parseFloat(inv.tax_total !== undefined ? inv.tax_total : (cgst + sgst + igst));
      const rawTotal = ext.total_invoice_value !== undefined ? ext.total_invoice_value : (inv.total_invoice_value || inv.total_amount || 0);
      const totalVal = typeof rawTotal === 'number' ? rawTotal : parseFloat(String(rawTotal).replace(/[^0-9.-]/g, '')) || 0;

      document.getElementById('field-transaction-id').value = inv.transaction_id || '';
      document.getElementById('field-invoice-number').value = invNum;
      document.getElementById('field-invoice-date').value = normalizeDateToISO(invDate);
      document.getElementById('field-supplier-name').value = suppName;
      document.getElementById('field-supplier-gstin').value = suppGstin;
      document.getElementById('field-currency').value = curr;
      document.getElementById('field-subtotal').value = isNaN(subtotalVal) ? '0.00' : subtotalVal.toFixed(2);
      document.getElementById('field-tax-total').value = isNaN(taxVal) ? '0.00' : taxVal.toFixed(2);
      document.getElementById('field-total-value').value = isNaN(totalVal) ? '0.00' : totalVal.toFixed(2);

      // Update Dynamic Tax Label based on detected tax regime / currency
      const labelTax = document.getElementById('label-tax-id');
      const badgeRegime = document.getElementById('tax-regime-badge');

      if (curr === 'INR' || (suppGstin && suppGstin.length === 15)) {
        if (labelTax) labelTax.textContent = 'Supplier GSTIN';
        if (badgeRegime) badgeRegime.textContent = 'Tax Regime: GST';
      } else if (['KWD', 'BHD', 'IQD', 'JOD', 'TND', 'DZD', 'LYD', 'AED', 'SAR', 'EUR', 'GBP'].includes(curr)) {
        if (labelTax) labelTax.textContent = 'Tax Registration No. (TRN / VAT-ID)';
        if (badgeRegime) badgeRegime.textContent = `Tax Regime: VAT (${curr})`;
      } else {
        if (labelTax) labelTax.textContent = 'Business Tax ID / EIN';
        if (badgeRegime) badgeRegime.textContent = 'Tax Regime: Sales Tax / Universal';
      }

      const badgeEngine = document.getElementById('viewer-engine-badge');
      if (badgeEngine) {
        const eng = (inv.ocr_engine || state.selectedEngine || 'hybrid').toLowerCase();
        if (eng === 'glm') badgeEngine.textContent = 'GLM-OCR (0.9B) Vision';
        else if (eng === 'paddle') badgeEngine.textContent = 'PaddleOCR Engine';
        else if (eng === 'pdfplumber') badgeEngine.textContent = 'Universal Text (Native PDF)';
        else badgeEngine.textContent = 'Hybrid Dual-Pass (GLM-OCR 0.9B + Paddle)';
      }

      const viewerFrame = document.getElementById('pdf-viewer-container');
      if (viewerFrame) {
        viewerFrame.innerHTML = `<iframe src="${API_BASE}/api/v1/invoices/${transactionId}/file" style="width:100%; height:100%; border:none;"></iframe>`;
      }

      const lineItems = ext.line_items || inv.line_items || (Array.isArray(meta) ? [] : meta.line_items) || [
        { description: 'Standard Inventory Supply', hsn_sac: '8471', quantity: 1, unit_price: totalVal || 1000, total_amount: totalVal || 1000 }
      ];
      renderLineItemsTable(lineItems, curr);

    } catch (err) {
      showToast(`Loaded invoice data error: ${err.message}`, 'error');
    }
  }

  function renderLineItemsTable(items, currencyCode) {
    const tbody = document.getElementById('line-items-body');
    if (!tbody) return;

    const decimalPlaces = ['KWD', 'BHD', 'OMR', 'IQD', 'JOD', 'TND', 'DZD', 'LYD'].includes(currencyCode) ? 3 : 2;
    const currSymbol = currencyCode || 'INR';

    if (!items || !items.length) {
      items = [{ description: 'Standard Inventory Supply', hsn_sac: '8471', quantity: 1, unit_price: 1000, tax_rate: 18, tax_amount: 180, total_amount: 1180 }];
    }

    tbody.innerHTML = items.map((item, idx) => {
      const qty = item.quantity || 1;
      const price = item.unit_price || item.rate || 0;
      const taxable = item.taxable_value !== undefined ? item.taxable_value : (qty * price);
      
      let taxRate = item.tax_rate;
      if (taxRate === undefined || taxRate === null) {
        const cgst = item.cgst_rate || 0;
        const sgst = item.sgst_rate || 0;
        const igst = item.igst_rate || 0;
        taxRate = (cgst + sgst + igst) || item.vat_rate || 18;
      }
      
      let taxAmt = item.tax_amount;
      if (taxAmt === undefined || taxAmt === null) {
        const cgstA = item.cgst_amount || 0;
        const sgstA = item.sgst_amount || 0;
        const igstA = item.igst_amount || 0;
        taxAmt = (cgstA + sgstA + igstA) || (taxable * (taxRate / 100));
      }
      
      const lineTotal = item.total_amount !== undefined ? item.total_amount : (taxable + taxAmt);

      return `
        <tr data-index="${idx}">
          <td><input type="text" class="form-input item-desc" value="${escapeHTML(item.description || item.name || 'Item')}" style="padding: 4px 8px; font-size: 0.85rem;"></td>
          <td><input type="text" class="form-input item-hsn" value="${escapeHTML(item.hsn_sac || item.hsn || '8471')}" style="padding: 4px 8px; font-size: 0.85rem; width: 80px;"></td>
          <td><input type="number" class="form-input item-qty" value="${qty}" min="0.01" step="any" style="padding: 4px 8px; font-size: 0.85rem; width: 65px;"></td>
          <td><input type="number" step="0.001" class="form-input item-price" value="${price.toFixed(decimalPlaces)}" style="padding: 4px 8px; font-size: 0.85rem; width: 90px;"></td>
          <td><input type="number" step="0.1" class="form-input item-tax-rate" value="${parseFloat(taxRate).toFixed(1)}" style="padding: 4px 8px; font-size: 0.85rem; width: 75px;"></td>
          <td style="font-size: 0.85rem; vertical-align: middle;"><span class="item-tax-amount">${currSymbol} ${taxAmt.toFixed(decimalPlaces)}</span></td>
          <td style="font-size: 0.85rem; vertical-align: middle;"><strong><span class="item-total-amount">${currSymbol} ${lineTotal.toFixed(decimalPlaces)}</span></strong></td>
          <td style="text-align: center; vertical-align: middle;">
            <button type="button" class="btn-delete-item" style="background:none; border:none; color:var(--st-error); cursor:pointer;" title="Remove row">
              <span class="material-symbols-outlined" style="font-size: 18px;">delete</span>
            </button>
          </td>
        </tr>
      `;
    }).join('');

    bindLineItemsCalculation(decimalPlaces, currSymbol);
    recalculateTotals(decimalPlaces, currSymbol);
  }

  function bindLineItemsCalculation(decimalPlaces, currSymbol) {
    const tbody = document.getElementById('line-items-body');
    if (!tbody) return;

    tbody.querySelectorAll('tr').forEach(row => {
      const inputQty = row.querySelector('.item-qty');
      const inputPrice = row.querySelector('.item-price');
      const inputTaxRate = row.querySelector('.item-tax-rate');
      const btnDelete = row.querySelector('.btn-delete-item');

      const updateRow = () => {
        const qty = parseFloat(inputQty?.value) || 0;
        const price = parseFloat(inputPrice?.value) || 0;
        const taxRate = parseFloat(inputTaxRate?.value) || 0;

        const taxable = qty * price;
        const taxAmt = taxable * (taxRate / 100);
        const lineTotal = taxable + taxAmt;

        const spanTaxAmt = row.querySelector('.item-tax-amount');
        const spanTotal = row.querySelector('.item-total-amount');

        if (spanTaxAmt) spanTaxAmt.textContent = `${currSymbol} ${taxAmt.toFixed(decimalPlaces)}`;
        if (spanTotal) spanTotal.textContent = `${currSymbol} ${lineTotal.toFixed(decimalPlaces)}`;

        recalculateTotals(decimalPlaces, currSymbol);
      };

      [inputQty, inputPrice, inputTaxRate].forEach(inp => {
        if (inp) inp.addEventListener('input', updateRow);
      });

      if (btnDelete) {
        btnDelete.addEventListener('click', () => {
          row.remove();
          recalculateTotals(decimalPlaces, currSymbol);
        });
      }
    });
  }

  function recalculateTotals(decimalPlaces = 2, currSymbol = 'INR') {
    const tbody = document.getElementById('line-items-body');
    if (!tbody) return;

    let totalSubtotal = 0;
    let totalTax = 0;

    tbody.querySelectorAll('tr').forEach(row => {
      const inputQty = row.querySelector('.item-qty');
      const inputPrice = row.querySelector('.item-price');
      const inputTaxRate = row.querySelector('.item-tax-rate');

      const qty = parseFloat(inputQty?.value) || 0;
      const price = parseFloat(inputPrice?.value) || 0;
      const taxRate = parseFloat(inputTaxRate?.value) || 0;

      const taxable = qty * price;
      const taxAmt = taxable * (taxRate / 100);

      totalSubtotal += taxable;
      totalTax += taxAmt;
    });

    const fieldSubtotal = document.getElementById('field-subtotal');
    const fieldTaxTotal = document.getElementById('field-tax-total');
    const fieldTotalValue = document.getElementById('field-total-value');

    if (fieldSubtotal && tbody.querySelectorAll('tr').length > 0) fieldSubtotal.value = totalSubtotal.toFixed(decimalPlaces);
    if (fieldTaxTotal && tbody.querySelectorAll('tr').length > 0) fieldTaxTotal.value = totalTax.toFixed(decimalPlaces);
    if (fieldTotalValue && tbody.querySelectorAll('tr').length > 0) fieldTotalValue.value = (totalSubtotal + totalTax).toFixed(decimalPlaces);
  }

  function setupVerificationForm() {
    const form = document.getElementById('verification-form');
    if (!form) return;

    const fieldSubtotal = document.getElementById('field-subtotal');
    const fieldTaxTotal = document.getElementById('field-tax-total');
    const fieldTotalValue = document.getElementById('field-total-value');

    const updateGrandTotal = () => {
      const sub = parseFloat(fieldSubtotal?.value) || 0;
      const tax = parseFloat(fieldTaxTotal?.value) || 0;
      if (fieldTotalValue) fieldTotalValue.value = (sub + tax).toFixed(2);
    };

    if (fieldSubtotal) fieldSubtotal.addEventListener('input', updateGrandTotal);
    if (fieldTaxTotal) fieldTaxTotal.addEventListener('input', updateGrandTotal);

    const btnAddItem = document.getElementById('btn-add-line-item');
    if (btnAddItem) {
      btnAddItem.addEventListener('click', () => {
        const curr = (document.getElementById('field-currency')?.value || 'INR').toUpperCase();
        const tbody = document.getElementById('line-items-body');
        if (!tbody) return;
        const count = tbody.querySelectorAll('tr').length + 1;
        const newRow = document.createElement('tr');
        const decimalPlaces = ['KWD', 'BHD', 'OMR', 'IQD', 'JOD', 'TND', 'DZD', 'LYD'].includes(curr) ? 3 : 2;
        newRow.innerHTML = `
          <td><input type="text" class="form-input item-desc" value="New Inventory Item ${count}" style="padding: 4px 8px; font-size: 0.85rem;"></td>
          <td><input type="text" class="form-input item-hsn" value="8471" style="padding: 4px 8px; font-size: 0.85rem; width: 80px;"></td>
          <td><input type="number" class="form-input item-qty" value="1" min="0.01" step="any" style="padding: 4px 8px; font-size: 0.85rem; width: 65px;"></td>
          <td><input type="number" step="0.001" class="form-input item-price" value="100.00" style="padding: 4px 8px; font-size: 0.85rem; width: 90px;"></td>
          <td><input type="number" step="0.1" class="form-input item-tax-rate" value="18.0" style="padding: 4px 8px; font-size: 0.85rem; width: 75px;"></td>
          <td style="font-size: 0.85rem; vertical-align: middle;"><span class="item-tax-amount">${curr} 18.00</span></td>
          <td style="font-size: 0.85rem; vertical-align: middle;"><strong><span class="item-total-amount">${curr} 118.00</span></strong></td>
          <td style="text-align: center; vertical-align: middle;">
            <button type="button" class="btn-delete-item" style="background:none; border:none; color:var(--st-error); cursor:pointer;" title="Remove row">
              <span class="material-symbols-outlined" style="font-size: 18px;">delete</span>
            </button>
          </td>
        `;
        tbody.appendChild(newRow);
        bindLineItemsCalculation(decimalPlaces, curr);
        recalculateTotals(decimalPlaces, curr);
      });
    }

    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const txId = document.getElementById('field-transaction-id').value;
      if (!txId) {
        showToast('No invoice loaded to approve', 'warning');
        return;
      }

      const invNum = document.getElementById('field-invoice-number').value;
      const invDate = document.getElementById('field-invoice-date').value;
      const suppName = document.getElementById('field-supplier-name').value;
      const suppGstin = document.getElementById('field-supplier-gstin').value;
      const curr = document.getElementById('field-currency').value;
      const subtotal = parseFloat(document.getElementById('field-subtotal').value) || 0;
      const taxTotal = parseFloat(document.getElementById('field-tax-total').value) || 0;
      const totalVal = parseFloat(document.getElementById('field-total-value').value) || 0;

      const itemRows = document.querySelectorAll('#line-items-body tr');
      const items = [];
      itemRows.forEach((row, idx) => {
        const inputDesc = row.querySelector('.item-desc');
        const inputHsn = row.querySelector('.item-hsn');
        const inputQty = row.querySelector('.item-qty');
        const inputPrice = row.querySelector('.item-price');
        const inputTaxRate = row.querySelector('.item-tax-rate');

        if (inputDesc && inputQty && inputPrice) {
          const desc = inputDesc.value;
          const hsn = inputHsn ? inputHsn.value : '';
          const qty = parseFloat(inputQty.value) || 1;
          const price = parseFloat(inputPrice.value) || 0;
          const taxRate = parseFloat(inputTaxRate ? inputTaxRate.value : 18) || 0;
          const taxableVal = qty * price;
          const taxAmt = taxableVal * (taxRate / 100);

          items.push({
            sl_no: idx + 1,
            description: desc,
            hsn_sac: hsn,
            quantity: qty,
            unit_price: price,
            taxable_value: taxableVal,
            tax_rate: taxRate,
            tax_amount: taxAmt,
            cgst_rate: taxRate / 2,
            cgst_amount: taxAmt / 2,
            sgst_rate: taxRate / 2,
            sgst_amount: taxAmt / 2,
            total_amount: taxableVal + taxAmt
          });
        }
      });

      showToast('Updating invoice & syncing inventory...', 'info');

      try {
        const res = await fetch(`${API_BASE}/api/v1/invoices/${txId}`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            invoice_number: invNum,
            invoice_date: invDate,
            supplier_name: suppName,
            supplier_gstin: suppGstin,
            currency: curr,
            subtotal: subtotal,
            tax_total: taxTotal,
            total_invoice_value: totalVal,
            line_items: items
          })
        });

        if (res.ok) {
          showToast('Invoice approved, verified & inventory updated!', 'success');
          fetchDashboardMetrics();
          switchTab('dashboard');
        } else {
          showToast('Failed to save invoice updates', 'error');
        }
      } catch (err) {
        showToast(`Update failed: ${err.message}`, 'error');
      }
    });
  }

  function setupEngineSelector() {
    const engineBtns = document.querySelectorAll('[data-engine]');
    engineBtns.forEach(btn => {
      btn.addEventListener('click', () => {
        engineBtns.forEach(b => b.style.borderColor = 'var(--st-outline)');
        btn.style.borderColor = 'var(--st-tertiary)';
        state.selectedEngine = btn.dataset.engine;
        showToast(`Selected OCR Engine: ${btn.textContent.trim()}`, 'info');
      });
    });
  }

  function setupUploadDropzone() {
    const dropzone = document.getElementById('upload-dropzone');
    const fileInput = document.getElementById('file-input');

    if (!dropzone || !fileInput) return;

    dropzone.addEventListener('dragover', (e) => {
      e.preventDefault();
      dropzone.style.borderColor = 'var(--st-tertiary)';
    });

    dropzone.addEventListener('dragleave', () => {
      dropzone.style.borderColor = 'var(--st-outline)';
    });

    dropzone.addEventListener('drop', (e) => {
      e.preventDefault();
      dropzone.style.borderColor = 'var(--st-outline)';
      if (e.dataTransfer.files.length) handleFilesUpload(e.dataTransfer.files);
    });

    fileInput.addEventListener('change', (e) => {
      if (e.target.files.length) handleFilesUpload(e.target.files);
    });
  }

  async function handleFilesUpload(files) {
    const queueContainer = document.getElementById('upload-queue-container');
    if (!queueContainer) return;
    queueContainer.innerHTML = '';

    for (let i = 0; i < files.length; i++) {
      const file = files[i];
      const formData = new FormData();
      formData.append('file', file);
      formData.append('source', 'desktop');
      formData.append('ocr_engine_name', state.selectedEngine);

      const engineLabel = state.selectedEngine === 'hybrid' ? 'Hybrid Dual-Pass' : (state.selectedEngine === 'glm' ? 'GLM-OCR (0.9B)' : 'PaddleOCR');
      showToast(`Uploading ${file.name} using ${engineLabel}...`, 'info');

      try {
        const res = await fetch(`${API_BASE}/api/v1/invoices/upload`, {
          method: 'POST',
          body: formData
        });
        if (res.ok) {
          const data = await res.json();
          showToast(`Uploaded ${file.name}! Processing started...`, 'success');
          fetchDashboardMetrics();
          if (data.transaction_id) {
            pollInvoiceStatus(data.transaction_id);
          }
        } else {
          showToast(`Failed to upload ${file.name}`, 'error');
        }
      } catch (err) {
        showToast(`Upload error for ${file.name}: ${err.message}`, 'error');
      }
    }
  }

  function pollInvoiceStatus(transactionId) {
    const interval = setInterval(async () => {
      try {
        const res = await fetch(`${API_BASE}/api/v1/invoices/${transactionId}/status`);
        if (!res.ok) return;
        const data = await res.json();
        const status = data.status;

        fetchDashboardMetrics();

        if (['completed', 'validated', 'flagged_for_review', 'failed', 'rejected'].includes(status)) {
          clearInterval(interval);
          if (status === 'completed' || status === 'validated') {
            showToast(`Invoice processing completed! Opening workspace...`, 'success');
            loadInvoiceIntoWorkspace(transactionId);
          } else if (status === 'flagged_for_review') {
            showToast(`Invoice ready for verification! Opening workspace...`, 'info');
            loadInvoiceIntoWorkspace(transactionId);
          } else if (status === 'failed' || status === 'rejected') {
            const reason = data.error_reason || 'OCR extraction failed';
            showToast(`Invoice processing failed: ${reason}`, 'error');
          }
        }
      } catch (e) {
        // quiet error during polling
      }
    }, 2000);
  }

  function initCharts() {
    const ctxVolume = document.getElementById('chart-volume')?.getContext('2d');
    const ctxSpend = document.getElementById('chart-spend')?.getContext('2d');
    const ctxConf = document.getElementById('chart-confidence')?.getContext('2d');
    const ctxGst = document.getElementById('chart-gst')?.getContext('2d');

    if (ctxVolume) {
      state.charts.volume = new Chart(ctxVolume, {
        type: 'line',
        data: {
          labels: ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'],
          datasets: [{
            label: 'Invoices Ingested',
            data: [152, 189, 201, 178, 210, 195, 122],
            borderColor: '#10b981',
            backgroundColor: 'rgba(16, 185, 129, 0.15)',
            fill: true,
            tension: 0.4
          }]
        },
        options: getChartDefaults()
      });
    }

    if (ctxSpend) {
      state.charts.spend = new Chart(ctxSpend, {
        type: 'doughnut',
        data: {
          labels: ['TATA Steel (INR)', 'Kuwait Supply Co (KWD)', 'Bahrain Industrial (BHD)', 'Acme US (USD)', 'Others'],
          datasets: [{
            data: [40, 25, 15, 12, 8],
            backgroundColor: ['#10b981', '#06b6d4', '#8b5cf6', '#f59e0b', '#64748b']
          }]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { position: 'right', labels: { color: '#c7c6ca' } } }
        }
      });
    }

    if (ctxConf) {
      state.charts.confidence = new Chart(ctxConf, {
        type: 'bar',
        data: {
          labels: ['Nanbeige4.2-3B (98%)', 'Hybrid Vision (94%)', 'PaddleOCR (91%)'],
          datasets: [{
            label: 'Extraction Accuracy %',
            data: [98.4, 94.2, 91.0],
            backgroundColor: '#06b6d4',
            borderRadius: 6
          }]
        },
        options: getChartDefaults()
      });
    }

    if (ctxGst) {
      state.charts.gst = new Chart(ctxGst, {
        type: 'bar',
        data: {
          labels: ['GST Audit', 'VAT TRN Check', 'Sales Tax Math', 'Self-Healed'],
          datasets: [{
            label: 'Pass Rate %',
            data: [99.4, 98.7, 99.1, 99.8],
            backgroundColor: '#10b981',
            borderRadius: 6
          }]
        },
        options: getChartDefaults()
      });
    }
  }

  function getChartDefaults() {
    return {
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { labels: { color: '#c7c6ca' } } },
      scales: {
        x: { ticks: { color: '#77767b' }, grid: { color: 'rgba(255,255,255,0.05)' } },
        y: { ticks: { color: '#77767b' }, grid: { color: 'rgba(255,255,255,0.05)' } }
      }
    };
  }

  function updateCharts() {
    Object.values(state.charts).forEach(chart => {
      if (chart && chart.update) chart.update();
    });
  }

  function setupRefreshButton() {
    if (btnRefreshData) {
      btnRefreshData.addEventListener('click', () => {
        fetchDashboardMetrics();
        showToast('Refreshed data', 'info');
      });
    }
  }

  function showToast(message, type = 'info') {
    const container = document.getElementById('toast-container');
    if (!container) return;

    const iconMap = {
      success: { icon: 'check_circle', color: '#10b981' },
      warning: { icon: 'warning', color: '#f59e0b' },
      error: { icon: 'error', color: '#ba1a1a' },
      info: { icon: 'info', color: '#06b6d4' }
    };
    const { icon, color } = iconMap[type] || iconMap.info;

    const toast = document.createElement('div');
    toast.className = 'toast';
    toast.innerHTML = `<span class="material-symbols-outlined" style="color: ${color};">${icon}</span><span>${escapeHTML(message)}</span>`;
    container.appendChild(toast);

    setTimeout(() => {
      toast.style.opacity = '0';
      toast.style.transition = 'all 0.3s ease';
      setTimeout(() => toast.remove(), 300);
    }, 3500);
  }

  function normalizeDateToISO(dateStr) {
    if (!dateStr) return '';
    dateStr = dateStr.trim();
    
    // 1. Try checking if it's already YYYY-MM-DD
    if (/^\d{4}-\d{2}-\d{2}$/.test(dateStr)) {
      return dateStr;
    }
    
    // 2. Handle DD/MM/YYYY, DD-MM-YYYY, DD.MM.YYYY
    let m = dateStr.match(/^(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})$/);
    if (m) {
      let day = m[1].padStart(2, '0');
      let month = m[2].padStart(2, '0');
      let year = m[3];
      if (year.length === 2) {
        year = '20' + year; // assume 20xx
      }
      return `${year}-${month}-${day}`;
    }
    
    // 3. Handle YYYY/MM/DD or YYYY.MM.DD
    m = dateStr.match(/^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$/);
    if (m) {
      let year = m[1];
      let month = m[2].padStart(2, '0');
      let day = m[3].padStart(2, '0');
      return `${year}-${month}-${day}`;
    }
    
    // 4. Handle DD-MMM-YYYY (e.g. 20-Mar-2026 or 20/Mar/2026 or 20 Mar 2026)
    const months = {
      jan: '01', feb: '02', mar: '03', apr: '04', may: '05', jun: '06',
      jul: '07', aug: '08', sep: '09', oct: '10', nov: '11', dec: '12'
    };
    m = dateStr.match(/^(\d{1,2})[-/.\s]+([a-zA-Z]{3,9})[-/.\s]+(\d{2,4})/);
    if (m) {
      let day = m[1].padStart(2, '0');
      let monthName = m[2].toLowerCase().substring(0, 3);
      let month = months[monthName] || '01';
      let year = m[3];
      if (year.length === 2) {
        year = '20' + year;
      }
      return `${year}-${month}-${day}`;
    }
    
    // 5. Try built-in Date parser as a last resort
    try {
      const d = new Date(dateStr);
      if (!isNaN(d.getTime())) {
        const yyyy = d.getFullYear();
        const mm = String(d.getMonth() + 1).padStart(2, '0');
        const dd = String(d.getDate()).padStart(2, '0');
        return `${yyyy}-${mm}-${dd}`;
      }
    } catch(e) {}
    
    return '';
  }

  function escapeHTML(str) {
    if (typeof str !== 'string') return str;
    return str.replace(/[&<>'"]/g, tag => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', "'": '&#39;', '"': '&quot;' }[tag] || tag));
  }
});
