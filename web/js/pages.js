// Pages that need no account and no server storage: home, practice, challenge.
import { h, show, api, python, warmUp, sheet, codeBox, copyRow, pack, unpack, toast } from './core.js';
import { t, getLang, errorText } from './i18n.js';
import { runViva, newState, texts, reportView } from './viva.js';

export const app = { busy: false };
export const SAMPLE = {
  code: `def binary_search(arr, target):
    low = 0
    high = len(arr) - 1
    while low <= high:
        mid = (low + high) // 2
        if arr[mid] == target:
            return mid
        elif arr[mid] < target:
            low = mid + 1
        else:
            high = mid - 1
    return -1
`,
  calls: 'binary_search([1, 3, 5, 7, 9, 11], 7) == 3\nbinary_search([2, 4, 6, 8], 5) == -1',
};
export const loading = (text) => h('section', { class: 'band' }, h('p', { class: 'wrap loading', role: 'status' }, text));
const band = (cls, ...children) => h('section', { class: 'band ' + cls }, h('div', { class: 'wrap' }, children));

// ------------------------------------------------------------------- home
export function home(root) {
  const broken = SAMPLE.code.trimEnd().split('\n').map((row) => row.replace('low <= high', 'low < high'));
  const verdict = h('p', { class: 'verdict', 'aria-live': 'polite' }, 'Click the line you think we changed.');
  const code = sheet(broken, { label: 'A binary search with one changed line', onpick: (line, li) => {
    code.querySelectorAll('.wrong').forEach((n) => n.classList.remove('wrong'));
    if (line === 4) { li.classList.add('right'); show(verdict, 'Found it! It was low <= high. With one item left, this loop now never looks at it.'); }
    else { li.classList.add('wrong'); show(verdict, `Line ${line} is original. Follow a list with a single item and look again.`); }
  } });
  show(root,
    band('field', h('div', { class: 'hero' },
      h('div', { class: 'stack' },
        h('h1', {}, 'Your code works. Can you explain it?'),
        h('p', { class: 'lead muted' }, 'AI can write any lab program. TrueGrasp gives every student a five-minute viva on the exact code they submitted, and checks each answer by running that code.'),
        h('div', { class: 'row' }, h('a', { class: 'btn light', href: '#/practice' }, 'Try it on your code'), h('a', { class: 'btn ghost', href: '#/teach' }, 'I teach a lab'))),
      h('figure', {},
        h('figcaption', { style: 'font-weight:600;margin-bottom:14px' }, 'We broke one line. binary_search([4], 4) should return 0, but this returns -1.'),
        code, verdict))),
    band('', h('div', { class: 'stack-l' }, h('h2', {}, 'From submission to conversation'),
      h('div', { class: 'steps' },
        h('div', {}, h('b', {}, 'Submit'), 'The student locks their Python function. It runs against the tests inside their own browser.'),
        h('div', {}, h('b', {}, 'Answer'), 'About seven questions made from that code. Most have one exact answer, and the last is explained aloud, in English, Hindi or Telugu.'),
        h('div', {}, h('b', {}, 'Talk'), 'The teacher sees whose code works but is not understood yet, and what to ask them in person.')))),
    band('panel', h('div', { class: 'stack-l' }, h('h2', {}, 'Every answer is proven, not guessed by an AI'),
      h('div', { class: 'kinds' }, [
        ['Find the bug', 'We changed one line of your program. Which one?', 'We break the code, then run both versions to confirm that the result differs.'],
        ['Predict', 'What does this call return?', 'We run the call.'],
        ['Trace', 'What is low after line 9 runs for the second time?', 'We record every variable at every step.'],
        ['Change', 'If < became <=, what would come back?', 'We make the change and run it.'],
        ['Choose inputs', 'Write a call that makes line 11 run.', 'We run whatever you write. Any input that works is right.'],
        ['Explain', 'What goes wrong if line 7 is deleted, and why?', 'We delete it and run it. A person, helped by AI, judges the words.'],
      ].map(([name, q, how]) => [h('b', {}, name), h('p', {}, q), h('p', { class: 'muted' }, how)])))),
    band('', h('div', { class: 'work' },
      h('div', { class: 'stack' }, h('h2', {}, 'This is not an AI detector'), h('p', { class: 'lead' }, 'Detectors accuse honest students. We never ask who wrote the code. If you used AI and understand every line, you pass.')),
      h('div', { class: 'stack' }, h('h2', {}, 'Challenge a friend'), h('p', { class: 'lead' }, 'Finish a viva, send the link, and see if a friend can find the broken line faster. No account needed.'), h('a', { class: 'btn', href: '#/practice' }, 'Start a challenge')))));
}

// --------------------------------------------------------------- practice
const remember = (value) => localStorage.setItem('practice', JSON.stringify(value));
const recall = () => { try { return JSON.parse(localStorage.getItem('practice')) ?? SAMPLE; } catch { return SAMPLE; } };

export function practice(root) {
  warmUp();
  const saved = recall(), problem = h('div', { 'aria-live': 'polite' });
  const code = codeBox({ id: 'code', value: saved.code, oninput: () => remember({ code: code.value, calls: calls.value }) });
  const calls = h('textarea', { id: 'calls', class: 'mono', rows: 5, spellcheck: 'false', value: saved.calls, oninput: () => remember({ code: code.value, calls: calls.value }) });
  const fail = (e) => show(problem, h('p', { class: 'note bad' }, errorText(e)));
  const attempt = (work) => async () => { show(problem, h('p', { class: 'loading' }, t('loading'))); try { await work(); show(problem); } catch (e) { fail(e); } };
  const guess = attempt(async () => { calls.value = await python('infer_checks', { source: code.value }); remember({ code: code.value, calls: calls.value }); });
  const begin = attempt(async () => {
    if (!calls.value.trim()) calls.value = await python('infer_checks', { source: code.value });
    remember({ code: code.value, calls: calls.value });
    await play(root, { source: code.value, checks: calls.value });
  });
  show(root, h('section', { class: 'band' }, h('div', { class: 'wrap stack' },
    h('h2', {}, t('p_title')), h('p', { class: 'lead muted' }, t('p_lead')),
    h('div', { class: 'work' },
      h('div', {}, h('label', { for: 'code' }, h('span', {}, t('p_code'))), code),
      h('div', { class: 'stack' },
        h('div', {}, h('label', { for: 'calls' }, h('span', {}, t('p_calls'))), calls),
        h('div', { class: 'row' }, h('button', { class: 'btn quiet', onclick: guess }, t('p_guess')),
          h('button', { class: 'btn quiet', onclick: () => { code.value = SAMPLE.code; calls.value = SAMPLE.calls; remember(SAMPLE); } }, t('p_sample'))),
        h('button', { class: 'btn', onclick: begin }, t('p_start')), problem)))));
}

async function explainer(source, checks, seed) {
  const facts = await python('facts', { source, checks, seed });
  return async (text, turns) => {
    if (!navigator.onLine) return { review: null, more: false };
    try {
      return await api('POST', '/practice/explain', { source, facts, text, lang: getLang(), earlier: turns.map((x) => ({ text: x.text, follow_up: x.review.follow_up })) });
    } catch { return { review: null, more: false }; }
  };
}

async function play(root, { source, checks }) {
  const seed = crypto.getRandomValues(new Uint32Array(2)).join('');
  show(root, loading(t('building')));
  let questions;
  try { questions = await python('start', { source, checks, seed }); } catch (e) { practice(root); throw Object.assign(e, { shown: toast(errorText(e)) }); }
  const state = newState();
  app.busy = true;
  await runViva(root, questions, { state, onExplain: await explainer(source, checks, seed) });
  app.busy = false;
  show(root, loading(t('marking')));
  const report = await python('report', { source, checks, seed, answers: texts(state.answers) });
  const rounds = duel(questions), mine = tally(report, rounds, state);
  const share = h('div', { class: 'note stack' });
  show(share, h('div', { class: 'row spread' }, h('h3', {}, t('c_done', mine)), h('button', { class: 'btn', onclick: () => {
    const who = h('input', { id: 'who', maxlength: 40, value: localStorage.getItem('name') ?? '' });
    const out = h('div');
    const make = async () => {
      localStorage.setItem('name', who.value.trim());
      const link = `${location.origin}/#/c/${await pack({ s: source, c: checks, k: seed, n: who.value.trim(), r: mine.right, x: mine.seconds })}`;
      show(out, copyRow('link', t('c_ready'), link));
      if (navigator.share && matchMedia('(pointer: coarse)').matches) navigator.share({ title: 'TrueGrasp', text: t('c_beat', mine), url: link }).catch(() => {});
    };
    show(share, h('label', { for: 'who' }, h('span', {}, t('c_who')), who), h('button', { class: 'btn', onclick: make }, t('c_make')), out);
    who.focus();
  } }, t('c_make'))));
  show(root, h('section', { class: 'band' }, h('div', { class: 'wrap stack-l' },
    reportView(report, { turns: state.turns, practice: true }), share,
    h('div', { class: 'row' }, h('button', { class: 'btn', onclick: () => play(root, { source, checks }) }, t('p_again')), h('button', { class: 'btn quiet', onclick: () => practice(root) }, t('p_edit'))))));
  scrollTo(0, 0);
}

// -------------------------------------------------------------- challenge
// Both players get the same three questions, because they come from the same seed.
const duel = (questions) => ['debug', 'predict', 'modify'].map((kind) => questions.find((q) => q.kind === kind)).filter(Boolean);
function tally(report, rounds, state) {
  const ids = new Set(rounds.map((q) => q.id));
  return {
    right: report.items.filter((i) => ids.has(i.id) && i.correct).length, total: rounds.length,
    seconds: rounds.reduce((sum, q) => sum + (state.answers[q.id]?.seconds ?? 0), 0),
  };
}

export async function challenge(root, packed) {
  warmUp();
  let data;
  try { data = await unpack(packed); } catch (e) { return show(root, h('section', { class: 'band' }, h('p', { class: 'wrap note bad' }, errorText(e)))); }
  const name = String(data.n || t('c_someone')).slice(0, 40), theirs = { right: Number(data.r) || 0, seconds: Number(data.x) || 0 };
  const problem = h('div', { 'aria-live': 'polite' });
  const begin = async () => {
    show(problem, h('p', { class: 'loading' }, t('loading')));
    try {
      const input = { source: data.s, checks: data.c, seed: data.k };
      const rounds = duel(await python('start', input)), state = newState();
      app.busy = true;
      await runViva(root, rounds, { state });
      app.busy = false;
      show(root, loading(t('marking')));
      const report = await python('report', { ...input, answers: texts(state.answers) });
      const mine = tally(report, rounds, state), ids = new Set(rounds.map((q) => q.id));
      report.items = report.items.filter((i) => ids.has(i.id));
      report.right = mine.right; report.total = mine.total; report.score = Math.round(100 * mine.right / mine.total);
      report.skills = Object.fromEntries(report.items.map((i) => [i.skill, { right: +i.correct, total: 1 }]));
      const lead = mine.right - theirs.right || theirs.seconds - mine.seconds;
      show(root, h('section', { class: 'band field' }, h('div', { class: 'wrap stack' },
        h('h1', {}, t(lead > 0 ? 'c_win' : lead < 0 ? 'c_lose' : 'c_tie', { name })),
        h('p', { class: 'lead' }, t('c_done', mine)), h('p', { class: 'muted' }, `${name}: ` + t('c_done', { ...theirs, total: mine.total })),
        h('a', { class: 'btn light', href: '#/practice' }, t('c_back')))),
        h('section', { class: 'band' }, h('div', { class: 'wrap' }, reportView(report, { practice: true }))));
      scrollTo(0, 0);
    } catch (e) { app.busy = false; show(problem, h('p', { class: 'note bad' }, errorText(e))); if (!problem.isConnected) toast(errorText(e)); }
  };
  show(root, h('section', { class: 'band field' }, h('div', { class: 'wrap stack', style: 'min-height:56vh;display:grid;align-content:center;justify-items:start' },
    h('h1', {}, t('c_title', { name })), h('p', { class: 'lead' }, t('c_lead')),
    h('p', { class: 'lead muted' }, t('c_beat', { ...theirs, total: 3 })),
    h('button', { class: 'btn light', onclick: begin }, t('c_go')), problem)));
}
