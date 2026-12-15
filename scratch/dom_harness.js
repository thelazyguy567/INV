/* Minimal DOM shim to execute the REAL frontend/js/app.js and observe
   the three reported-broken flows: theme toggle, currency recalc, delete. */
const fs = require('fs');
const path = require('path');

function mkClassList() {
  const set = new Set();
  return {
    add: (...c) => c.forEach(x => set.add(x)),
    remove: (...c) => c.forEach(x => set.delete(x)),
    toggle: (c, on) => { if (on === undefined) { set.has(c) ? set.delete(c) : set.add(c); } else { on ? set.add(c) : set.delete(c); } },
    contains: (c) => set.has(c),
    _set: set,
  };
}

const registry = {};
function mkEl(id) {
  const listeners = {};
  const el = {
    id: id || '',
    value: '',
    textContent: '',
    innerHTML: '',
    checked: false,
    disabled: false,
    style: {},
    dataset: {},
    files: [],
    classList: mkClassList(),
    children: [],
    _listeners: listeners,
    addEventListener: (ev, cb) => { (listeners[ev] = listeners[ev] || []).push(cb); },
    removeEventListener: () => {},
    dispatch: (ev, evtObj = {}) => { (listeners[ev] || []).forEach(cb => cb(Object.assign({ preventDefault(){}, target: el }, evtObj))); },
    click: () => { (listeners['click'] || []).forEach(cb => cb({ preventDefault(){}, target: el })); },
    querySelector: () => null,
    querySelectorAll: () => [],
    appendChild: (c) => { el.children.push(c); return c; },
    remove: () => {},
    setAttribute: (k, v) => { el.dataset[k] = v; if (k === 'data-theme') documentElement._theme = v; },
    getAttribute: (k) => (k === 'data-theme' ? documentElement._theme : el.dataset[k]),
    focus: () => {},
    requestSubmit: () => {},
    closest: () => null,
  };
  return el;
}

const documentElement = mkEl('html');
documentElement._theme = 'dark';
documentElement.setAttribute = (k, v) => { if (k === 'data-theme') documentElement._theme = v; };
documentElement.getAttribute = (k) => (k === 'data-theme' ? documentElement._theme : undefined);

const domReadyCbs = [];
const doc = {
  documentElement,
  getElementById: (id) => (registry[id] = registry[id] || mkEl(id)),
  querySelector: () => null,
  querySelectorAll: () => [],
  createElement: () => mkEl(''),
  addEventListener: (ev, cb) => { if (ev === 'DOMContentLoaded') domReadyCbs.push(cb); },
  body: mkEl('body'),
};

const store = {};
const localStorage = {
  getItem: (k) => (k in store ? store[k] : null),
  setItem: (k, v) => { store[k] = String(v); },
  removeItem: (k) => { delete store[k]; },
};

global.document = doc;
global.window = { addEventListener() {}, location: { reload() { console.log('  [location.reload called]'); } } };
global.location = global.window.location;
global.localStorage = localStorage;
global.fetch = async () => { throw new Error('offline'); };
global.AbortSignal = { timeout: () => ({}) };
global.setTimeout = (fn) => { return 0; };
global.clearTimeout = () => {};
global.setInterval = () => 0;
global.clearInterval = () => {};
global.requestAnimationFrame = (fn) => fn();
global.confirm = () => true;
global.atob = (s) => Buffer.from(s, 'base64').toString('binary');
global.URL = { createObjectURL: () => 'blob:x', revokeObjectURL(){} };
global.DataTransfer = function(){ this.items={add(){}}; this.files=[]; };
global.Intl = Intl;

const code = fs.readFileSync(path.join(__dirname, '..', 'frontend', 'js', 'app.js'), 'utf8');
try {
  eval(code);
} catch (e) {
  console.log('EVAL ERROR:', e.message);
}

console.log('=== BOOT ===');
console.log('theme before ready:', documentElement._theme);
domReadyCbs.forEach(cb => { try { cb(); } catch (e) { console.log('DOMReady error:', e.message); } });
console.log('theme after initTheme:', documentElement._theme, '| localStorage.inv_theme:', store['inv_theme']);

// Simulate clicking the theme toggle
const btn = registry['btn-theme-toggle'];
console.log('=== THEME TOGGLE ===');
console.log('toggle listeners:', (btn._listeners['click'] || []).length);
btn.click();
console.log('after 1 click -> theme:', documentElement._theme, '| icon:', btn.textContent, '| saved:', store['inv_theme']);
btn.click();
console.log('after 2 click -> theme:', documentElement._theme, '| icon:', btn.textContent, '| saved:', store['inv_theme']);
