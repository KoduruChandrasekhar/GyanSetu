// Small shared pieces: DOM builder, server calls, Python runner, code sheet.

const clean = (children) => children.flat(9).filter((c) => c != null && c !== false);
export function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props ?? {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) node.addEventListener(k.slice(2), v);
    else if (k === 'class') node.className = v;
    else if (k !== 'value') node.setAttribute(k, v === true ? '' : v);
  }
  node.append(...clean(children));
  if (props?.value != null) node.value = props.value;
  return node;
}
export const show = (node, ...children) => node.replaceChildren(...clean(children));

function svg(path, cls) {
  const make = (name) => document.createElementNS('http://www.w3.org/2000/svg', name);
  const s = make('svg'), p = make('path');
  s.setAttribute('viewBox', '0 0 32 32'); s.setAttribute('class', cls); s.setAttribute('aria-hidden', 'true');
  p.setAttribute('d', path); s.append(p);
  return s;
}
export const tick = (state) => svg({ yes: 'M4 17l8 9L29 5', no: 'M7 7l18 18M25 7L7 25', wait: 'M16 6v13M16 26v.5' }[state], 'tick ' + state);

export function toast(message) {
  document.querySelector('.toast')?.remove();
  const node = h('div', { class: 'toast', role: 'status' }, message);
  document.body.append(node);
  setTimeout(() => node.remove(), 2600);
}
export async function copy(text) {
  try { await navigator.clipboard.writeText(text); toast('Copied'); } catch { toast('Select the text and copy it'); }
}
export const copyRow = (id, label, value) => h('div', {}, h('label', { for: id }, h('span', {}, label)),
  h('div', { class: 'copy' }, h('input', { id, readonly: true, value, onfocus: (e) => e.target.select() }), h('button', { class: 'btn', type: 'button', onclick: () => copy(value) }, 'Copy')));

export class AppError extends Error {
  constructor(code, params = {}) { super(code); this.code = code; this.params = params; }
}

export async function api(method, path, body, headers = {}) {
  let response;
  try {
    response = await fetch('/api' + path, {
      method, headers: { ...(body ? { 'Content-Type': 'application/json' } : {}), ...headers },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch { throw new AppError('network'); }
  if (response.status === 204) return null;
  const data = await response.json().catch(() => ({}));
  if (response.ok) return data;
  if (response.status >= 502) throw new AppError('network');
  const d = data.detail;
  throw d?.error ? new AppError(d.error, d.params) : new AppError(typeof d === 'string' ? d : 'other');
}

// ---- Python runner. Lane 0 serves the page; a teacher marking a class uses more lanes.
class Runner {
  waiting = new Map(); next = 1; worker = null;
  stop(code) {
    this.worker?.terminate(); this.worker = null;
    for (const job of this.waiting.values()) { clearTimeout(job.timer); job.reject(new AppError(code)); }
    this.waiting.clear();
  }
  start() {
    if (this.worker) return this.ready;
    const mine = this.worker = new Worker('/js/worker.js', { type: 'module' });
    this.ready = new Promise((resolve, reject) => {
      const fail = (why) => { console.error(why); if (this.worker === mine) this.stop('load'); reject(new AppError('load')); };
      mine.onerror = (e) => fail(e.message);
      mine.onmessage = ({ data }) => {
        if (data.ready) return resolve();
        if (data.failed) return fail(data.failed);
        const job = this.waiting.get(data.id);
        if (!job) return;
        this.waiting.delete(data.id); clearTimeout(job.timer);
        if (data.crash) { console.error(data.crash); return job.reject(new AppError('too_complex')); }
        const out = JSON.parse(data.result);
        out.ok ? job.resolve(out.data) : job.reject(new AppError(out.error, out.params));
      };
    });
    this.ready.catch(() => {});
    return this.ready;
  }
  async call(name, payload, limit = 20000) {      // a program that hangs costs one restart, not the page
    await this.start();
    return new Promise((resolve, reject) => {
      const id = this.next++;
      this.waiting.set(id, { resolve, reject, timer: setTimeout(() => this.stop('timeout'), limit) });
      this.worker.postMessage({ id, name, payload });
    });
  }
}
const first = new Runner();
export const warmUp = () => first.start();
export const python = (name, payload) => first.call(name, payload);
export async function eachInParallel(items, work) {
  const lanes = Math.max(1, Math.min(4, items.length, Math.floor((navigator.hardwareConcurrency || 2) / 2)));
  const queue = [...items.entries()], out = [];
  await Promise.all(Array.from({ length: lanes }, async (_, lane) => {
    const runner = lane ? new Runner() : first;
    for (let job; (job = queue.shift());) out[job[0]] = await work(job[1], (name, payload) => runner.call(name, payload));
    if (lane) runner.stop('timeout');
  }));
  return out;
}

// ---- code sheet
const TOKENS = /(#.*$)|("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')|\b(def|return|if|elif|else|for|while|in|not|and|or|class|import|from|break|continue|pass|None|True|False|is|lambda|try|except|raise|with|as|yield)\b|\b(\d+(?:\.\d+)?)\b/g;
function paint(row) {
  const out = []; let last = 0;
  for (const m of row.matchAll(TOKENS)) {
    out.push(row.slice(last, m.index), h('span', { class: m[1] ? 'c' : m[2] ? 's' : m[3] ? 'k' : 'n' }, m[0]));
    last = m.index + m[0].length;
  }
  return [...out, row.slice(last) || (last ? '' : ' ')];
}
export function sheet(rows, { focus, onpick, label = 'Code' } = {}) {
  const list = h('ol', {}, rows.map((row, i) => {
    const parts = [h('i', { 'aria-hidden': 'true' }, String(i + 1)), h('span', { class: 't' }, paint(row))];
    const li = h('li', { class: focus === i + 1 ? 'focus' : null });
    if (onpick && row.trim()) {
      li.append(h('button', { type: 'button', 'aria-label': `${i + 1}: ${row.trim()}`, onclick: () => {
        list.querySelector('.chosen')?.classList.remove('chosen');
        li.classList.add('chosen');
        onpick(i + 1, li);
      } }, parts));
    } else li.append(...parts);
    return li;
  }));
  return h('div', { class: 'sheet', role: 'group', 'aria-label': label, tabindex: onpick ? null : '0' }, list);
}

// Tab inserts four spaces in code boxes; Escape then Tab leaves the box.
export function codeBox(props) {
  let leave = false;
  return h('textarea', { class: 'mono', spellcheck: 'false', autocapitalize: 'off', autocomplete: 'off', wrap: 'off', rows: 15, ...props, onkeydown: (e) => {
    if (e.key === 'Escape') { leave = true; return; }
    if (e.key === 'Tab' && !e.shiftKey && !leave) { e.preventDefault(); e.target.setRangeText('    ', e.target.selectionStart, e.target.selectionEnd, 'end'); }
    leave = false;
  } });
}

// ---- challenge links: code is compressed into the part after #, which browsers never send to a server
const squeeze = async (stream, bytes) => new Uint8Array(await new Response(new Blob([bytes]).stream().pipeThrough(stream)).arrayBuffer());
export async function pack(data) {
  const bytes = await squeeze(new CompressionStream('deflate-raw'), new TextEncoder().encode(JSON.stringify(data)));
  return btoa(String.fromCharCode(...bytes)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}
export async function unpack(text) {
  try {
    const bytes = Uint8Array.from(atob(text.replace(/-/g, '+').replace(/_/g, '/')), (c) => c.charCodeAt(0));
    const data = JSON.parse(new TextDecoder().decode(await squeeze(new DecompressionStream('deflate-raw'), bytes)));
    if (![data.s, data.c, data.k].every((v) => typeof v === 'string' && v)) throw 0;
    return data;
  } catch { throw new AppError('bad_link'); }
}
