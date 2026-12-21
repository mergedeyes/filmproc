'use strict';

// The page holds no simulation code. It sends the settings to the local filmproc server and
// shows the pictures that come back. The list of films, developers and so on also comes from
// the server, so the page always offers exactly what the program supports.

const TOKEN = document.querySelector('meta[name="filmproc-token"]').content;
const $ = (id) => document.getElementById(id);

class Superseded extends Error {}

async function api(path, {json, body, headers = {}, raw = false} = {}) {
  const init = {method: 'POST', headers: {'X-Filmproc-Token': TOKEN, ...headers}};
  if (json !== undefined) {
    init.body = JSON.stringify(json);
    init.headers['Content-Type'] = 'application/json';
  } else if (body !== undefined) {
    init.body = body;
  }
  let res;
  try {
    res = await fetch(path, init);
  } catch {
    throw new Error('The filmproc server is not reachable. Is `filmproc gui` still running?');
  }
  if (!res.ok) {
    let message = `${res.status} ${res.statusText}`;
    try { message = (await res.json()).error || message; } catch { /* not JSON */ }
    throw new Error(message);
  }
  if (raw) return res;
  const data = await res.json();
  if (data.superseded) throw new Superseded();
  return data;
}

// -- state --------------------------------------------------------------------------------

const state = {
  opts: null,
  s: null, // settings: {exposure, development, print, preview}
  photo: null, // {name, width, height}
  images: {original: null, negative: null, positive: null},
  imageSize: null, // [width, height] of the preview pictures
  originalSize: null, // preview size the original picture was made at
  plan: null, // development the server last used: {minutes, temp_c, push}
  tab: 'positive',
  timeSet: false,
  micro: {x: 0.5, y: 0.5, stage: 'fixed', layer: 'all', size_um: 40, section: null},
  view: {fit: true, scale: 1, x: 0, y: 0},
  busy: new Map(),
};

function payload(extra = {}) {
  const development = {...state.s.development};
  if (!state.timeSet) development.minutes = null;
  return {exposure: state.s.exposure, development, print: state.s.print,
          preview: state.s.preview, ...extra};
}

const currentStock = () => state.opts.stocks.find((s) => s.key === state.s.exposure.stock);
const isBW = () => currentStock().kind === 'bw';
const isPrint = () => state.s.print.method === 'print';
const currentDeveloper = () => state.opts.developers.find(
  (d) => d.key === (state.s.development.developer || currentStock().reference_developer));

function getValue(path) {
  return path.split('.').reduce((o, k) => o[k], state.s);
}
function setValue(path, value) {
  const keys = path.split('.');
  const last = keys.pop();
  keys.reduce((o, k) => o[k], state.s)[last] = value;
}
function defaultValue(path) {
  const [group, key] = path.split('.');
  return state.opts.defaults[group][key];
}

// -- formatting ---------------------------------------------------------------------------

const MINUS = '−';
function signed(v, digits = 1) {
  const text = Math.abs(v).toFixed(digits);
  if (Number(text) === 0) return (0).toFixed(digits);
  return (v > 0 ? '+' : MINUS) + text;
}
function stops(v) {
  if (Math.abs(v) < 1e-6) return '0';
  return `${signed(v)} stop${Math.abs(Math.abs(v) - 1) < 1e-6 ? '' : 's'}`;
}
function fmtMinutes(minutes) {
  let whole = Math.floor(minutes);
  let seconds = Math.round((minutes - whole) * 60);
  if (seconds === 60) { whole += 1; seconds = 0; }
  return `${whole}:${String(seconds).padStart(2, '0')}`;
}
function parseMinutes(text) {
  const t = text.trim();
  let value;
  const m = /^(\d+):(\d{1,2}(?:\.\d+)?)$/.exec(t);
  if (m) value = Number(m[1]) + Number(m[2]) / 60;
  else if (/^\d+(?:\.\d+)?$/.test(t)) value = Number(t);
  return value > 0 ? value : null;
}
const fmtInt = (n) => n.toLocaleString('en-US');
function fmtSection(s) {
  return s >= 0.999 ? 'all' : s >= 0.1 ? s.toFixed(2) : s.toPrecision(2);
}
const capital = (s) => s.charAt(0).toUpperCase() + s.slice(1);

function el(tag, className = '', text = '') {
  const e = document.createElement(tag);
  if (className) e.className = className;
  if (text) e.textContent = text;
  return e;
}

// -- busy indicator and messages ----------------------------------------------------------

function busy(kind, text, on) {
  if (on) state.busy.set(kind, text);
  else state.busy.delete(kind);
  const texts = [...state.busy.values()];
  $('busy').hidden = texts.length === 0;
  $('busy-text').textContent = texts[texts.length - 1] || '';
}

let toastTimer = null;
function toast(message) {
  const box = $('toast');
  box.textContent = message;
  box.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { box.hidden = true; }, 7000);
}

function download(blob, name) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
}

// -- settings panel -----------------------------------------------------------------------

function stockChanged(before) {
  const oldKind = state.opts.stocks.find((s) => s.key === before).kind;
  state.s.exposure.ei = null;
  state.s.development.push = 0;
  if (currentStock().kind !== oldKind) {
    state.s.development.developer = null;
    state.s.development.temp_c = null;
    state.s.exposure.camera_filter = null;
    state.timeSet = false;
  }
  state.micro.layer = 'all';
  buildMicroLayers();
}

function eiChanged() {
  // Rating the film faster usually means developing it longer: let the push follow.
  if (state.timeSet) return;
  const ei = state.s.exposure.ei || currentStock().iso;
  const push = Math.round(Math.log2(ei / currentStock().iso) * 2) / 2;
  state.s.development.push = Math.min(3, Math.max(-2, push));
}

function developerChanged(before) {
  const kind = (key) => state.opts.developers.find((d) => d.key === key);
  if (before && state.s.development.developer && kind(before).temp_ref !== currentDeveloper().temp_ref) {
    state.s.development.temp_c = null;
  }
}

function eiOptions() {
  const iso = currentStock().iso;
  const list = [];
  for (const factor of [0.5, 1, 2, 4, 8]) {
    const ei = iso * factor;
    const n = Math.log2(factor);
    const note = n === 0 ? 'box speed' : `${Math.abs(n)} stop${Math.abs(n) === 1 ? '' : 's'} ${n > 0 ? 'faster' : 'slower'}`;
    list.push([factor === 1 ? '' : String(ei), `EI ${ei} (${note})`]);
  }
  return list;
}

function developerOptions() {
  const stock = currentStock();
  const reference = state.opts.developers.find((d) => d.key === stock.reference_developer);
  const others = state.opts.developers.filter((d) => d.kind === stock.kind && d.key !== reference.key);
  // Mark the standard developer only where there is a choice; C-41 is the only colour one.
  const list = [['', others.length ? `${reference.name} (standard)` : reference.name]];
  for (const d of others) list.push([d.key, d.name]);
  return list;
}

function planText() {
  const p = state.plan;
  if (!p) return 'The development time appears after the first preview.';
  const push = Math.abs(p.push) >= 0.05 ? `, push ${signed(p.push)}` : '';
  return `Developing for ${fmtMinutes(p.minutes)} at ${p.temp_c} °C${push}.`;
}

const nullable = (v) => (v === '' ? null : v);
const nullableNumber = (v) => (v === '' ? null : Number(v));

function panelSpec() {
  const formatOf = () => state.opts.formats.find((f) => f.key === state.s.exposure.film_format);
  return [
    {title: 'Film', rows: [
      {path: 'exposure.stock', label: 'Film stock', type: 'select', curves: true,
       options: () => state.opts.stocks.map((s) => [s.key, s.name]),
       note: () => currentStock().summary, onChange: stockChanged},
      {path: 'exposure.film_format', label: 'Format', type: 'select',
       options: () => state.opts.formats.map((f) => [f.key, f.name]),
       note: () => `${formatOf().width_mm} × ${formatOf().height_mm} mm. Smaller frames show more grain.`},
      {path: 'preview', label: 'Preview size', type: 'select', parse: Number,
       options: () => [[800, '800 px, fastest'], [1200, '1200 px'], [2000, '2000 px'],
                       [0, 'Full size, slow']],
       note: 'Bigger previews show the grain in more detail.'},
    ]},
    {title: 'Exposure', rows: [
      {path: 'exposure.ev', label: 'Exposure', type: 'range', min: -3, max: 3, step: 1 / 3,
       fmt: stops},
      {path: 'exposure.ei', label: 'Rated at', type: 'select', parse: nullableNumber,
       options: eiOptions, onChange: eiChanged, curves: true},
      {path: 'exposure.camera_filter', label: 'Lens filter', type: 'select', parse: nullable,
       visible: isBW,
       options: () => [['', 'None'], ...state.opts.filters.map((f) => [f.key, f.description])]},
      {path: 'exposure.headroom', label: 'Highlight headroom', type: 'range', min: 0, max: 3,
       step: 0.25, fmt: (v) => `${v.toFixed(2)} stops`},
      {path: 'exposure.input_contrast', label: 'Contrast in the photo', type: 'range', min: 1,
       max: 1.6, step: 0.05, fmt: (v) => v.toFixed(2)},
      {path: 'exposure.seed', label: 'Grain seed', type: 'seed'},
    ]},
    {title: 'Development', rows: [
      {path: 'development.developer', label: 'Developer', type: 'select', parse: nullable,
       options: developerOptions, curves: true, onChange: developerChanged,
       note: () => currentDeveloper().summary},
      {path: 'development.agitation', label: 'Agitation', type: 'select', curves: true,
       options: () => state.opts.agitation.map((a) => [a, capital(a)])},
      {path: 'development.push', label: 'Push / pull', type: 'range', min: -2, max: 3,
       step: 0.5, fmt: stops, curves: true, disabled: () => state.timeSet},
      {path: 'development.minutes', label: 'Time', type: 'time', curves: true},
      {path: 'development.temp_c', label: 'Temperature', type: 'number', curves: true,
       unit: '°C', min: 15, max: 45, step: 0.5, placeholder: () => String(currentDeveloper().temp_ref)},
      {type: 'info', text: planText},
    ]},
    {title: 'Curves', custom: buildCurves},
    {title: 'Print', rows: [
      {path: 'print.method', label: 'Method', type: 'segmented',
       options: [['print', 'Print'], ['scan', 'Scan']]},
      {path: 'print.timing', label: 'Exposure', type: 'segmented',
       options: [['metered', 'Grey card'], ['auto', 'Average']],
       note: () => (state.s.print.timing === 'metered'
         ? 'Timed from a grey card on the same film, like a darkroom printer.'
         : 'Timed so the picture averages to mid grey, like a lab machine.')},
      {path: 'print.brightness', label: 'Brightness', type: 'range', min: -2, max: 2,
       step: 1 / 6, fmt: stops},
      {path: 'print.contrast', label: 'Contrast', type: 'range', min: 0.6, max: 1.6, step: 0.05,
       fmt: (v) => `× ${v.toFixed(2)}`},
      {path: 'print.grade', label: 'Paper grade', type: 'range', min: state.opts.grades[0],
       max: state.opts.grades[1], step: 0.5, fmt: (v) => v.toFixed(1),
       visible: () => isBW() && isPrint()},
      {path: 'print.filter_y', label: 'Yellow filter', type: 'range', min: -40, max: 40, step: 1,
       fmt: (v) => `${signed(v, 0)} CC`, visible: () => !isBW() && isPrint()},
      {path: 'print.filter_m', label: 'Magenta filter', type: 'range', min: -40, max: 40,
       step: 1, fmt: (v) => `${signed(v, 0)} CC`, visible: () => !isBW() && isPrint()},
      {type: 'info', visible: () => !isBW() && isPrint(),
       text: () => 'Adding a filter removes its colour from the print.'},
      {path: 'print.enlarger', label: 'Enlarger', type: 'segmented',
       options: state.opts.enlargers.map((e) => [e, capital(e)]),
       visible: () => isBW() && isPrint()},
      {path: 'print.paper_tone', label: 'Paper tone', type: 'segmented',
       options: state.opts.paper_tones.map((t) => [t, capital(t)]),
       visible: () => isBW() && isPrint()},
      {path: 'print.blur_um', label: 'Lens blur', type: 'range', min: 0, max: 10, step: 0.5,
       fmt: (v) => `${v.toFixed(1)} µm`},
    ]},
  ];
}

let rows = [];

function buildPanel() {
  const panel = $('panel');
  panel.textContent = '';
  rows = [];
  for (const section of panelSpec()) {
    const box = el('section', 'section');
    const heading = el('h2');
    const toggle = el('button', '', section.title);
    toggle.type = 'button';
    toggle.setAttribute('aria-expanded', 'true');
    toggle.addEventListener('click', () => {
      const collapsed = box.classList.toggle('collapsed');
      toggle.setAttribute('aria-expanded', String(!collapsed));
    });
    heading.append(toggle);
    const body = el('div', 'section-body');
    box.append(heading, body);
    if (section.custom) section.custom(body);
    for (const spec of section.rows || []) rows.push(buildRow(spec, body));
    panel.append(box);
  }
}

function labelled(spec, container) {
  const wrap = el('label', 'row');
  wrap.append(el('span', 'row-label', spec.label));
  container.append(wrap);
  return wrap;
}

function addNote(spec, container) {
  if (!spec.note) return null;
  const note = el('p', 'note');
  container.append(note);
  return note;
}

function noteText(spec) {
  return typeof spec.note === 'function' ? spec.note() : spec.note;
}

function buildRow(spec, container) {
  switch (spec.type) {
    case 'select': {
      const wrap = labelled(spec, container);
      const select = el('select');
      wrap.append(select);
      const note = addNote(spec, container);
      let optionsKey = '';
      select.addEventListener('change', () => commit(spec, (spec.parse || String)(select.value)));
      return {spec, elements: [wrap, note], update() {
        const options = spec.options();
        const key = JSON.stringify(options);
        if (key !== optionsKey) {
          select.textContent = '';
          for (const [value, text] of options) select.append(new Option(text, String(value)));
          optionsKey = key;
        }
        const value = getValue(spec.path);
        select.value = value === null || value === undefined ? '' : String(value);
        if (note) note.textContent = noteText(spec);
      }};
    }
    case 'range': {
      const wrap = el('div', 'slider');
      const head = el('div', 'row-head');
      const label = el('span', 'row-label resettable', spec.label);
      label.title = 'Double-click to reset';
      const value = el('span', 'value');
      head.append(label, value);
      const input = el('input');
      Object.assign(input, {type: 'range', min: spec.min, max: spec.max, step: spec.step});
      input.setAttribute('aria-label', spec.label);
      wrap.append(head, input);
      container.append(wrap);
      input.addEventListener('input', () => {
        const v = Number(input.value);
        value.textContent = spec.fmt(v);
        commit(spec, v, {live: true});
      });
      label.addEventListener('dblclick', () => commit(spec, defaultValue(spec.path)));
      return {spec, elements: [wrap], update() {
        const v = getValue(spec.path);
        input.value = v;
        value.textContent = spec.fmt(v);
        const disabled = spec.disabled ? spec.disabled() : false;
        input.disabled = disabled;
        wrap.classList.toggle('disabled', disabled);
      }};
    }
    case 'segmented': {
      const wrap = el('div', 'row');
      wrap.append(el('span', 'row-label', spec.label));
      const group = el('div', 'segmented');
      group.setAttribute('role', 'group');
      group.setAttribute('aria-label', spec.label);
      for (const [value, text] of spec.options) {
        const b = el('button', '', text);
        b.type = 'button';
        b.dataset.value = value;
        b.addEventListener('click', () => commit(spec, value));
        group.append(b);
      }
      wrap.append(group);
      container.append(wrap);
      const note = addNote(spec, container);
      return {spec, elements: [wrap, note], update() {
        const v = getValue(spec.path);
        for (const b of group.children) {
          b.classList.toggle('active', b.dataset.value === v);
          b.setAttribute('aria-pressed', String(b.dataset.value === v));
        }
        if (note) note.textContent = noteText(spec);
      }};
    }
    case 'number': {
      const wrap = labelled(spec, container);
      const inputs = el('span', 'inputs');
      const input = el('input');
      Object.assign(input, {type: 'number', min: spec.min, max: spec.max, step: spec.step});
      inputs.append(input, el('span', 'muted', spec.unit));
      wrap.append(inputs);
      input.addEventListener('change', () => commit(spec, nullableNumber(input.value)));
      return {spec, elements: [wrap], update() {
        const v = getValue(spec.path);
        if (document.activeElement !== input) input.value = v === null ? '' : v;
        input.placeholder = spec.placeholder();
      }};
    }
    case 'seed': {
      const wrap = labelled(spec, container);
      const inputs = el('span', 'inputs');
      const input = el('input');
      Object.assign(input, {type: 'number', min: 0, step: 1, className: 'seed'});
      const again = el('button', '', 'New');
      again.type = 'button';
      again.title = 'New random grain';
      inputs.append(input, again);
      wrap.append(inputs);
      input.addEventListener('change', () => {
        const v = Math.abs(Math.trunc(Number(input.value)));
        commit(spec, Number.isFinite(v) ? v : 0);
      });
      again.addEventListener('click', (e) => {
        e.preventDefault();
        commit(spec, Math.floor(Math.random() * 2 ** 31));
      });
      return {spec, elements: [wrap], update() { input.value = getValue(spec.path); }};
    }
    case 'time': {
      const wrap = el('div', 'row');
      wrap.append(el('span', 'row-label', spec.label));
      const inputs = el('span', 'inputs');
      const check = el('input');
      check.type = 'checkbox';
      const checkLabel = el('label');
      checkLabel.append(check, document.createTextNode('Set'));
      const input = el('input');
      input.type = 'text';
      input.setAttribute('aria-label', 'Development time in minutes or m:ss');
      inputs.append(checkLabel, input);
      wrap.append(inputs);
      container.append(wrap);
      check.addEventListener('change', () => {
        state.timeSet = check.checked;
        if (state.timeSet && !state.s.development.minutes) {
          state.s.development.minutes = state.plan ? Math.round(state.plan.minutes * 60) / 60 : 6.75;
        }
        commit(spec, state.s.development.minutes);
      });
      input.addEventListener('change', () => {
        const minutes = parseMinutes(input.value);
        if (minutes === null) {
          toast('Enter the time as minutes (6.5) or minutes and seconds (6:30).');
          refreshPanel();
          return;
        }
        commit(spec, minutes);
      });
      return {spec, elements: [wrap], update() {
        check.checked = state.timeSet;
        input.disabled = !state.timeSet;
        input.value = state.timeSet ? fmtMinutes(state.s.development.minutes) : '';
        input.placeholder = state.plan ? fmtMinutes(state.plan.minutes) : 'm:ss';
      }};
    }
    case 'info': {
      const p = el('p', 'info');
      container.append(p);
      return {spec, elements: [p], update() { p.textContent = spec.text(); }};
    }
    default:
      throw new Error(`unknown control type ${spec.type}`);
  }
}

function refreshPanel(skip = null) {
  for (const row of rows) {
    const visible = row.spec.visible ? row.spec.visible() : true;
    for (const e of row.elements) if (e) e.hidden = !visible;
    if (visible && row.spec !== skip) row.update();
  }
  $('positive-tab').textContent = isPrint() ? 'Print' : 'Scan';
}

function commit(spec, value, {live = false} = {}) {
  const before = getValue(spec.path);
  setValue(spec.path, value);
  if (spec.onChange) spec.onChange(before, value);
  refreshPanel(live ? spec : null);
  schedulePreview(live ? 150 : 0);
  if (spec.curves) scheduleCurves();
}

// -- preview ------------------------------------------------------------------------------

let previewTimer = null;
let previewSeq = 0;

function schedulePreview(delay = 0) {
  if (!state.photo) return;
  clearTimeout(previewTimer);
  previewTimer = setTimeout(runPreview, delay);
}

async function runPreview() {
  const seq = ++previewSeq;
  busy('preview', 'Developing…', true);
  try {
    const wantOriginal = state.originalSize !== state.s.preview;
    const r = await api('/api/preview', {json: payload({original: wantOriginal})});
    if (seq !== previewSeq) return;
    if (r.original) {
      state.images.original = r.original;
      state.originalSize = state.s.preview;
    }
    state.images.negative = r.negative;
    state.images.positive = r.positive;
    state.plan = r.plan;
    $('status').textContent = `${r.status.join(' · ')} · ${r.seconds.toFixed(1)} s`;
    $('status').title = r.status.join('\n');
    refreshPanel();
    await showTab(state.tab);
  } catch (err) {
    if (!(err instanceof Superseded) && seq === previewSeq) toast(err.message);
  } finally {
    if (seq === previewSeq) busy('preview', '', false);
  }
}

// -- picture viewer -----------------------------------------------------------------------

async function setPicture(src) {
  const pic = $('picture');
  if (!src) {
    pic.hidden = true;
    return;
  }
  if (pic.getAttribute('src') !== src) {
    // Decode first, so the old picture stays until the new one can replace it at once.
    const next = new Image();
    next.src = src;
    try { await next.decode(); } catch { return; }
    pic.src = src;
    const size = [next.naturalWidth, next.naturalHeight];
    if (!state.imageSize || size[0] !== state.imageSize[0] || size[1] !== state.imageSize[1]) {
      state.imageSize = size;
      state.view.fit = true;
    }
  }
  pic.hidden = false;
  applyView();
}

function applyView() {
  if (!state.imageSize) return;
  const stage = $('stage');
  const pic = $('picture');
  const [w, h] = state.imageSize;
  const v = state.view;
  if (v.fit) {
    v.scale = Math.min((stage.clientWidth - 32) / w, (stage.clientHeight - 32) / h);
    v.x = (stage.clientWidth - w * v.scale) / 2;
    v.y = (stage.clientHeight - h * v.scale) / 2;
  }
  pic.style.width = `${w}px`;
  pic.style.height = `${h}px`;
  pic.style.transform = `translate(${v.x}px, ${v.y}px) scale(${v.scale})`;
  const percent = Math.round(v.scale * window.devicePixelRatio * 100);
  pic.classList.toggle('pixelated', percent > 100);
  $('zoom-level').textContent = v.fit ? `Fit (${percent}%)` : `${percent}%`;
}

function zoomAt(scale, mx, my) {
  const v = state.view;
  scale = Math.min(16, Math.max(0.05, scale));
  v.x = mx - ((mx - v.x) * scale) / v.scale;
  v.y = my - ((my - v.y) * scale) / v.scale;
  v.scale = scale;
  v.fit = false;
  applyView();
}

function wireViewer() {
  const stage = $('stage');
  const pic = $('picture');
  stage.addEventListener('wheel', (e) => {
    if (!state.imageSize || state.tab === 'microscope') return;
    e.preventDefault();
    const rect = stage.getBoundingClientRect();
    const step = e.deltaMode === 1 ? e.deltaY * 0.05 : e.deltaY * 0.0015;
    zoomAt(state.view.scale * Math.exp(-step), e.clientX - rect.left, e.clientY - rect.top);
  }, {passive: false});

  let drag = null;
  pic.addEventListener('pointerdown', (e) => {
    if (e.button !== 0) return;
    drag = {x: e.clientX, y: e.clientY, vx: state.view.x, vy: state.view.y};
    pic.setPointerCapture(e.pointerId);
    stage.classList.add('dragging');
  });
  pic.addEventListener('pointermove', (e) => {
    if (!drag) return;
    state.view.x = drag.vx + e.clientX - drag.x;
    state.view.y = drag.vy + e.clientY - drag.y;
    state.view.fit = false;
    applyView();
  });
  const endDrag = () => { drag = null; stage.classList.remove('dragging'); };
  pic.addEventListener('pointerup', endDrag);
  pic.addEventListener('pointercancel', endDrag);
  pic.addEventListener('dblclick', (e) => {
    const rect = stage.getBoundingClientRect();
    if (state.view.fit) zoomAt(1 / window.devicePixelRatio, e.clientX - rect.left, e.clientY - rect.top);
    else { state.view.fit = true; applyView(); }
  });

  $('zoom-fit').addEventListener('click', () => { state.view.fit = true; applyView(); });
  $('zoom-100').addEventListener('click', () => {
    zoomAt(1 / window.devicePixelRatio, stage.clientWidth / 2, stage.clientHeight / 2);
  });
  new ResizeObserver(() => { if (state.view.fit) applyView(); }).observe(stage);

  // Dropping a photo anywhere opens it; without this the browser would navigate to the file.
  window.addEventListener('dragover', (e) => {
    e.preventDefault();
    stage.classList.add('drop-target');
  });
  window.addEventListener('dragleave', (e) => {
    if (e.relatedTarget === null) stage.classList.remove('drop-target');
  });
  window.addEventListener('drop', (e) => {
    e.preventDefault();
    stage.classList.remove('drop-target');
    if ($('batch-dialog').open) return;
    const file = e.dataTransfer.files[0];
    if (file) openPhoto(file);
  });
}

async function showTab(tab) {
  state.tab = tab;
  for (const b of document.querySelectorAll('.tabs [data-tab]')) {
    b.classList.toggle('active', b.dataset.tab === tab);
    b.setAttribute('aria-selected', String(b.dataset.tab === tab));
  }
  const micro = tab === 'microscope';
  $('empty').hidden = Boolean(state.photo);
  $('microscope').hidden = !(micro && state.photo);
  $('zoom-tools').hidden = micro;
  if (micro) {
    $('picture').hidden = true;
    if (state.photo) {
      $('micro-overview').src = state.images.positive || state.images.original;
      placeMarker();
      updateMicroNote();
      scheduleMicroscope(0);
    }
    return;
  }
  await setPicture(state.photo ? state.images[tab] : null);
}

// -- opening a photo ----------------------------------------------------------------------

async function openPhoto(file) {
  busy('open', 'Opening…', true);
  try {
    const r = await api(`/api/open?preview=${state.s.preview}`,
                        {body: file, headers: {'X-Filename': encodeURIComponent(file.name)}});
    state.photo = {name: r.name, width: r.width, height: r.height};
    state.images = {original: r.original, negative: null, positive: null};
    state.originalSize = state.s.preview;
    state.imageSize = null;
    state.micro.x = 0.5;
    state.micro.y = 0.5;
    $('photo-name').textContent = `${r.name} · ${r.width} × ${r.height} px`;
    $('export-btn').disabled = false;
    await showTab(state.tab === 'microscope' ? 'positive' : state.tab);
    schedulePreview(0);
  } catch (err) {
    toast(err.message);
  } finally {
    busy('open', '', false);
  }
}

// -- microscope ---------------------------------------------------------------------------

let microTimer = null;
let microSeq = 0;

function scheduleMicroscope(delay = 150) {
  if (!state.photo || state.tab !== 'microscope') return;
  clearTimeout(microTimer);
  microTimer = setTimeout(runMicroscope, delay);
}

async function runMicroscope() {
  const seq = ++microSeq;
  const box = document.querySelector('.micro-main');
  const side = Math.max(200, Math.min(box.clientWidth, box.clientHeight) - 32);
  const pixels = Math.round(Math.min(1600, side * window.devicePixelRatio));
  busy('micro', 'Looking through the microscope…', true);
  try {
    const r = await api('/api/microscope', {json: payload({microscope: {...state.micro, pixels}})});
    if (seq !== microSeq) return;
    $('micro-image').src = r.image;
    const i = r.info;
    const what = 'latent' in i
      ? `${fmtInt(i.latent)} with a latent image`
      : `${fmtInt(i.developed)} developed`;
    $('micro-info').textContent = `${fmtInt(i.grains)} grains in view, ${what}. `
      + `Section: ${fmtSection(i.section)} of the emulsion thickness.`;
  } catch (err) {
    if (seq === microSeq) toast(err.message);
  } finally {
    if (seq === microSeq) busy('micro', '', false);
  }
}

function placeMarker() {
  const marker = $('micro-marker');
  marker.style.left = `${state.micro.x * 100}%`;
  marker.style.top = `${state.micro.y * 100}%`;
}

function updateMicroNote() {
  const notes = {
    latent: 'Silver halide crystals before development. A dot marks a crystal with a latent image.',
    developed: 'Developed grains have turned into silver. The undeveloped crystals are still there.',
    fixed: isBW()
      ? 'The finished negative: the fixer has removed the undeveloped crystals.'
      : 'The finished negative: silver and crystals are gone, only the dye clouds are left.',
  };
  $('micro-stage-note').textContent = notes[state.micro.stage];
  for (const b of $('micro-stage').children) {
    b.classList.toggle('active', b.dataset.value === state.micro.stage);
    b.setAttribute('aria-pressed', String(b.dataset.value === state.micro.stage));
  }
}

function buildMicroLayers() {
  const select = $('micro-layer');
  select.textContent = '';
  select.append(new Option('All layers', 'all'));
  for (const layer of currentStock().layers) {
    select.append(new Option(`${capital(layer)}-sensitive`, layer));
  }
  select.value = state.micro.layer;
}

function wireMicroscope() {
  $('micro-overview-box').addEventListener('click', (e) => {
    const rect = $('micro-overview').getBoundingClientRect();
    state.micro.x = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width));
    state.micro.y = Math.min(1, Math.max(0, (e.clientY - rect.top) / rect.height));
    placeMarker();
    scheduleMicroscope(0);
  });
  for (const b of $('micro-stage').children) {
    b.addEventListener('click', () => {
      state.micro.stage = b.dataset.value;
      updateMicroNote();
      scheduleMicroscope(0);
    });
  }
  $('micro-layer').addEventListener('change', (e) => {
    state.micro.layer = e.target.value;
    scheduleMicroscope(0);
  });
  $('micro-size').addEventListener('change', (e) => {
    state.micro.size_um = Number(e.target.value);
    scheduleMicroscope(0);
  });
  $('micro-section').addEventListener('change', (e) => {
    state.micro.section = nullableNumber(e.target.value);
    scheduleMicroscope(0);
  });
}

// -- curves -------------------------------------------------------------------------------

const LAYER_COLOURS = {blue: '#7d9cf0', green: '#79c27f', red: '#ec7b72'};
let curvesBox = null;
let curvesTimer = null;
let curvesSeq = 0;

function buildCurves(body) {
  body.classList.add('curves');
  const title = el('p', 'info');
  const plot = el('div');
  const table = el('table');
  body.append(title, plot, table);
  curvesBox = {title, plot, table};
}

function scheduleCurves(delay = 250) {
  clearTimeout(curvesTimer);
  curvesTimer = setTimeout(runCurves, delay);
}

async function runCurves() {
  const seq = ++curvesSeq;
  try {
    const r = await api('/api/curves', {json: payload()});
    if (seq === curvesSeq) drawCurves(r);
  } catch (err) {
    if (seq === curvesSeq) toast(err.message);
  }
}

function drawCurves(r) {
  const W = 296;
  const H = 178;
  const left = 24;
  const right = W - 4;
  const top = 6;
  const bottom = H - 16;
  const s0 = r.stops[0];
  const s1 = r.stops[r.stops.length - 1];
  const dMax = Math.max(3, Math.ceil(Math.max(...r.density.flat()) * 2) / 2);
  const x = (s) => left + ((s - s0) / (s1 - s0)) * (right - left);
  const y = (d) => bottom - (d / dMax) * (bottom - top);
  const parts = [];
  for (let d = 0; d <= dMax + 1e-9; d += 0.5) {
    parts.push(`<line class="grid" x1="${left}" x2="${right}" y1="${y(d)}" y2="${y(d)}"/>`);
    if (Number.isInteger(d)) {
      parts.push(`<text class="axis-text" x="${left - 4}" y="${y(d) + 3}" text-anchor="end">${d}</text>`);
    }
  }
  for (let s = Math.ceil(s0 / 2) * 2; s <= s1; s += 2) {
    parts.push(`<line class="grid" x1="${x(s)}" x2="${x(s)}" y1="${top}" y2="${bottom}"/>`);
    if (s % 4 === 0 && x(s) <= right - 10) {
      const label = s === 0 ? '0' : (s > 0 ? `+${s}` : `${MINUS}${-s}`);
      parts.push(`<text class="axis-text" x="${x(s)}" y="${H - 4}" text-anchor="middle">${label}</text>`);
    }
  }
  parts.push(`<line class="grey-card" x1="${x(0)}" x2="${x(0)}" y1="${top}" y2="${bottom}"/>`);
  const speed = r.speed_point.reduce((a, b) => a + b, 0) / r.speed_point.length;
  parts.push(`<line class="speed" x1="${x(speed)}" x2="${x(speed)}" y1="${top}" y2="${bottom}"/>`);
  r.density.forEach((row, i) => {
    const d = row.map((v, k) => `${k ? 'L' : 'M'}${x(r.stops[k]).toFixed(1)},${y(v).toFixed(1)}`).join('');
    const colour = LAYER_COLOURS[r.layers[i]] || '#d6d6d6';
    parts.push(`<path d="${d}" stroke="${colour}"/>`);
  });
  curvesBox.plot.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Characteristic curves: density against exposure in stops">${parts.join('')}</svg>`;
  curvesBox.title.textContent = `${r.title}${Math.abs(r.push) >= 0.05 ? `, push ${signed(r.push)}` : ''}. `
    + 'Density against exposure in stops; the solid line is the grey card, the dashed line the speed point.';

  const head = '<tr><th>Layer</th><th>Fog</th><th>Speed</th><th>Gradient</th><th>Grain</th></tr>';
  const body = r.layers.map((name, i) => `<tr><td>${capital(name)}</td><td>${r.fog[i].toFixed(2)}</td>`
    + `<td>${signed(r.speed_point[i], 2)}</td><td>${r.gradient[i].toFixed(2)}</td>`
    + `<td>${r.granularity[i].toFixed(1)}</td></tr>`).join('');
  curvesBox.table.innerHTML = head + body;
}

// -- export -------------------------------------------------------------------------------

function filenameFrom(disposition) {
  const m = /filename="([^"]+)"/.exec(disposition || '');
  return m ? m[1] : null;
}

function openExport() {
  const select = $('export-width');
  select.textContent = '';
  const {width, height} = state.photo;
  select.append(new Option(`Same as the photo (${width} × ${height} px)`, ''));
  for (const size of [4000, 3000, 2000, 1200]) {
    if (size < Math.max(width, height)) select.append(new Option(`${size} px long edge`, String(size)));
  }
  $('export-positive').textContent = isPrint() ? 'Print' : 'Scan';
  $('export-dialog').returnValue = '';
  $('export-dialog').showModal();
}

async function runExport() {
  busy('export', 'Exporting at full size…', true);
  try {
    const res = await api('/api/export', {raw: true, json: payload({
      what: $('export-what').value,
      width: nullableNumber($('export-width').value),
      output_type: $('export-type').value,
    })});
    download(await res.blob(), filenameFrom(res.headers.get('Content-Disposition')) || 'filmproc');
  } catch (err) {
    toast(err.message);
  } finally {
    busy('export', '', false);
  }
}

// -- batch --------------------------------------------------------------------------------

let batchRun = null;

async function runBatch() {
  const files = [...$('batch-files').files];
  if (!files.length) { toast('Choose one or more photos first.'); return; }
  const outputs = [];
  if ($('batch-positive').checked) outputs.push('positive');
  if ($('batch-negative').checked) outputs.push('negative');
  if (!outputs.length) { toast('Choose what to save.'); return; }

  const list = $('batch-list');
  list.textContent = '';
  const items = files.map((f) => list.appendChild(el('li', '', `${f.name}: waiting`)));
  const progress = $('batch-progress');
  Object.assign(progress, {hidden: false, max: files.length, value: 0});
  $('batch-start').disabled = true;
  $('batch-close').textContent = 'Stop';
  batchRun = {cancelled: false};
  busy('batch', 'Batch running…', true);
  let id = null;
  let done = 0;
  try {
    ({id} = await api('/api/batch/start', {json: payload({
      outputs, width: nullableNumber($('batch-width').value), output_type: $('batch-type').value,
    })}));
    for (const [i, file] of files.entries()) {
      if (batchRun.cancelled) {
        items[i].textContent = `${file.name}: stopped`;
        continue;
      }
      items[i].textContent = `${file.name}: developing…`;
      try {
        await api(`/api/batch/${id}/add`, {body: file,
                                           headers: {'X-Filename': encodeURIComponent(file.name)}});
        items[i].textContent = `${file.name}: done`;
        items[i].className = 'done';
        done += 1;
      } catch (err) {
        items[i].textContent = `${file.name}: ${err.message}`;
        items[i].className = 'failed';
      }
      progress.value = i + 1;
    }
    if (done > 0) {
      const res = await api(`/api/batch/${id}/finish`, {raw: true});
      download(await res.blob(), 'filmproc-batch.zip');
    } else {
      await api(`/api/batch/${id}/cancel`);
    }
  } catch (err) {
    toast(err.message);
    if (id) api(`/api/batch/${id}/cancel`).catch(() => {});
  } finally {
    batchRun = null;
    busy('batch', '', false);
    $('batch-start').disabled = false;
    $('batch-close').textContent = 'Close';
  }
}

function wireDialogs() {
  $('export-btn').addEventListener('click', openExport);
  $('export-dialog').addEventListener('close', () => {
    if ($('export-dialog').returnValue === 'export') runExport();
  });
  $('batch-btn').addEventListener('click', () => {
    $('batch-positive-label').textContent = isPrint() ? 'Print' : 'Scan';
    $('batch-dialog').showModal();
  });
  $('batch-start').addEventListener('click', runBatch);
  $('batch-close').addEventListener('click', () => {
    if (batchRun) batchRun.cancelled = true;
    else $('batch-dialog').close();
  });
  $('batch-dialog').addEventListener('cancel', (e) => {
    // Escape while a batch runs stops it instead of hiding its progress.
    if (batchRun) {
      e.preventDefault();
      batchRun.cancelled = true;
    }
  });
}

// -- staying connected --------------------------------------------------------------------

// The page holds one request open for as long as it is there. The server stops a little while
// after the last page has gone, and when the server stops, the request ends and the page says
// so instead of failing on the next click.
async function stayConnected() {
  try {
    const res = await api('/api/alive', {raw: true});
    const reader = res.body.getReader();
    while (!(await reader.read()).done) { /* the server's keep-alive bytes */ }
  } catch { /* the server has gone */ }
  showStopped();
}

function showStopped() {
  for (const d of document.querySelectorAll('dialog[open]')) d.close();
  $('stopped-dialog').showModal();
}

function wireQuit() {
  // The stopped message stays: there is nothing left to go back to.
  $('stopped-dialog').addEventListener('cancel', (e) => e.preventDefault());
  $('quit-btn').addEventListener('click', () => {
    // When the server stops, the request that stayConnected holds ends and shows the message.
    api('/api/quit').catch(showStopped);
  });
}

// -- start --------------------------------------------------------------------------------

async function init() {
  wireQuit();
  stayConnected();
  try {
    state.opts = await api('/api/options');
  } catch (err) {
    toast(err.message);
    return;
  }
  const d = state.opts.defaults;
  state.s = {exposure: {...d.exposure, seed: state.opts.seed}, development: {...d.development},
             print: {...d.print}, preview: 1200};
  buildPanel();
  refreshPanel();
  buildMicroLayers();
  wireViewer();
  wireMicroscope();
  wireDialogs();
  for (const b of document.querySelectorAll('.tabs [data-tab]')) {
    b.addEventListener('click', () => showTab(b.dataset.tab));
  }
  const pick = () => $('open-input').click();
  $('open-btn').addEventListener('click', pick);
  $('empty-open').addEventListener('click', pick);
  $('open-input').addEventListener('change', (e) => {
    if (e.target.files[0]) openPhoto(e.target.files[0]);
    e.target.value = '';
  });
  await showTab('positive');
  scheduleCurves(0);
}

init();
