// Pages for a class: create an assignment, take it, and review the results.
import { h, show, api, python, warmUp, eachInParallel, sheet, codeBox, copyRow, toast, AppError } from './core.js';
import { t, getLang, errorText } from './i18n.js';
import { runViva, newState, texts, reportView, band } from './viva.js';
import { app, loading, SAMPLE } from './pages.js';

const read = (key, fallback) => { try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; } };
const write = (key, value) => localStorage.setItem(key, JSON.stringify(value));
const page = (...children) => h('section', { class: 'band' }, h('div', { class: 'wrap stack-l' }, children));
const errorPage = (e) => page(h('p', { class: 'note bad' }, errorText(e)));
const studentLink = (code) => `${location.origin}/#/a/${code}`;
const teacherLink = (code, key) => `${location.origin}/#/t/${code}/${key}`;
const saveClass = (entry) => write('classes', [entry, ...read('classes', []).filter((c) => c.code !== entry.code)].slice(0, 30));

// ------------------------------------------------------------ teacher: create
export function teach(root) {
  const problem = h('div', { 'aria-live': 'polite' });
  const field = (id, label, control) => h('div', {}, h('label', { for: id }, h('span', {}, label)), control);
  const title = h('input', { id: 'title', maxlength: 120, required: true, placeholder: 'Lab 4: Binary search' });
  const about = h('textarea', { id: 'about', rows: 3, maxlength: 2000, placeholder: 'What the function should do' });
  const checks = h('textarea', { id: 'checks', class: 'mono', rows: 6, required: true, spellcheck: 'false', value: SAMPLE.calls });
  const seconds = h('select', { id: 'seconds' }, [[60, '60 seconds'], [90, '90 seconds'], [120, '2 minutes'], [0, 'No limit']].map(([v, text]) => h('option', { value: v, selected: v === 90 }, text)));
  const tries = h('select', { id: 'tries' }, [[1, 'One'], [2, 'Two'], [3, 'Three'], [0, 'Unlimited']].map(([v, text]) => h('option', { value: v, selected: v === 2 }, text)));
  const create = async (e) => {
    e.preventDefault();
    try {
      const made = await api('POST', '/assignments', { title: title.value, description: about.value, checks: checks.value, seconds: +seconds.value, max_attempts: +tries.value });
      saveClass({ ...made, title: title.value });
      show(root, page(h('div', { class: 'stack' }, h('h2', {}, `${title.value} is ready`), h('p', { class: 'lead' }, 'Students can open the link, or enter the code ', h('b', {}, made.code), ' on the teacher page.')),
        h('div', { class: 'stack narrow', style: 'margin-inline:0' }, copyRow('student-link', 'Send this to students', studentLink(made.code)),
          copyRow('teacher-link', 'Your private results link. Save it, because it is the only way back in from another device.', teacherLink(made.code, made.key))),
        h('a', { class: 'btn', style: 'width:max-content', href: `#/t/${made.code}/${made.key}` }, 'Open results')));
      scrollTo(0, 0);
    } catch (err) { show(problem, h('p', { class: 'note bad' }, errorText(err))); }
  };
  const sample = async (e) => {
    e.target.disabled = true;
    try { const made = await api('POST', '/sample-class'); saveClass({ ...made, title: 'Sample class' }); location.hash = `#/t/${made.code}/${made.key}`; }
    catch (err) { e.target.disabled = false; toast(errorText(err)); }
  };
  const mine = read('classes', []), code = h('input', { id: 'join', class: 'mono', maxlength: 6, autocomplete: 'off', placeholder: 'ABC234' });
  show(root, h('section', { class: 'band field' }, h('div', { class: 'wrap work' },
    h('div', { class: 'stack' }, h('h1', {}, 'A viva for all sixty students'), h('p', { class: 'lead muted' }, 'You set the problem once. Each student is questioned on their own program, and you spend your lab hour on the ones who need you.')),
    h('div', { class: 'stack', style: 'align-self:end' }, h('p', { class: 'lead' }, 'See a finished class first. It has 12 fictional students and is yours to click through.'), h('button', { class: 'btn light', onclick: sample }, 'Open a sample class')))),
  page(h('div', { class: 'work' },
    h('form', { class: 'stack', onsubmit: create }, h('h2', {}, 'New assignment'), field('title', 'Title', title), field('about', 'Instructions', about),
      field('checks', 'Tests, one per line', checks), h('p', { class: 'muted small' }, 'Write them as function(inputs) == result. Every student uses this function name, and the tests also teach us what sensible inputs look like.'),
      h('div', { class: 'grid2' }, field('seconds', 'Time for each question', seconds), field('tries', 'Attempts for each roll number', tries)), problem, h('button', { class: 'btn', style: 'justify-self:start' }, 'Create assignment')),
    h('div', { class: 'stack-l' },
      h('form', { class: 'stack', onsubmit: (e) => { e.preventDefault(); if (code.value.trim()) location.hash = '#/a/' + code.value.trim().toUpperCase(); } }, h('h2', {}, 'Have a class code?'),
        h('div', { class: 'copy' }, h('label', { for: 'join' }, h('span', { class: 'sr' }, 'Class code'), code), h('button', { class: 'btn' }, 'Open'))),
      mine.length > 0 && h('div', { class: 'stack' }, h('h2', {}, 'Your classes'), h('ul', { class: 'stack-s' }, mine.map((c) => h('li', {}, h('a', { href: `#/t/${c.code}/${c.key}` }, c.title), h('span', { class: 'muted' }, ' ' + c.code)))), h('p', { class: 'muted small' }, 'Remembered on this device only.'))))));
}

// ------------------------------------------------------------ student: take
const testTable = (rows) => h('div', { class: 'scroll' }, h('table', { class: 'class' }, h('thead', {}, h('tr', {}, h('th', {}, ''), h('th', {}, t('called')), h('th', {}, t('expected')), h('th', {}, t('got')))),
  h('tbody', {}, rows.map((r) => h('tr', {}, h('td', { class: 'cell ' + (r.pass === false ? 'low' : 'high') }, r.pass == null ? '' : r.pass ? '✓' : '✗'), h('td', {}, h('code', {}, r.call)), h('td', {}, h('code', {}, r.expected ?? '')), h('td', {}, h('code', {}, r.got)))))));
const passed = (rows) => { const scored = rows.filter((r) => r.pass != null); return { a: scored.filter((r) => r.pass).length, b: scored.length }; };

export async function student(root, code) {
  show(root, loading(t('loading')));
  warmUp();
  let task;
  try { task = await api('GET', '/assignments/' + encodeURIComponent(code)); } catch (e) { return show(root, errorPage(e)); }
  const slot = 'viva:' + task.code, session = read(slot, null);
  if (session) {
    try { toast(t('s_resumed')); return await sit(root, task, session, slot); }
    catch (e) { app.busy = false; if (e.code !== 'no_attempt') return show(root, errorPage(e)); localStorage.removeItem(slot); }
  }

  const entry = /[A-Za-z_]\w*/.exec(task.checks)?.[0] ?? 'solve', problem = h('div', { class: 'stack', 'aria-live': 'polite' });
  const name = h('input', { id: 'name', maxlength: 80, required: true, autocomplete: 'name' }), roll = h('input', { id: 'roll', maxlength: 40, required: true, autocomplete: 'off' });
  const source = codeBox({ id: 'code', required: true, value: `def ${entry}():\n    ` });
  const test = async () => {
    show(problem, h('p', { class: 'loading' }, t('loading')));
    const rows = await python('run_checks', { source: source.value, checks: task.checks }), p = passed(rows);
    show(problem, p.b > 0 && h('p', { class: 'label' }, t('passed', p)), testTable(rows));
  };
  const guard = (work) => async (e) => { e?.preventDefault(); try { await work(); } catch (err) { app.busy = false; show(problem, h('p', { class: 'note bad' }, errorText(err))); } };
  const begin = guard(async () => {
    show(problem, h('p', { class: 'loading' }, t('building')));
    // A dry run with a throwaway seed, so code we cannot ask about never uses up an attempt.
    await python('start', { source: source.value, checks: task.checks, seed: 'dry-run' });
    const made = await api('POST', '/attempts', { code: task.code, name: name.value, roll: roll.value, source: source.value });
    const fresh = { ...made, source: source.value, state: newState(), sent: [] };
    write(slot, fresh);
    await sit(root, task, fresh, slot);
  });
  show(root, h('section', { class: 'band' }, h('form', { class: 'wrap stack', onsubmit: begin },
    h('h2', {}, task.title), task.description && h('p', { class: 'lead' }, task.description),
    h('div', { class: 'work' },
      h('div', { class: 'stack' }, h('div', {}, h('label', { for: 'code' }, h('span', {}, t('p_code'))), source), h('pre', { class: 'muted' }, task.checks)),
      h('div', { class: 'stack' }, h('div', { class: 'grid2' }, h('label', { for: 'name' }, h('span', {}, t('s_name')), name), h('label', { for: 'roll' }, h('span', {}, t('s_roll')), roll)),
        h('p', { class: 'note' }, t('s_rules', { n: 7 }), ' ', h('b', {}, task.seconds ? t('s_time', { n: task.seconds }) : t('s_free'))),
        h('div', { class: 'row' }, h('button', { class: 'btn quiet', type: 'button', onclick: guard(test) }, t('s_check')), h('button', { class: 'btn' }, t('s_submit'))), problem)))));
}

async function sit(root, task, session, slot) {
  const input = { source: session.source, checks: task.checks, seed: session.seed }, { state } = session;
  const base = '/attempts/' + session.id, auth = { 'X-Attempt-Token': session.token };
  show(root, loading(t('building')));
  const questions = await python('start', input), facts = await python('facts', input);

  // Answers are kept on the device first and sent when possible, so a weak connection never blocks the viva.
  let sending = Promise.resolve();
  const flush = () => (sending = sending.catch(() => {}).then(async () => {
    for (const [id, a] of Object.entries(state.answers)) {
      if (session.sent.includes(id)) continue;
      try { await api('POST', base + '/answers', { question: id, ...a }, auth); } catch (e) { if (e.code !== 'already_answered') throw e; }
      session.sent.push(id); write(slot, session);
    }
  }));
  app.busy = true;
  await runViva(root, questions, {
    seconds: task.seconds, state,
    onChange: () => { write(slot, session); flush().catch(() => {}); },
    onExplain: (text) => api('POST', base + '/explain', { text, lang: getLang(), facts }, auth),
  });
  show(root, loading(t('marking')));
  const report = await python('report', { ...input, answers: texts(state.answers) });
  for (;;) {
    try { await flush(); await api('POST', base + '/finish', { claimed: report.score }, auth); break; } catch (e) {
      if (e.code === 'already_finished') break;
      if (e.code !== 'network') throw e;
      await new Promise((again) => show(root, page(h('p', { class: 'note bad' }, errorText(e)), h('button', { class: 'btn', style: 'width:max-content', onclick: again }, t('retry')))));
      show(root, loading(t('marking')));
    }
  }
  app.busy = false;
  localStorage.removeItem(slot);
  show(root, page(h('p', { class: 'note' }, t('s_sent')), reportView(report, { turns: state.turns })));
  scrollTo(0, 0);
}

// ------------------------------------------------------------ teacher: results
const cache = new Map();         // attempt id -> what this browser computed for it
async function remark(task, attempt, run = python) {
  const known = cache.get(attempt.id);
  if (known) return known;
  const base = { source: attempt.source, checks: task.checks };
  let result;
  try {
    // An app update can change the questions, so an old attempt must not be marked with new ones.
    if (attempt.engine !== task.engine) throw new AppError('old_engine');
    const tests = await run('run_checks', base);
    result = { tests, report: await run('report', { ...base, seed: attempt.seed, answers: texts(attempt.answers) }) };
  } catch (e) { result = { error: e }; }
  cache.set(attempt.id, result);
  return result;
}
const reason = (attempt, e) => (e.code === 'old_engine' ? `taken before TrueGrasp was updated, so it cannot be marked again. The student's browser reported ${attempt.claimed}%` : errorText(e));
const RETEACH = {
  predict: 'Run small examples by hand on the board before anyone types code.',
  trace: 'Draw a table with one row for each pass of the loop and one column for each variable.',
  modify: 'Change one symbol in a working program and let the class guess the result before running it.',
  debug: 'Hand out a program with one wrong line and let pairs find it.',
  design: 'Ask for the smallest input that reaches each branch.',
};

export async function results(root, code, key, attemptId) {
  show(root, loading('Opening your class…'));
  const auth = { 'X-Teacher-Key': key }, url = '/assignments/' + encodeURIComponent(code);
  let task, attempts;
  try { [task, attempts] = await Promise.all([api('GET', url), api('GET', url + '/attempts', null, auth)]); } catch (e) { return show(root, errorPage(e)); }
  saveClass({ code: task.code, key, title: task.sample ? 'Sample class' : task.title });

  const latest = new Map();        // one row per roll number: the most recent finished attempt
  for (const a of attempts) if (a.finished) latest.set(a.roll, a);
  const rows = [...latest.values()], open = attempts.filter((a) => !a.finished && !latest.has(a.roll));
  if (attemptId) return detail(root, task, attempts.find((a) => a.id === attemptId), { auth, url, key });

  const share = copyRow('student-link', 'Student link', studentLink(task.code));
  if (!rows.length) return show(root, page(h('h2', {}, task.title), h('p', { class: 'lead' }, open.length ? `${open.length} started, none finished yet.` : 'Nobody has finished yet. Send this link to your students.'), share, h('button', { class: 'btn', style: 'width:max-content', onclick: () => results(root, code, key) }, 'Refresh')));

  const progress = h('p', { class: 'loading wrap' }, '');
  show(root, h('section', { class: 'band' }, progress));
  let done = 0;
  const count = () => show(progress, `Running each program again on your computer: ${done} of ${rows.length} done`);
  count();
  const marked = await eachInParallel(rows, async (a, run) => { const m = await remark(task, a, run); done++; count(); return { a, ...m }; });
  const broken = marked.find((m) => m.error?.code === 'load');
  if (broken) { cache.clear(); return show(root, errorPage(broken.error)); }
  const good = marked.filter((m) => !m.error);
  for (const m of good) { const p = passed(m.tests); m.works = p.a === p.b; m.level = band(m.report.score); m.p = p; }
  good.sort((x, y) => (y.works - x.works) || (x.report.score - y.report.score) || x.a.roll.localeCompare(y.a.roll));
  const working = good.filter((m) => m.works), gap = working.filter((m) => m.level === 'low');

  const skills = {};
  for (const m of good) for (const [k, s] of Object.entries(m.report.skills)) { const all = (skills[k] ??= { right: 0, total: 0 }); all.right += s.right; all.total += s.total; }
  const order = ['debug', 'predict', 'trace', 'modify', 'design'].filter((k) => skills[k]);
  const weakest = order.reduce((w, k) => (skills[k].right / skills[k].total < skills[w].right / skills[w].total ? k : w), order[0]);
  const names = { high: 'Solid grasp', mid: 'Partial grasp', low: 'Not there yet' };
  const longest = Math.max(working.length, good.length - working.length);      // same scale for both bars
  const strip = (label, group) => [h('b', {}, label), group.length ? h('div', { class: 'bar', style: `width:${100 * group.length / longest}%` }, ['high', 'mid', 'low'].map((l) => { const n = group.filter((m) => m.level === l).length; return n > 0 && h('i', { class: 'i-' + l, style: `flex:${n}`, title: `${names[l]}: ${n}` }, String(n)); })) : h('span', { class: 'muted' }, 'None')];

  show(root, page(
    h('div', { class: 'stack' }, h('p', { class: 'muted' }, task.title + (task.sample ? ' (sample data, fictional students)' : '')),
      h('h1', { style: 'max-width:20ch' }, gap.length ? `${gap.length} of ${working.length} working programs ${gap.length === 1 ? 'is' : 'are'} not understood yet` : working.length ? 'Every working program is at least partly understood' : 'No program passes every test yet')),
    h('div', { class: 'stack' }, h('div', { class: 'split', role: 'group', 'aria-label': 'Understanding, split by whether the program passes its tests' }, strip('Passes every test', working), strip('Fails a test', good.filter((m) => !m.works))),
      h('p', { class: 'legend' }, ['high', 'mid', 'low'].map((l) => h('span', {}, h('i', { class: 'i-' + l }), names[l])))),
    h('div', { class: 'work' }, h('div', { class: 'stack' }, h('h2', {}, `Teach again first: ${t(weakest).toLowerCase()}`), h('p', { class: 'lead' }, RETEACH[weakest])),
      h('div', { class: 'bars' }, order.map((k) => { const pc = Math.round(100 * skills[k].right / skills[k].total); return [h('span', {}, t(k)), h('span', { class: 'track' }, h('i', { style: `width:${pc}%` })), h('span', { class: 'cell' }, pc + '%')]; }))),
    h('div', { class: 'stack' }, h('h2', {}, 'Who to talk to'),
      h('div', { class: 'scroll' }, h('table', { class: 'class click' },
        h('thead', {}, h('tr', {}, ['Student', 'Roll', 'Tests', 'Understanding', ...order.map((k) => t(k)), ''].map((x) => h('th', {}, x)))),
        h('tbody', {}, good.map((m) => h('tr', {},
          h('td', {}, h('a', { href: `#/t/${task.code}/${key}/${m.a.id}` }, m.a.name)), h('td', {}, m.a.roll), h('td', { class: 'cell ' + (m.works ? 'high' : 'low') }, `${m.p.a}/${m.p.b}`),
          h('td', { class: 'cell ' + m.level }, `${m.report.right}/${m.report.total} ${names[m.level]}`),
          order.map((k) => { const s = m.report.skills[k]; return h('td', { class: 'cell ' + (!s ? '' : s.right === s.total ? 'high' : s.right ? 'mid' : 'low') }, s ? `${s.right}/${s.total}` : ''); }),
          h('td', { class: 'muted' }, m.a.claimed !== m.report.score ? 'Score differs' : m.a.reviewed ? 'Reviewed' : '')))))),
      marked.length > good.length && h('p', { class: 'note bad' }, `Could not mark: ${marked.filter((m) => m.error).map((m) => `${m.a.name} (${reason(m.a, m.error)})`).join(', ')}`),
      open.length > 0 && h('p', { class: 'muted' }, `Started but not finished: ${open.map((a) => a.name).join(', ')}`),
      h('p', { class: 'muted small' }, 'Marked on this computer by running each program again. Scores sent by students are only compared, never trusted. Latest finished attempt shown.')),
    h('div', { class: 'stack noprint' }, share, h('div', { class: 'row' },
      h('button', { class: 'btn quiet', onclick: () => results(root, code, key) }, 'Refresh'),
      h('button', { class: 'btn quiet', onclick: () => csv(task, good, order) }, 'Download CSV'),
      h('button', { class: 'btn danger', onclick: async () => {
        if (!confirm(`Delete "${task.title}" and all ${attempts.length} attempts? This cannot be undone.`)) return;
        try { await api('DELETE', url, null, auth); write('classes', read('classes', []).filter((c) => c.code !== task.code)); location.hash = '#/teach'; } catch (e) { toast(errorText(e)); }
      } }, 'Delete class')))));
}

function csv(task, rows, order) {
  // A leading = + - @ would run as a formula in a spreadsheet, so quote it.
  const cell = (v) => { const s = String(v ?? ''); return '"' + (/^[=+\-@\t\r]/.test(s) ? "'" + s : s).replace(/"/g, '""') + '"'; };
  const lines = [['Name', 'Roll', 'Tests passed', 'Tests', 'Understanding %', ...order.map((k) => t(k)), 'Left the page', 'Reviewed', 'Note'],
    ...rows.map((m) => [m.a.name, m.a.roll, m.p.a, m.p.b, m.report.score, ...order.map((k) => (m.report.skills[k] ? `${m.report.skills[k].right} of ${m.report.skills[k].total}` : '')), Object.values(m.a.answers).reduce((n, x) => n + x.away, 0), m.a.reviewed ? 'yes' : 'no', m.a.note])];
  const link = h('a', { download: `${task.code}.csv`, href: URL.createObjectURL(new Blob(['\ufeff' + lines.map((l) => l.map(cell).join(',')).join('\r\n')], { type: 'text/csv' })) });
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 5000);
}

async function detail(root, task, attempt, { auth, url, key }) {
  if (!attempt) return show(root, errorPage(new AppError('other')));
  show(root, loading('Running this program again…'));
  const { tests, report, error } = await remark(task, attempt);
  if (error) return show(root, page(h('h1', {}, attempt.name), h('p', { class: 'note bad' }, reason(attempt, error)), sheet(attempt.source.trimEnd().split('\n'))));
  const wrong = report.items.filter((i) => i.correct === false), follow = attempt.explanation.at(-1)?.review?.follow_up;
  const note = h('textarea', { id: 'note', rows: 3, maxlength: 1000, value: attempt.note }), seen = h('input', { id: 'seen', type: 'checkbox' });
  seen.checked = attempt.reviewed;
  const save = async () => { try { await api('PATCH', `${url}/attempts/${attempt.id}`, { note: note.value, reviewed: seen.checked }, auth); toast('Saved'); } catch (e) { toast(errorText(e)); } };
  show(root, page(
    h('div', { class: 'stack-s' }, h('a', { href: `#/t/${task.code}/${key}` }, 'Back to class'), h('h1', {}, attempt.name), h('p', { class: 'muted' }, `${attempt.roll}, ${new Date(attempt.finished * 1000).toLocaleString()}`)),
    attempt.claimed !== report.score && h('p', { class: 'note bad' }, `This student's browser reported ${attempt.claimed}%. Running the code again gives ${report.score}%, which is what you see here.`),
    h('div', { class: 'work' },
      h('div', { class: 'stack' }, h('h2', {}, 'Submitted code'), sheet(attempt.source.trimEnd().split('\n')), testTable(tests)),
      h('div', { class: 'stack noprint' }, h('h2', {}, 'Ask in person'),
        h('p', { class: 'lead' }, follow ?? (wrong.length ? `Open question ${report.items.indexOf(wrong[0]) + 1} together and let ${attempt.name} step through it aloud.` : `${attempt.name} answered everything correctly. Ask how they would handle a much larger input.`)),
        h('label', { for: 'note' }, h('span', {}, 'Your note'), note), h('label', { class: 'row', for: 'seen' }, seen, 'I have spoken to this student'), h('button', { class: 'btn', onclick: save }, 'Save'))),
    reportView(report, { turns: attempt.explanation, answers: attempt.answers, staff: true })));
  scrollTo(0, 0);
}
