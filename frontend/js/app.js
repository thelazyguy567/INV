/**
 * INV-INTEL — Main Application Script v3.0
 * Features: Login, Sign Up, Navigation, HITL Verification, Upload Pipeline,
 *           OCR Engine Selector, localStorage Persistence, Delete Invoices,
 *           Analytics, CSV Export, NL Search, Theme Toggle, Fraud Detection
 */

(function () {
  'use strict';

  let _currentUser = null;

  /* ================================================================
     UTILITY HELPERS
  ================================================================ */
  const $ = (id) => document.getElementById(id);
  const API = 'http://127.0.0.1:8000/api/v1';

  function esc(s) {
    if (s === null || s === undefined) return '';
    return String(s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#039;');
  }

  async function authFetch(url, opts = {}) {
    if (!opts.headers) opts.headers = {};
    if (_currentUser && _currentUser.token) {
      opts.headers['Authorization'] = `Bearer ${_currentUser.token}`;
    }
    opts.credentials = 'include';
    
    let res = await fetch(url, opts);
    if (res.status === 401 && _currentUser) {
      try {
        const refreshRes = await fetch(`${API}/auth/refresh`, { method: 'POST', credentials: 'include' });
        if (refreshRes.ok) {
          const data = await refreshRes.json();
          _currentUser.token = data.access_token;
          opts.headers['Authorization'] = `Bearer ${data.access_token}`;
          res = await fetch(url, opts);
        } else {
          await logoutUser();
        }
      } catch (_) {
        await logoutUser();
      }
    }
    return res;
  }

  async function logoutUser() {
    try {
      await fetch(`${API}/auth/logout`, { method: 'POST', credentials: 'include' });
    } catch (_) {}
    _currentUser = null;
    location.reload();
  }

  function fmt(n, curr = 'INR') {
    try {
      return new Intl.NumberFormat('en-IN', {
        style: 'currency', currency: curr,
        minimumFractionDigits: 2, maximumFractionDigits: 2
      }).format(parseFloat(n) || 0);
    } catch (_) {
      return `${curr} ${(parseFloat(n) || 0).toFixed(2)}`;
    }
  }

  function showToast(msg, type = 'info') {
    const toast  = $('toast');
    const msgEl  = $('toast-msg');
    const iconEl = $('toast-icon');
    if (!toast) return;
    const icons = { success: '✔', error: '✖', warning: '⚠', info: 'ℹ' };
    iconEl.textContent = icons[type] || 'ℹ';
    iconEl.style.color = type === 'success' ? 'var(--success)'
                       : type === 'error'   ? 'var(--error)'
                       : type === 'warning' ? 'var(--warning)'
                       : 'var(--accent-primary)';
    msgEl.textContent = msg;
    toast.style.display = 'flex';
    clearTimeout(toast._timer);
    toast._timer = setTimeout(() => { toast.style.display = 'none'; }, 4000);
  }

  /* ================================================================
     LOCALSTORAGE PERSISTENCE
  ================================================================ */
  const LS_KEY = () => {
    return _currentUser ? `inv_history_${_currentUser.email}` : 'inv_history_guest';
  };

  function saveInvoicesToLS(list) {
    try { localStorage.setItem(LS_KEY(), JSON.stringify(list)); } catch (_) {}
  }

  function loadInvoicesFromLS() {
    try {
      const raw = localStorage.getItem(LS_KEY());
      return raw ? JSON.parse(raw) : [];
    } catch (_) { return []; }
  }

  function deleteInvoiceFromLS(id) {
    const stored = loadInvoicesFromLS().filter(i => i.transaction_id !== id);
    saveInvoicesToLS(stored);
  }

  async function checkSession() {
    const loginPage = $('login-page');
    const mainApp   = $('main-app');
    if (!loginPage) return;

    try {
      const res = await fetch(`${API}/auth/refresh`, { method: 'POST', credentials: 'include' });
      if (res.ok) {
        const data = await res.json();
        const token = data.access_token;
        const payload = JSON.parse(atob(token.split('.')[1]));
        _currentUser = {
          email: payload.email,
          token: token,
          name: payload.email.split('@')[0],
          role: payload.role || 'operator'
        };
        applyUserMeta(_currentUser);
        loginPage.style.display = 'none';
        mainApp.style.display   = 'block';
        initApp();
      } else {
        initAuth();
      }
    } catch (_) {
      initAuth();
    }
  }

  /* ================================================================
     THEME
  ================================================================ */
  function initTheme() {
    const saved = localStorage.getItem('inv_theme') || 'dark';
    document.documentElement.setAttribute('data-theme', saved);
    const btn = $('btn-theme-toggle');
    if (btn) btn.textContent = saved === 'dark' ? '☀️' : '🌙';
    if (btn) btn.addEventListener('click', () => {
      const cur = document.documentElement.getAttribute('data-theme');
      const next = cur === 'dark' ? 'light' : 'dark';
      document.documentElement.setAttribute('data-theme', next);
      localStorage.setItem('inv_theme', next);
      btn.textContent = next === 'dark' ? '☀️' : '🌙';
    });
  }

  /* ================================================================
     AUTH — LOGIN & SIGN UP
  ================================================================ */
  function initAuth() {
    const loginPage = $('login-page');
    const mainApp   = $('main-app');

    if (!loginPage) return;

    // Tab toggle
    const signinBtn  = $('tab-signin-btn');
    const signupBtn  = $('tab-signup-btn');
    const signinPanel = $('signin-panel');
    const signupPanel = $('signup-panel');

    signinBtn?.addEventListener('click', () => {
      signinBtn.classList.add('active'); signupBtn.classList.remove('active');
      signinPanel.classList.add('active'); signupPanel.classList.remove('active');
      $('login-error').classList.remove('visible');
    });
    signupBtn?.addEventListener('click', () => {
      signupBtn.classList.add('active'); signinBtn.classList.remove('active');
      signupPanel.classList.add('active'); signinPanel.classList.remove('active');
    });

    // Sign In
    $('login-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const errorBox  = $('login-error');
      const errorText = $('login-error-text');
      const btn       = $('login-btn');
      const email     = $('login-email').value.trim();
      const password  = $('login-password').value;

      errorBox.classList.remove('visible');
      if (!email)             { errorText.textContent = 'Enter your email.'; errorBox.classList.add('visible'); return; }
      if (password.length < 4) { errorText.textContent = 'Password must be ≥4 characters.'; errorBox.classList.add('visible'); return; }

      btn.disabled = true; btn.textContent = 'Signing in…';
      try {
        const res = await fetch(`${API}/auth/login`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email, password }),
          signal: AbortSignal.timeout(4000),
        });
        if (res.ok) {
          const data = await res.json();
          _currentUser = { email, token: data.access_token || 'demo-token', name: data.full_name || email, role: data.role || 'operator' };
          applyUserMeta(_currentUser);
          transitionToApp(loginPage, mainApp);
          return;
        }
        const err = await res.json().catch(() => ({}));
        errorText.textContent = err.detail || 'Invalid credentials.';
        errorBox.classList.add('visible');
      } catch (_) {
        // Demo mode fallback
        _currentUser = { email, token: 'demo-token', name: email.split('@')[0], role: 'operator' };
        applyUserMeta(_currentUser);
        transitionToApp(loginPage, mainApp);
        return;
      } finally {
        btn.disabled = false; btn.textContent = 'Sign In';
      }
    });

    // Sign Up
    $('signup-form')?.addEventListener('submit', async (e) => {
      e.preventDefault();
      const errBox  = $('signup-error');
      const errText = $('signup-error-text');
      const btn     = $('signup-btn');
      errBox.style.display = 'none';

      const name     = $('signup-name').value.trim();
      const email    = $('signup-email').value.trim();
      const password = $('signup-password').value;
      const confirm  = $('signup-confirm').value;

      if (!name)              { errText.textContent = 'Full name required.'; errBox.style.display='flex'; return; }
      if (!email)             { errText.textContent = 'Email required.'; errBox.style.display='flex'; return; }
      if (password.length < 6){ errText.textContent = 'Password must be ≥6 characters.'; errBox.style.display='flex'; return; }
      if (password !== confirm){ errText.textContent = 'Passwords do not match.'; errBox.style.display='flex'; return; }

      btn.disabled = true; btn.textContent = 'Creating account…';
      try {
        const res = await fetch(`${API}/auth/register`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ full_name: name, email, password }),
          signal: AbortSignal.timeout(4000),
        });
        if (res.ok) {
          showToast('Account created! Signing you in…', 'success');
          // Auto-login after signup
          $('login-email').value    = email;
          $('login-password').value = password;
          $('tab-signin-btn').click();
          setTimeout(() => $('login-form').requestSubmit(), 600);
        } else {
          const err = await res.json().catch(() => ({}));
          errText.textContent = err.detail || 'Registration failed.';
          errBox.style.display = 'flex';
        }
      } catch (_) {
        // Demo fallback
        showToast('Account created (demo mode)!', 'success');
        _currentUser = { email, token: 'demo-token', name, role: 'operator' };
        applyUserMeta(_currentUser);
        transitionToApp(loginPage, mainApp);
      } finally {
        btn.disabled = false; btn.textContent = 'Create Account';
      }
    });
  }

  function applyUserMeta(user) {
    const parts = (user.name || user.email || 'Operator').split(/[\s@._-]/);
    const initials = parts.map(p => p[0]?.toUpperCase()).join('').slice(0, 2) || 'OP';
    const displayName = parts.slice(0, 2).map(p => p.charAt(0).toUpperCase() + p.slice(1)).join(' ');
    const avatarEl = $('avatar-display');
    const nameEl   = $('user-name-display');
    const roleEl   = $('user-role-display');
    if (avatarEl) avatarEl.textContent = initials;
    if (nameEl)   nameEl.textContent   = displayName;
    if (roleEl)   roleEl.textContent   = (user.role || 'operator').replace('_', ' ');
  }

  function transitionToApp(loginPage, mainApp) {
    loginPage.style.opacity = '1';
    loginPage.style.transition = 'opacity 0.3s ease';
    loginPage.style.opacity = '0';
    setTimeout(() => {
      loginPage.style.display = 'none';
      mainApp.style.display   = 'block';
      mainApp.style.opacity   = '0';
      mainApp.style.transition = 'opacity 0.3s ease';
      requestAnimationFrame(() => { mainApp.style.opacity = '1'; });
      initApp();
    }, 300);
  }

  /* ================================================================
     MAIN APPLICATION
  ================================================================ */
  function initApp() {
    // Logout
    $('btn-logout')?.addEventListener('click', () => {
      logoutUser();
    });

    /* ---- SPA Navigation ---- */
    const tabMap = {
      'nav-dashboard':    'tab-dashboard',
      'nav-verification': 'tab-verification',
      'nav-upload':       'tab-upload',
      'nav-analytics':    'tab-analytics',
    };

    function switchTab(navId) {
      Object.entries(tabMap).forEach(([nId, tId]) => {
        const navLink = $(nId);
        const pane    = $(tId);
        if (!navLink || !pane) return;
        const active = (nId === navId);
        navLink.classList.toggle('active', active);
        pane.style.display = active ? 'block' : 'none';
      });
      if (navId === 'nav-analytics') renderAnalytics();
    }

    Object.keys(tabMap).forEach(navId => {
      const el = $(navId);
      if (!el) return;
      el.addEventListener('click', (e) => { e.preventDefault(); switchTab(navId); });
      el.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); switchTab(navId); } });
    });

    switchTab('nav-dashboard');

    /* ================================================================
       DASHBOARD — INVOICE TABLE
    ================================================================ */
    let invoices = [];

    // FRAUD: check for duplicate invoice numbers or amounts
    function isFraud(inv) {
      if (!inv.no || inv.no === 'GST/UNKNOWN' || inv.no === 'UNKNOWN') return false;
      const dupes = invoices.filter(i => i.transaction_id !== inv.transaction_id && i.no === inv.no);
      return dupes.length > 0;
    }

    async function loadDashboardMetrics() {
      // Merge localStorage history first
      const stored = loadInvoicesFromLS();
      if (stored.length) {
        invoices = stored;
        renderTable(invoices);
      }
      try {
        const res = await authFetch(`${API}/dashboard/metrics`);
        if (res.ok) {
          const data = await res.json();
          const backendInvs = (data.recent_invoices || []).map(inv => ({
            transaction_id: inv.transaction_id,
            no:       inv.invoice_number || 'GST/UNKNOWN',
            supplier: inv.supplier_name  || 'UNKNOWN',
            status:   inv.status === 'completed' ? 'completed' : 'review',
            conf:     Math.round((inv.confidence || 0.9) * 100),
            val:      parseFloat(String(inv.total_value || '0').replace(/[^0-9.]/g, '')),
            currency: inv.currency || 'INR',
            date:     (inv.created_at || new Date().toISOString()).replace('T', ' ').substring(0, 16),
            ocr:      inv.ocr_engine || 'paddle',
          }));
          // Merge: backend wins, fill with localStorage if not in backend
          const backendIds = new Set(backendInvs.map(i => i.transaction_id));
          const localOnly  = stored.filter(i => i.transaction_id && !backendIds.has(i.transaction_id));
          invoices = [...backendInvs, ...localOnly];
          renderTable(invoices);
          saveInvoicesToLS(invoices);

          const volEl = $('dash-pipeline-volume');
          if (volEl) volEl.textContent = (data.pipeline_volume?.current_week || invoices.length).toLocaleString();
          const stpEl = $('dash-stp-rate');
          if (stpEl) stpEl.textContent = (data.stp_rate?.current || '87.3') + '%';
          const qEl = $('dash-review-queue');
          if (qEl) qEl.textContent = data.review_queue?.total || invoices.filter(i => i.status === 'review').length;
        }
      } catch (err) {
        console.error('Dashboard metrics failed:', err);
      }
    }

    loadDashboardMetrics();

    function renderTable(list) {
      const tbody = $('recent-invoices-tbody');
      if (!tbody) return;
      tbody.innerHTML = '';
      if (!list.length) {
        tbody.innerHTML = '<tr><td colspan="8" style="text-align:center;padding:20px;color:var(--text-tertiary);">No invoices yet. Upload one to get started.</td></tr>';
        return;
      }
      list.forEach((inv) => {
        const isCompleted = inv.status === 'completed';
        const fraud = isFraud(inv);
        const tr = document.createElement('tr');
        tr.style.borderBottom = '1px solid rgba(255,255,255,0.04)';
        tr.innerHTML = `
          <td style="padding:8px 4px;"><strong>${esc(inv.no)}</strong>${fraud ? '<span class="fraud-badge">⚠ Dupe</span>' : ''}</td>
          <td style="padding:8px 4px;">${esc(inv.supplier)}</td>
          <td style="padding:8px 4px;text-align:center;"><span class="confidence-badge ${isCompleted ? 'high' : 'warning'}">${isCompleted ? 'COMPLETED' : 'REVIEW'}</span></td>
          <td style="padding:8px 4px;text-align:center;"><span style="font-family:var(--font-mono);">${inv.conf}%</span></td>
          <td style="padding:8px 4px;text-align:right;"><span style="font-family:var(--font-mono);font-weight:600;">${fmt(inv.val, inv.currency)}</span></td>
          <td style="padding:8px 4px;text-align:center;"><span style="font-size:9px;background:rgba(99,102,241,0.1);color:var(--accent-primary);padding:2px 6px;border-radius:8px;">${esc(inv.ocr || 'paddle').toUpperCase()}</span></td>
          <td style="padding:8px 4px;"><span style="font-size:10px;color:var(--text-tertiary);">${esc(inv.date)}</span></td>
          <td style="padding:8px 4px;white-space:nowrap;display:flex;gap:4px;">
            <button class="btn btn-secondary verify-btn" data-id="${esc(inv.transaction_id || '')}" data-no="${esc(inv.no)}"
                    style="padding:3px 10px;font-size:10px;" type="button">
              ${isCompleted ? 'View' : 'Verify'}
            </button>
            <button class="btn-delete delete-btn" data-id="${esc(inv.transaction_id || '')}" data-no="${esc(inv.no)}"
                    type="button" title="Delete invoice">🗑</button>
          </td>
        `;
        tr.querySelector('.verify-btn').addEventListener('click', () => {
          loadInvoiceIntoVerification(inv);
          switchTab('nav-verification');
        });
        tr.querySelector('.delete-btn').addEventListener('click', () => deleteInvoice(inv, tr));
        tbody.appendChild(tr);
      });
    }

    // Delete invoice
    async function deleteInvoice(inv, rowEl) {
      if (!confirm(`Delete invoice ${inv.no}? This cannot be undone.`)) return;

      // Remove from UI immediately
      invoices = invoices.filter(i => {
        if (inv.transaction_id && i.transaction_id) {
          return i.transaction_id !== inv.transaction_id;
        }
        return i.no !== inv.no;
      });
      deleteInvoiceFromLS(inv.transaction_id);
      rowEl.remove();
      showToast(`Invoice ${inv.no} deleted.`, 'success');

      // Try backend delete
      if (inv.transaction_id) {
        try {
          await authFetch(`${API}/invoices/${inv.transaction_id}`, {
            method: 'DELETE'
          });
        } catch (_) {}
      }

      // Update counter
      const volEl = $('dash-pipeline-volume');
      if (volEl) volEl.textContent = invoices.length.toLocaleString();
    }

    // NL Search — supports "over 5000", "status:review", plain text
    const searchInput = $('invoice-search');
    if (searchInput) {
      searchInput.addEventListener('input', () => {
        const q = searchInput.value.trim().toLowerCase();
        if (!q) { renderTable(invoices); return; }

        // NL patterns
        const overMatch = q.match(/over\s+([\d,]+)/);
        const underMatch = q.match(/under\s+([\d,]+)/);
        const statusMatch = q.match(/status:([\w]+)/);

        const filtered = invoices.filter(inv => {
          if (overMatch)   return inv.val > parseFloat(overMatch[1].replace(/,/g, ''));
          if (underMatch)  return inv.val < parseFloat(underMatch[1].replace(/,/g, ''));
          if (statusMatch) return inv.status.includes(statusMatch[1]);
          return inv.no.toLowerCase().includes(q) ||
                 inv.supplier.toLowerCase().includes(q) ||
                 inv.date.toLowerCase().includes(q);
        });
        renderTable(filtered);
      });
    }

    // CSV Export
    $('btn-export-csv')?.addEventListener('click', () => {
      const headers = ['Invoice #', 'Supplier', 'Status', 'Confidence%', 'Amount', 'Currency', 'OCR Engine', 'Date'];
      const rows = invoices.map(i => [i.no, i.supplier, i.status, i.conf, i.val, i.currency, i.ocr || 'paddle', i.date]);
      const csv = [headers, ...rows].map(r => r.map(v => `"${String(v).replace(/"/g,'""')}"`).join(',')).join('\n');
      const a = document.createElement('a');
      a.href = 'data:text/csv;charset=utf-8,' + encodeURIComponent(csv);
      a.download = `inv-intel-export-${new Date().toISOString().substring(0,10)}.csv`;
      a.click();
      showToast('CSV exported!', 'success');
    });

    /* ================================================================
       VERIFICATION PANEL
    ================================================================ */
    let zoomLevel = 1;
    $('btn-zoom-in')?.addEventListener('click',  () => { zoomLevel = Math.min(zoomLevel + 0.15, 2.5); applyZoom(); });
    $('btn-zoom-out')?.addEventListener('click', () => { zoomLevel = Math.max(zoomLevel - 0.15, 0.5); applyZoom(); });
    function applyZoom() {
      const c = $('viewer-canvas');
      if (c) c.style.transform = `scale(${zoomLevel})`;
    }

    function recalcLineItems() {
      const currency = $('field-currency')?.value || 'INR';
      const rows = document.querySelectorAll('#li-rows tr');
      let totalTaxable = 0, totalCGST = 0, totalSGST = 0;
      rows.forEach(row => {
        const qty   = parseFloat(row.querySelector('.li-qty')?.value  || 0);
        const price = parseFloat(row.querySelector('.li-price')?.value || 0);
        const gst   = parseFloat(row.querySelector('.li-gst')?.value  || 18);
        const taxable = qty * price;
        const cgst    = taxable * (gst / 2) / 100;
        const sgst    = cgst;
        const total   = taxable + cgst + sgst;
        const totEl = row.querySelector('[id^="li-total"]');
        if (totEl) totEl.textContent = fmt(total, currency);
        totalTaxable += taxable; totalCGST += cgst; totalSGST += sgst;
      });
      const grand = totalTaxable + totalCGST + totalSGST;
      const set = (id, v) => { const el = $(id); if (el) el.value = fmt(v, currency); };
      set('field-total-taxable', totalTaxable);
      set('field-total-cgst',    totalCGST);
      set('field-total-sgst',    totalSGST);
      set('field-grand-total',   grand);
    }

    document.querySelectorAll('.li-qty, .li-price, .li-gst').forEach(el =>
      el.addEventListener('input', recalcLineItems));
    recalcLineItems();

    // Add / Remove line item rows
    let rowCount = 1;
    $('btn-add-row')?.addEventListener('click', () => {
      rowCount++;
      const currency = $('field-currency')?.value || 'INR';
      const tbody = $('li-rows');
      const tr = document.createElement('tr');
      tr.id = `li-row-${rowCount}`;
      tr.innerHTML = `
        <td style="padding:4px;">${rowCount}</td>
        <td style="padding:4px;"><input type="text" class="field-input" value="Item ${rowCount}" style="width:100%;font-size:10px;padding:3px;"></td>
        <td style="padding:4px;"><input type="text" class="field-input" value="9999" style="width:55px;font-size:10px;padding:3px;"></td>
        <td style="padding:4px;"><input type="number" class="field-input li-qty" value="1" style="width:50px;font-size:10px;padding:3px;"></td>
        <td style="padding:4px;"><input type="number" class="field-input li-price" value="100" style="width:65px;font-size:10px;padding:3px;"></td>
        <td style="padding:4px;"><input type="number" class="field-input li-gst" value="${currency === 'INR' ? 18 : 0}" style="width:45px;font-size:10px;padding:3px;"></td>
        <td style="padding:4px;text-align:right;" id="li-total-${rowCount}">0.00</td>
      `;
      tr.querySelectorAll('.li-qty, .li-price, .li-gst').forEach(el => el.addEventListener('input', recalcLineItems));
      tbody.appendChild(tr);
      recalcLineItems();
    });

    $('btn-remove-row')?.addEventListener('click', () => {
      const tbody = $('li-rows');
      if (tbody.children.length > 1) { tbody.lastElementChild.remove(); rowCount--; recalcLineItems(); }
    });

    // GSTIN validator
    const GSTIN_RE = /^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$/;
    ['field-supplier-gstin', 'field-recipient-gstin'].forEach(id => {
      $(id)?.addEventListener('input', function () {
        const valid = GSTIN_RE.test(this.value.toUpperCase());
        this.style.borderColor = this.value.length > 0 ? (valid ? 'var(--success)' : 'var(--error)') : '';
      });
    });

    // Approve & Update
    $('btn-approve-invoice')?.addEventListener('click', () => {
      const currency = $('field-currency')?.value || 'INR';
      if (currency === 'INR') {
        const gstin = $('field-supplier-gstin')?.value || '';
        if (!GSTIN_RE.test(gstin.toUpperCase())) {
          showToast('Invalid Supplier GSTIN format (expected 15-char pattern).', 'error'); return;
        }
      }
      const invNo = $('field-invoice-number')?.value || 'UNKNOWN';
      const idx   = invoices.findIndex(i => i.no === invNo);
      if (idx >= 0) {
        invoices[idx].status = 'completed';
        invoices[idx].conf = 98;
        invoices[idx].currency = currency;
      }
      renderTable(invoices);
      saveInvoicesToLS(invoices);
      showToast(`Invoice ${invNo} approved and updated!`, 'success');
      setTimeout(() => switchTab('nav-dashboard'), 600);
    });

    // Reprocess
    $('btn-reprocess')?.addEventListener('click', async () => {
      if (!currentInvoiceFullData || !currentInvoiceFullData.transaction_id) {
        showToast('No active invoice selected for reprocessing.', 'warning');
        return;
      }
      showToast('Reprocessing invoice through extraction pipeline…', 'info');
      try {
        const res = await authFetch(`${API}/invoices/${currentInvoiceFullData.transaction_id}/reprocess`, {
          method: 'POST'
        });
        if (res.ok) {
          showToast('Reprocessing started. Reloading data…', 'success');
          // Wait 3 seconds, then reload validation details
          setTimeout(() => {
            loadInvoiceIntoVerification({ transaction_id: currentInvoiceFullData.transaction_id, no: currentInvoiceFullData.invoice_number || 'UNKNOWN' });
          }, 3000);
        } else {
          showToast('Failed to start reprocessing.', 'error');
        }
      } catch (err) {
        showToast('Error reprocessing invoice.', 'error');
      }
    });

    let currentInvoiceFullData = null;
    let currentViewMode = "pdf"; // "pdf" or "ocr"

    $('btn-view-pdf')?.addEventListener('click', () => {
      currentViewMode = "pdf";
      const p = $('btn-view-pdf'); const o = $('btn-view-ocr');
      if (p && o) {
        p.classList.add('active'); p.style.background = 'var(--accent-primary)'; p.style.color = 'white';
        o.classList.remove('active'); o.style.background = ''; o.style.color = '';
      }
      renderVerificationSurface();
    });

    $('btn-view-ocr')?.addEventListener('click', () => {
      currentViewMode = "ocr";
      const p = $('btn-view-pdf'); const o = $('btn-view-ocr');
      if (p && o) {
        o.classList.add('active'); o.style.background = 'var(--accent-primary)'; o.style.color = 'white';
        p.classList.remove('active'); p.style.background = ''; p.style.color = '';
      }
      renderVerificationSurface();
    });

    async function renderVerificationSurface() {
      const surface = $('viewer-canvas');
      if (!surface) return;
      if (!currentInvoiceFullData) {
        surface.innerHTML = 'Select an invoice to preview';
        return;
      }
      if (currentViewMode === "pdf") {
        surface.innerHTML = '<div style="color:var(--text-tertiary);padding:20px;text-align:center;">Loading PDF preview...</div>';
        try {
          const res = await authFetch(`${API}/invoices/${currentInvoiceFullData.transaction_id}/file`);
          if (res.ok) {
            const blob = await res.blob();
            if (surface._objectUrl) {
              URL.revokeObjectURL(surface._objectUrl);
            }
            surface._objectUrl = URL.createObjectURL(blob);
            surface.innerHTML = `<iframe src="${surface._objectUrl}" width="100%" height="680px" style="border:none;border-radius:6px;"></iframe>`;
          } else {
            surface.innerHTML = '<div style="color:var(--text-tertiary);padding:20px;text-align:center;">Failed to load PDF preview (401 or not found).</div>';
          }
        } catch (err) {
          surface.innerHTML = '<div style="color:var(--text-tertiary);padding:20px;text-align:center;">Error loading PDF preview.</div>';
        }
      } else {
        renderOCRBoundingBoxes(currentInvoiceFullData.metadata, currentInvoiceFullData.extracted_data);
      }
    }

    function renderOCRBoundingBoxes(metadata, extractedData) {
      const surface = $('viewer-canvas');
      if (!surface) return;
      if (!metadata || !metadata.length) {
        surface.innerHTML = '<div style="color:var(--text-tertiary);padding:20px;text-align:center;">No OCR word coordinate metadata found. Mode: paddle/glm mock.</div>';
        return;
      }

      const page = metadata[0];
      const words = page.words || [];
      const regions = page.regions || [];

      let maxX = 595, maxY = 842;
      if (words.length) {
        maxX = Math.max(...words.map(w => w.x1), 595);
        maxY = Math.max(...words.map(w => w.bottom), 842);
      } else if (regions.length) {
        regions.forEach(r => {
          if (r.bbox) {
            const b = r.bbox;
            const x1 = b.x1 !== undefined ? b.x1 : (Array.isArray(b) ? b[2] : 0);
            const y1 = b.y1 !== undefined ? b.y1 : (Array.isArray(b) ? b[3] : 0);
            maxX = Math.max(maxX, x1);
            maxY = Math.max(maxY, y1);
          }
        });
      }

      const containerWidth = 500;
      const scale = containerWidth / maxX;
      const containerHeight = maxY * scale;

      let html = `<div style="position:relative;width:${containerWidth}px;height:${containerHeight}px;background:#ffffff;color:#0f172a;border-radius:4px;box-shadow:0 10px 25px rgba(0,0,0,0.5);margin:20px auto;overflow:hidden;font-family:sans-serif;user-select:none;">`;

      // Draw word elements
      if (words.length) {
        words.forEach(w => {
          const left = w.x0 * scale;
          const top = w.top * scale;
          const width = (w.x1 - w.x0) * scale;
          const height = (w.bottom - w.top) * scale;
          const fontSize = Math.max(height * 0.85, 7);
          html += `<span style="position:absolute;left:${left}px;top:${top}px;width:${width}px;height:${height}px;font-size:${fontSize}px;line-height:1;white-space:nowrap;color:rgba(15,23,42,0.8);">${w.text}</span>`;
        });
      } else if (regions.length) {
        regions.forEach(r => {
          if (r.bbox) {
            const b = r.bbox;
            const x0 = b.x0 !== undefined ? b.x0 : (Array.isArray(b) ? b[0] : 0);
            const y0 = b.y0 !== undefined ? b.y0 : (Array.isArray(b) ? b[1] : 0);
            const x1 = b.x1 !== undefined ? b.x1 : (Array.isArray(b) ? b[2] : 0);
            const y1 = b.y1 !== undefined ? b.y1 : (Array.isArray(b) ? b[3] : 0);
            
            const left = x0 * scale;
            const top = y0 * scale;
            const width = (x1 - x0) * scale;
            const height = (y1 - y0) * scale;
            const textLines = (r.content || "").split('\n');
            const fontSize = Math.max(height / (textLines.length || 1) * 0.8, 8);
            html += `<div style="position:absolute;left:${left}px;top:${top}px;width:${width}px;height:${height}px;font-size:${fontSize}px;overflow:hidden;color:rgba(15,23,42,0.9);line-height:1.2;">${r.content || ''}</div>`;
          }
        });
      }

      // Identify coordinates matching key extracted fields
      const highlights = [];
      const addHighlight = (fieldLabel, value, borderClass) => {
        if (!value) return;
        const valStr = value.toString().toLowerCase().trim();
        if (valStr.length < 3) return;

        let matchedWords = [];
        for (let i = 0; i < words.length; i++) {
          if (words[i].text.toLowerCase().includes(valStr) || valStr.includes(words[i].text.toLowerCase())) {
            matchedWords.push(words[i]);
          }
        }

        if (matchedWords.length) {
          const x0 = Math.min(...matchedWords.map(w => w.x0));
          const top = Math.min(...matchedWords.map(w => w.top));
          const x1 = Math.max(...matchedWords.map(w => w.x1));
          const bottom = Math.max(...matchedWords.map(w => w.bottom));
          highlights.push({ fieldLabel, x0, top, x1, bottom, value, borderClass });
        } else if (regions.length) {
          regions.forEach(r => {
            if (r.content && r.content.toLowerCase().includes(valStr) && r.bbox) {
              const b = r.bbox;
              const x0 = b.x0 !== undefined ? b.x0 : (Array.isArray(b) ? b[0] : 0);
              const y0 = b.y0 !== undefined ? b.y0 : (Array.isArray(b) ? b[1] : 0);
              const x1 = b.x1 !== undefined ? b.x1 : (Array.isArray(b) ? b[2] : 0);
              const y1 = b.y1 !== undefined ? b.y1 : (Array.isArray(b) ? b[3] : 0);
              highlights.push({ fieldLabel, x0, top: y0, x1, bottom: y1, value, borderClass });
            }
          });
        }
      };

      if (extractedData) {
        addHighlight("Supplier GSTIN", extractedData.supplier_gstin, "bbox-high");
        addHighlight("Supplier Name", extractedData.supplier_name, "bbox-high");
        addHighlight("Recipient GSTIN", extractedData.recipient_gstin, "bbox-warning");
        addHighlight("Invoice Number", extractedData.invoice_number, "bbox-high");
        addHighlight("Invoice Date", extractedData.invoice_date, "bbox-high");
        addHighlight("Grand Total", extractedData.total_invoice_value, "bbox-high");
      }

      // Draw SVG overlay
      html += `<svg style="position:absolute;top:0;left:0;width:100%;height:100%;pointer-events:none;">`;
      highlights.forEach(h => {
        const left = h.x0 * scale - 4;
        const top = h.top * scale - 4;
        const width = (h.x1 - h.x0) * scale + 8;
        const height = (h.bottom - h.top) * scale + 8;
        const color = h.borderClass === 'bbox-warning' ? '#f59e0b' : '#6366f1';

        html += `
          <rect x="${left}" y="${top}" width="${width}" height="${height}" 
                fill="rgba(99,102,241,0.08)" stroke="${color}" stroke-width="2" 
                style="pointer-events:all;cursor:pointer;rx:4px;"
                title="${h.fieldLabel}: ${h.value}"
                onclick="
                  const input = document.getElementById('${getFieldInputId(h.fieldLabel)}');
                  if (input) {
                    input.focus();
                    input.style.boxShadow = '0 0 10px ${color}';
                    setTimeout(() => { input.style.boxShadow = ''; }, 1500);
                  }
                ">
          </rect>
        `;
      });
      html += `</svg>`;
      html += `</div>`;
      surface.innerHTML = html;
    }

    function getFieldInputId(label) {
      if (label === "Supplier GSTIN") return "field-supplier-gstin";
      if (label === "Supplier Name") return "field-supplier-name";
      if (label === "Recipient GSTIN") return "field-recipient-gstin";
      if (label === "Invoice Number") return "field-invoice-number";
      if (label === "Invoice Date") return "field-invoice-date";
      return "field-grand-total";
    }

    // Currency field listener
    $('field-currency')?.addEventListener('change', function () {
      const curr = this.value;
      if (curr !== 'INR') {
        ['field-supplier-gstin', 'field-recipient-gstin'].forEach(id => {
          const el = $(id);
          if (el) {
            el.value = '';
            el.style.borderColor = '';
          }
        });
      }
      recalcLineItems();
    });

    // Load invoice into verification panel
    async function loadInvoiceIntoVerification(inv) {
      zoomLevel = 1; applyZoom();
      const set = (id, val) => { const el = $(id); if (el) el.value = val; };
      const label = $('hitl-invoice-label');
      if (label) label.textContent = `Invoice Document (${inv.no})`;

      currentInvoiceFullData = null;
      const surface = $('viewer-canvas');
      if (surface) surface.innerHTML = '<div style="color:var(--text-tertiary);">Loading invoice files…</div>';

      if (inv.transaction_id) {
        try {
          const res = await authFetch(`${API}/invoices/${inv.transaction_id}`);
          if (res.ok) {
            const fullInv = await res.json();
            currentInvoiceFullData = fullInv;
            renderVerificationSurface();

            const data = fullInv.extracted_data;
            if (data) {
              set('field-supplier-name',   data.supplier_name   || '');
              set('field-supplier-gstin',  data.supplier_gstin  || '');
              set('field-recipient-gstin', data.recipient_gstin || '');
              set('field-invoice-number',  data.invoice_number  || '');
              set('field-invoice-date',    data.invoice_date ? data.invoice_date.split(' ')[0] : '');
              set('field-currency',        data.currency        || 'INR');
              
              // Render line items in Table row
              const tbody = $('li-rows');
              if (tbody) {
                tbody.innerHTML = '';
                if (data.line_items && data.line_items.length) {
                  rowCount = 0;
                  data.line_items.forEach((item, index) => {
                    rowCount++;
                    const tr = document.createElement('tr');
                    tr.id = `li-row-${rowCount}`;
                    tr.innerHTML = `
                      <td style="padding:4px;">${rowCount}</td>
                      <td style="padding:4px;"><input type="text" class="field-input" value="${item.description || ''}" style="width:100%;font-size:10px;padding:3px;"></td>
                      <td style="padding:4px;"><input type="text" class="field-input" value="${item.hsn_sac || ''}" style="width:55px;font-size:10px;padding:3px;"></td>
                      <td style="padding:4px;"><input type="number" class="field-input li-qty" value="${item.quantity || 0}" style="width:50px;font-size:10px;padding:3px;"></td>
                      <td style="padding:4px;"><input type="number" class="field-input li-price" value="${item.unit_price || 0}" style="width:65px;font-size:10px;padding:3px;"></td>
                      <td style="padding:4px;"><input type="number" class="field-input li-gst" value="${item.cgst_rate ? (item.cgst_rate + (item.sgst_rate || 0)) : 0}" style="width:45px;font-size:10px;padding:3px;"></td>
                      <td style="padding:4px;text-align:right;" id="li-total-${rowCount}">0.00</td>
                    `;
                    tr.querySelectorAll('.li-qty, .li-price, .li-gst').forEach(el => el.addEventListener('input', recalcLineItems));
                    tbody.appendChild(tr);
                  });
                } else {
                  tbody.innerHTML = '<tr id="li-row-1"><td colspan="7" style="text-align:center;padding:12px;color:var(--text-tertiary);">No line items extracted. Click "+ Add Row" to add items.</td></tr>';
                  rowCount = 0;
                }
              }
              recalcLineItems();
              return;
            }
          }
        } catch (_) {}
      }

      // Fallback if no transaction_id or error
      if (surface) {
        surface.innerHTML = `<div style="color:var(--text-tertiary);text-align:center;padding:20px;">PDF file is not available on backend or failed loading.</div>`;
      }
      set('field-supplier-name',  '');
      set('field-supplier-gstin', '');
      set('field-recipient-gstin', '');
      set('field-invoice-number', '');
      set('field-invoice-date', '');
      const tbody = $('li-rows');
      if (tbody) {
        tbody.innerHTML = '<tr id="li-row-1"><td colspan="7" style="text-align:center;padding:12px;color:var(--text-tertiary);">No line items.</td></tr>';
        rowCount = 0;
      }
      recalcLineItems();
    }

    /* ================================================================
       UPLOAD PANEL — OCR ENGINE SELECTOR
    ================================================================ */
    // OCR card click handler
    document.querySelectorAll('.ocr-engine-card').forEach(card => {
      card.addEventListener('click', () => {
        document.querySelectorAll('.ocr-engine-card').forEach(c => c.classList.remove('selected'));
        card.classList.add('selected');
        card.querySelector('input[type="radio"]').checked = true;
      });
    });

    const dropZone   = $('drop-zone');
    const fileInput  = $('file-input');
    const fileLabel  = $('selected-file-name');
    const uploadForm = $('upload-form');
    const progressContainer = $('upload-progress-container');
    const progressFill    = $('upload-progress-fill');
    const progressState   = $('progress-state');
    const progressPercent = $('progress-percent');
    const progressDetail  = $('progress-detail');

    if (dropZone) {
      dropZone.addEventListener('click', () => fileInput?.click());
      dropZone.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') fileInput?.click(); });
      dropZone.addEventListener('dragover', (e) => { e.preventDefault(); dropZone.style.borderColor = 'var(--accent-primary)'; dropZone.style.background = 'rgba(99,102,241,0.05)'; });
      dropZone.addEventListener('dragleave', resetDropZone);
      dropZone.addEventListener('drop', (e) => {
        e.preventDefault(); resetDropZone();
        const dt = e.dataTransfer;
        if (dt?.files.length && fileInput) {
          const transfer = new DataTransfer();
          transfer.items.add(dt.files[0]);
          fileInput.files = transfer.files;
          updateFileLabel();
        }
      });
      fileInput?.addEventListener('change', updateFileLabel);
    }

    function resetDropZone() {
      if (!dropZone) return;
      dropZone.style.borderColor = 'var(--surface-glass-border)';
      dropZone.style.background  = '';
    }

    function updateFileLabel() {
      if (!fileInput || !fileLabel) return;
      if (fileInput.files.length > 0) {
        const f = fileInput.files[0];
        fileLabel.textContent = `✔ Selected: ${f.name}  (${(f.size / 1024 / 1024).toFixed(2)} MB)`;
        fileLabel.style.display = 'block';
      }
    }

    if (uploadForm) {
      uploadForm.addEventListener('submit', (e) => {
        e.preventDefault();
        if (!fileInput?.files.length) { showToast('Please select or drop a file first.', 'warning'); return; }
        if (fileInput.files[0].size / 1024 / 1024 > 25) { showToast('File exceeds 25 MB limit.', 'error'); return; }
        progressContainer.style.display = 'block';
        const submitBtn = $('btn-submit-upload');
        if (submitBtn) { submitBtn.disabled = true; submitBtn.textContent = 'Processing…'; }
        runUploadPipeline();
      });
    }

    async function runUploadPipeline() {
      const file       = fileInput.files[0];
      const selectedOCR = document.querySelector('input[name="ocr_engine"]:checked')?.value || 'paddle';
      const formData   = new FormData();
      formData.append('file', file);
      formData.append('source', $('upload-source').value || 'desktop');
      formData.append('ocr_engine_name', selectedOCR);

      function setProgress(pct, label, detail = '') {
        if (progressFill)    progressFill.style.width = pct + '%';
        if (progressPercent) progressPercent.textContent = pct + '%';
        if (progressState)   progressState.textContent   = label;
        if (progressDetail)  progressDetail.textContent  = detail;
      }

      try {
        setProgress(10, 'Uploading document…', `Engine: ${selectedOCR.toUpperCase()}`);

        const res = await authFetch(`${API}/invoices/upload`, {
          method: 'POST',
          body: formData,
        });

        if (!res.ok) {
          const errBody = await res.json().catch(() => ({}));
          throw new Error(errBody.detail || `HTTP ${res.status}`);
        }

        const data = await res.json();
        const transactionId = data.transaction_id;

        setProgress(30, 'Document received. Starting pipeline…', 'Classifying document type…');

        // Animated progress while polling
        const steps = [
          [40, 'Classifying document…',       'Detecting PDF vs scanned image'],
          [55, 'Running OCR extraction…',      `Using ${selectedOCR === 'glm' ? 'GLM-OCR 0.9B' : 'PaddleOCR'}`],
          [70, 'Validating GST fields…',       'Checking GSTIN patterns and tax math'],
          [82, 'Field mapping…',               'Parsing line items and totals'],
          [90, 'Syncing inventory…',           'Updating SKU ledger'],
        ];
        let stepIdx = 0;
        const animInterval = setInterval(() => {
          if (stepIdx < steps.length) {
            const [pct, label, detail] = steps[stepIdx++];
            setProgress(pct, label, detail);
          }
        }, 2500);

        // Poll for actual completion
        const maxPolls = 30;
        let polls = 0;
        const pollInterval = setInterval(async () => {
          polls++;
          if (polls > maxPolls) {
            clearInterval(pollInterval);
            clearInterval(animInterval);
            setProgress(100, 'Processing timeout — check dashboard', 'Invoice may still be processing in background');
            finishUpload(transactionId, null);
            return;
          }
          try {
            const statusRes = await authFetch(`${API}/invoices/${transactionId}/status`);
            if (!statusRes.ok) return;
            const statusData = await statusRes.json();
            if (['completed', 'flagged_for_review', 'error'].includes(statusData.status)) {
              clearInterval(pollInterval);
              clearInterval(animInterval);
              setProgress(100, 'Pipeline complete!', 'Fetching extracted data…');
              finishUpload(transactionId, statusData);
            }
          } catch (_) {}
        }, 2000);

      } catch (err) {
        showToast(`Upload error: ${err.message}`, 'error');
        console.error(err);
        const submitBtn = $('btn-submit-upload');
        if (submitBtn) { submitBtn.disabled = false; submitBtn.textContent = 'Start Extraction Pipeline'; }
        progressContainer.style.display = 'none';
      }
    }

    async function finishUpload(transactionId, statusData) {
      try {
        const fullRes = await authFetch(`${API}/invoices/${transactionId}`);
        if (fullRes.ok) {
          const fullData = await fullRes.json();
          const selectedOCR = document.querySelector('input[name="ocr_engine"]:checked')?.value || 'paddle';
          const newInv = {
            transaction_id: transactionId,
            no:       fullData.invoice_number || `INV-${transactionId.substring(0, 6).toUpperCase()}`,
            supplier: fullData.supplier_name  || 'EXTRACTED SUPPLIER',
            status:   (statusData?.status || 'flagged_for_review') === 'completed' ? 'completed' : 'review',
            conf:     Math.round(((statusData?.confidence_score) || 0.9) * 100),
            val:      parseFloat(String(fullData.total_value || '0').replace(/[^0-9.]/g, '')),
            currency: fullData.currency || fullData.extracted_data?.currency || 'INR',
            date:     (fullData.created_at || new Date().toISOString()).replace('T', ' ').substring(0, 16),
            ocr:      fullData.ocr_engine || selectedOCR,
          };
          invoices.unshift(newInv);
          renderTable(invoices);
          saveInvoicesToLS(invoices);
          const volEl = $('dash-pipeline-volume');
          if (volEl) volEl.textContent = invoices.length.toLocaleString();
          showToast(`Invoice ${newInv.no} processed and added to dashboard!`, 'success');
        }
      } catch (e) { console.error('finishUpload error:', e); }

      const submitBtn = $('btn-submit-upload');
      if (submitBtn) { submitBtn.disabled = false; submitBtn.textContent = 'Start Extraction Pipeline'; }

      setTimeout(() => {
        progressContainer.style.display = 'none';
        if (fileInput) fileInput.value = '';
        if (fileLabel) fileLabel.style.display = 'none';
        if (progressFill) progressFill.style.width = '0%';
        switchTab('nav-dashboard');
      }, 1200);
    }

    /* ================================================================
       ANALYTICS TAB
    ================================================================ */
    function renderAnalytics() {
      renderBarChart('chart-supplier', groupBy(invoices, 'supplier', 'val'), true);
      renderBarChart('chart-currency', groupBy(invoices, 'currency', 'count'), false);
      renderBarChart('chart-status',   groupBy(invoices, 'status',   'count'), false);
      renderBarChart('chart-ocr',      groupBy(invoices, 'ocr',      'count'), false);

      // Summary stats
      const summaryEl = $('analytics-summary');
      if (summaryEl) {
        const totalSpend = invoices.reduce((s, i) => s + (i.val || 0), 0);
        const avgConf    = invoices.length ? Math.round(invoices.reduce((s, i) => s + (i.conf || 0), 0) / invoices.length) : 0;
        const completed  = invoices.filter(i => i.status === 'completed').length;
        const dupes      = invoices.filter(i => isFraud(i)).length;
        const stats = [
          { label: 'Total Invoices',   value: invoices.length },
          { label: 'Total Spend',      value: fmt(totalSpend) },
          { label: 'Avg Confidence',   value: avgConf + '%' },
          { label: 'Completed',        value: completed },
          { label: 'Pending Review',   value: invoices.length - completed },
          { label: '⚠ Duplicates',     value: dupes },
        ];
        summaryEl.innerHTML = stats.map(s => `
          <div style="background:var(--bg-tertiary);border:1px solid var(--surface-glass-border);border-radius:8px;padding:14px;text-align:center;">
            <div style="font-size:var(--text-xl);font-weight:700;color:var(--text-primary);">${s.value}</div>
            <div style="font-size:10px;color:var(--text-tertiary);margin-top:3px;">${s.label}</div>
          </div>
        `).join('');
      }
    }

    function groupBy(list, key, aggregate) {
      const map = {};
      list.forEach(item => {
        const k = (item[key] || 'Unknown').toString().substring(0, 18);
        if (!map[k]) map[k] = { sum: 0, count: 0 };
        map[k].sum   += (item.val || 0);
        map[k].count += 1;
      });
      return Object.entries(map)
        .map(([k, v]) => ({ label: k, value: aggregate === 'val' ? v.sum : v.count }))
        .sort((a, b) => b.value - a.value)
        .slice(0, 6);
    }

    function renderBarChart(containerId, data, isCurrency) {
      const el = $(containerId);
      if (!el) return;
      const max = Math.max(...data.map(d => d.value), 1);
      el.innerHTML = data.length
        ? data.map(d => `
          <div class="chart-bar-row">
            <div class="chart-bar-label" title="${d.label}">${d.label.length > 12 ? d.label.substring(0,12)+'…' : d.label}</div>
            <div class="chart-bar-bg">
              <div class="chart-bar-fill" style="width:${(d.value / max * 100).toFixed(1)}%"></div>
            </div>
            <div class="chart-bar-val">${isCurrency ? fmt(d.value) : d.value}</div>
          </div>`).join('')
        : '<div style="color:var(--text-tertiary);font-size:12px;padding:16px 0;">No data yet. Upload invoices to see analytics.</div>';
    }

  } // end initApp

  /* ================================================================
     BOOT
  ================================================================ */
  document.addEventListener('DOMContentLoaded', () => {
    initTheme();
    checkSession();
  });

})();
