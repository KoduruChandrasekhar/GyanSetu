import { t, getLang, setLang } from './i18n.js';
import { app, home, practice, challenge } from './pages.js';
import { teach, student, results } from './school.js';

const main = document.getElementById('app'), picker = document.getElementById('lang');

function route() {
  const [, name, ...rest] = location.hash.split('/');
  // Each visit gets its own container, so a viva left halfway can never draw over a new page.
  const root = document.createElement('div');
  main.replaceChildren(root);
  app.busy = false;
  scrollTo(0, 0);
  ({
    practice: () => practice(root),
    c: () => challenge(root, rest.join('/')),
    teach: () => teach(root),
    a: () => student(root, rest[0] ?? ''),
    t: () => results(root, rest[0] ?? '', rest[1] ?? '', rest[2]),
  }[name] ?? (() => home(root)))();
}
const label = () => document.querySelectorAll('[data-t]').forEach((n) => { n.textContent = t(n.dataset.t); });

setLang(getLang());
picker.value = getLang();
label();
// During a viva the new language applies from the next question, so no answer is lost.
picker.addEventListener('change', () => { setLang(picker.value); label(); if (!app.busy) route(); });
addEventListener('hashchange', route);
route();

const network = () => document.body.classList.toggle('offline', !navigator.onLine);
addEventListener('online', network);
addEventListener('offline', network);
network();
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch((e) => console.warn('Offline mode is not available', e));
