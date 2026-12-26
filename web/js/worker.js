// Runs Python (Pyodide) away from the page. Student code only ever executes in here.
const CDN = 'https://cdn.jsdelivr.net/pyodide/v314.0.8/full/';

const ready = (async () => {
  const { loadPyodide } = await import(CDN + 'pyodide.mjs');
  const [py, engine] = await Promise.all([
    loadPyodide({ indexURL: CDN, env: { PYTHONHASHSEED: '0', HOME: '/home/pyodide' } }),
    fetch('/engine.py').then((r) => { if (!r.ok) throw new Error('engine'); return r.text(); }),
  ]);
  py.FS.writeFile('/home/pyodide/pakka_engine.py', engine);
  py.runPython('import sys; sys.path.insert(0, "/home/pyodide"); import pakka_engine');
  const call = py.globals.get('pakka_engine').call;
  // The engine already refuses unsafe imports. This is the second lock: once Python is
  // loaded, nothing in this worker can reach the network or stored data any more.
  for (const name of ['fetch', 'XMLHttpRequest', 'WebSocket', 'WebTransport', 'EventSource', 'indexedDB', 'caches', 'BroadcastChannel', 'Worker']) {
    Object.defineProperty(self, name, { value: undefined, configurable: false, writable: false });
  }
  return call;
})();

ready.then(() => postMessage({ ready: true }), (e) => postMessage({ failed: String(e) }));

onmessage = async ({ data: { id, name, payload } }) => {
  try {
    postMessage({ id, result: (await ready)(name, JSON.stringify(payload)) });
  } catch (e) {
    postMessage({ id, crash: String(e) });
  }
};
