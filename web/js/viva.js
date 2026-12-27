// The viva itself: one question at a time, then the marked report.
import { h, show, sheet, tick, toast } from './core.js';
import { t, rich, getLang, errorText } from './i18n.js';

const SPEECH = window.SpeechRecognition || window.webkitSpeechRecognition;

/* Runs every question that is not already in `state`. `state` is {answers, turns, began, explained};
   the caller may persist it, which is how a reloaded page continues the same viva. */
export async function runViva(root, questions, { seconds = 0, state, onChange = () => {}, onExplain }) {
  for (const [i, q] of questions.entries()) {
    if (q.answer === 'speech') {
      if (!state.explained) await askSpeech(root, q, i, questions.length, onExplain, state);
      state.explained = true;
    } else if (!state.answers[q.id]) {
      state.began[q.id] ??= Date.now();
      onChange();
      state.answers[q.id] = await askScored(root, q, i, questions.length, seconds, state.began[q.id]);
    }
    onChange(q);
  }
}
export const newState = () => ({ answers: {}, turns: [], began: {}, explained: false });
export const texts = (answers) => Object.fromEntries(Object.entries(answers).map(([k, v]) => [k, v.text]));

function frame(q, i, total, { code, clock, body }) {
  return h('section', { class: 'band' }, h('div', { class: 'wrap work' },
    h('div', { class: 'stack-s' }, h('p', { class: 'label' }, t(q.kind === 'debug' ? 'broken_code' : 'the_code')), code),
    h('div', { class: 'stack' },
      h('div', { class: 'row spread' },
        h('div', { class: 'stack-s' }, h('p', { class: 'muted' }, t('of', { n: i + 1, total })),
          h('div', { class: 'dots', 'aria-hidden': 'true' }, Array.from({ length: total }, (_, k) => h('i', { class: k < i ? 'done' : k === i ? 'here' : null })))),
        clock),
      body)));
}

function askScored(root, q, i, total, seconds, began) {
  return new Promise((resolve) => {
    let away = 0, value = '', timer, finished = false;
    const left = () => { if (document.hidden) away++; };
    document.addEventListener('visibilitychange', left);
    const done = (text) => {
      if (finished) return;
      finished = true;
      clearInterval(timer);
      document.removeEventListener('visibilitychange', left);
      resolve({ text: String(text).slice(0, 600), seconds: Math.round((Date.now() - began) / 1000), away });
    };

    const lock = h('button', { class: 'btn', type: 'submit', disabled: true }, t('lock'));
    const setValue = (v) => { value = String(v); lock.disabled = !value.trim(); };
    let input, code;
    if (q.answer === 'line') {
      input = h('p', { class: 'note', 'aria-live': 'polite' }, t('pick'));
      code = sheet(q.rows, { onpick: (line) => { setValue(line); show(input, t('picked', { line })); } });
    } else {
      code = sheet(q.rows, { focus: q.focus });
      const long = q.prompt.endsWith('prints');
      const start = q.answer === 'call' ? q.params.name + '()' : '';
      const crash = q.kind === 'modify' && h('button', { class: 'btn quiet', type: 'button', onclick: () => { box.value = ''; crash.classList.add('on'); setValue('!error'); } }, t('crash'));
      const box = h(long ? 'textarea' : 'input', { id: 'answer', class: 'mono', autocomplete: 'off', autocapitalize: 'off', spellcheck: 'false', rows: long ? 6 : null, value: start, maxlength: 600,
        oninput: () => { crash && crash.classList.remove('on'); setValue(box.value); } });
      input = h('div', { class: 'stack-s' }, h('label', { for: 'answer' }, h('span', {}, t('answer'))), box, crash);
      setTimeout(() => { box.focus({ preventScroll: true }); if (start) box.setSelectionRange(start.length - 1, start.length - 1); });
    }

    const clock = seconds ? h('span', { class: 'clock', role: 'timer' }) : null;
    if (seconds) {
      const beat = () => {
        const rest = Math.max(0, Math.ceil(seconds - (Date.now() - began) / 1000));
        clock.textContent = rest;
        clock.classList.toggle('low', rest <= 10);
        if (!rest) done(value);
      };
      timer = setInterval(beat, 250);
      beat();
      if (finished) return;
    }
    show(root, frame(q, i, total, { code, clock, body: h('form', { class: 'stack', onsubmit: (e) => { e.preventDefault(); if (value.trim()) done(value); } },
      h('p', { class: 'ask' }, rich(q.prompt, q.params)), input,
      h('div', { class: 'row' }, lock, h('button', { class: 'btn quiet', type: 'button', onclick: () => done('') }, t('skip')))) }));
    scrollTo(0, 0);
  });
}

function askSpeech(root, q, i, total, onExplain, state) {
  return new Promise((resolve) => {
    const area = h('div', { class: 'stack' });
    show(root, frame(q, i, total, { code: sheet(q.rows, { focus: q.focus }), body: area }));
    scrollTo(0, 0);

    const round = (question) => {
      let ears;
      const box = h('textarea', { rows: 5, maxlength: 1500, 'aria-label': t('answer'), oninput: () => { send.disabled = !box.value.trim(); } });
      const listen = () => {
        if (ears) return ears.stop();
        ears = new SPEECH();
        ears.lang = { en: 'en-IN', hi: 'hi-IN', te: 'te-IN' }[getLang()];
        ears.continuous = true; ears.interimResults = true;
        const before = box.value.trim() ? box.value.trim() + ' ' : '';
        ears.onresult = (e) => { box.value = before + [...e.results].map((r) => r[0].transcript).join(' '); send.disabled = !box.value.trim(); };
        ears.onerror = (e) => toast(e.error);
        ears.onend = () => { ears = null; mic.classList.remove('live'); mic.textContent = t('speak'); };
        ears.start(); mic.classList.add('live'); mic.textContent = t('stop');
      };
      const submit = async () => {
        ears?.stop();
        const text = box.value.trim(), wait = h('p', { class: 'loading' }, t('thinking'));
        box.readOnly = true; buttons.replaceWith(wait);
        try {
          const { review, more } = await onExplain(text, state.turns);
          state.turns.push({ text, lang: getLang(), review });
          if (!more) return resolve();
          wait.replaceWith(h('p', { class: 'note' }, review.feedback), h('h3', {}, t('follow')));
          round([review.follow_up]);
        } catch (e) {
          if (e.code === 'already_answered') return resolve();
          box.readOnly = false; wait.replaceWith(buttons); toast(errorText(e));
        }
      };
      const send = h('button', { class: 'btn', type: 'button', disabled: true, onclick: submit }, t('send'));
      const mic = SPEECH && h('button', { class: 'btn quiet', type: 'button', onclick: listen }, t('speak'));
      const buttons = h('div', { class: 'row' }, mic, send, h('button', { class: 'btn quiet', type: 'button', onclick: () => { ears?.stop(); resolve(); } }, t('skip')));
      area.append(h('p', { class: 'ask' }, question), h('p', { class: 'muted' }, t('explain_hint')), box, buttons);
      box.focus({ preventScroll: true });
    };
    round(rich(q.prompt, q.params));
  });
}

// ------------------------------------------------------------------ report
export const band = (score) => (score >= 75 ? 'high' : score >= 40 ? 'mid' : 'low');

function given(item) {
  const v = String(item.given ?? '').trim();
  if (!v) return t('nothing');
  if (v === '!error') return t('crash');
  return item.answer === 'line' ? t('line_n', { line: v }) : h('span', { class: 'out' }, v);
}
function truth({ answer, truth: a }) {
  if (answer === 'line') return [t('line_n', { line: a.line }), ': ', h('code', {}, a.old), ' → ', h('code', {}, a.new)];
  if (a.error) return [t('crash'), ' (', h('code', {}, a.error), ')'];
  return h('span', { class: 'out' }, a.display ?? a.text);
}

export function reportView(report, { turns = [], answers = {}, practice = false, staff = false } = {}) {
  const level = band(report.score);
  return h('div', { class: 'stack-l' },
    h('div', { class: 'score' },
      h('p', { class: 'big ' + band(report.score) }, String(report.right), h('small', {}, ' / ' + report.total)),
      h('div', { class: 'stack-s' }, h('h2', { class: level }, t('band_' + level)), !staff && h('p', {}, t('say_' + level)), h('p', { class: 'muted' }, t('band_note'))),
      h('div', { class: 'bars' }, Object.entries(report.skills).map(([k, s]) => [
        h('span', {}, t(k)), h('span', { class: 'track' }, h('i', { style: `width:${100 * s.right / s.total}%` })), h('span', { class: 'cell' }, `${s.right}/${s.total}`)]))),
    h('div', {}, report.items.map((item) => (item.answer === 'speech' ? speechItem(item, turns, practice, staff) : scoredItem(item, staff && answers[item.id])))));
}

function scoredItem(item, extra) {
  return h('article', { class: 'item' }, tick(item.correct ? 'yes' : 'no'),
    h('div', { class: 'stack-s' },
      h('p', { class: 'muted small' }, t(item.skill), extra && `, ${extra.seconds} s` + (extra.away ? `, left the page ${extra.away}×` : '')),
      h('h3', { class: 'ask' }, rich(item.prompt, item.params)),
      h('dl', { class: 'pairs' }, h('dt', {}, t('you_said')), h('dd', {}, given(item)),
        (!item.correct || item.answer === 'line') && [h('dt', {}, t(item.answer === 'call' ? 'one_way' : 'actual')), h('dd', {}, truth(item))],
        item.unchanged != null && [h('dt', {}, t('before')), h('dd', { class: 'out' }, item.unchanged)]),
      item.replay && item.replay.steps.length > 0 && replay(item.replay)));
}

function speechItem(item, turns, practice, staff) {
  const last = turns.at(-1)?.review, a = item.truth;
  return h('article', { class: 'item' }, tick(last ? { clear: 'yes', partial: 'wait', unclear: 'no' }[last.verdict] : 'wait'),
    h('div', { class: 'stack-s' },
      h('p', { class: 'muted small' }, t('explain')),
      h('h3', { class: 'ask' }, rich(item.prompt, item.params)),
      turns.length ? turns.map((turn, i) => [
        i > 0 && turns[i - 1].review && h('p', {}, h('b', {}, turns[i - 1].review.follow_up)),
        h('blockquote', { class: 'note' }, turn.text)]) : h('p', {}, t('nothing')),
      last && h('p', {}, h('b', {}, `${t('examiner')}: ${t('v_' + last.verdict)}. `), staff ? last.teacher_note : last.feedback),
      h('dl', { class: 'pairs' }, h('dt', {}, h('code', {}, a.call)), h('dd', { class: 'out' }, a.normal), h('dt', {}, t('truth_explain')), h('dd', { class: 'out' }, a.without)),
      !staff && turns.length > 0 && !last && h('p', { class: 'muted' }, t(practice ? 'saved_practice' : 'for_teacher'))));
}

// Step through a real recorded run: highlighted line plus the variables after it.
function replay(r) {
  const holder = h('div');
  const build = () => {
    if (holder.childElementCount) return;
    let at = 0;
    const code = sheet(r.rows), rows = code.querySelectorAll('li');
    const label = h('p', { class: 'muted', 'aria-live': 'polite' }), vars = h('table', { class: 'vars' });
    const slide = h('input', { type: 'range', min: 0, max: r.steps.length - 1, value: 0, 'aria-label': t('watch'), oninput: () => go(+slide.value) });
    const back = h('button', { class: 'btn quiet', type: 'button', onclick: () => go(at - 1) }, t('prev'));
    const fwd = h('button', { class: 'btn', type: 'button', onclick: () => go(at + 1) }, t('next'));
    const go = (n) => {
      at = Math.max(0, Math.min(r.steps.length - 1, n));
      const s = r.steps[at], old = r.steps[at - 1]?.vars ?? {};
      rows.forEach((li, i) => li.classList.toggle('now', i + 1 === s.line));
      show(label, t('step', { n: at + 1, total: r.steps.length }) + ', ' + t('line_n', { line: s.line }));
      show(vars, h('tbody', {}, Object.entries(s.vars).map(([k, v]) => h('tr', { class: old[k] !== v ? 'new' : null }, h('td', {}, k), h('td', {}, v)))));
      slide.value = at; back.disabled = !at; fwd.disabled = at === r.steps.length - 1;
    };
    show(holder, h('div', { class: 'player' }, code, h('div', { class: 'stack-s' }, h('p', {}, h('code', {}, r.call)), label, slide, h('div', { class: 'row' }, back, fwd),
      h('p', { class: 'label' }, t('after')), vars, h('p', {}, t('result') + ': ', h('span', { class: 'out' }, r.result)), r.cut && h('p', { class: 'muted small' }, t('cut', { n: r.steps.length })))));
    go(0);
  };
  return h('details', { class: 'noprint', ontoggle: build }, h('summary', {}, t('watch')), holder);
}
