/* Dashboard, My Documents, Practice, exam papers, attempts, results and settings. */
const head = (title, text, ...actions) => h('header', {class: 'page-head'}, h('div', {}, h('h1', {}, title), text ? h('p', {}, text) : null),
  actions.length ? h('div', {class: 'actions'}, actions) : null);
const card = (title, ...children) => h('section', {class: 'card'}, title ? h('h2', {}, title) : null, children);
const stat = (label, value) => h('div', {class: 'stat'}, h('strong', {}, String(value)), h('span', {}, label));
const percent = value => value === null || value === undefined ? '—' : `${value}%`;
const MODES = [
  ['mcq', '☑', 'peach', 'MCQ Questions', 'Four options, instant marking'],
  ['numerical', '∑', 'mint', 'Numerical Questions', 'Calculations checked in Python'],
  ['theory', '✎', 'lavender', 'Theoretical Questions', 'Written answers with feedback']];
const modeCards = selected => h('div', {class: 'mode-grid three'}, MODES.map(([key, symbol, tone, title, text]) =>
  h('a', {class: `mode-card${selected === key ? ' selected' : ''}`, href: `#practice/${key}`},
    h('span', {class: `mode-icon ${tone}`}, symbol), h('span', {}, h('strong', {}, title), h('small', {}, text)), h('span', {class: 'mode-arrow'}, '↗'))));
const attemptRow = (a, extra) => h('li', {}, h('a', {href: `#results/${a.id}`}, h('strong', {}, a.title),
  h('small', {}, `${KINDS[a.kind]} · ${capital(a.difficulty)} · ${when(a.created_at)}`)),
  h('b', {}, `${a.score}/${a.total_marks}`, h('small', {}, `${a.percentage}%`)), extra);

// --- dashboard -------------------------------------------------------------
pages.dashboard = async () => {
  const [, results, sets] = await Promise.all([loadDocuments(), api('/api/results'), api('/api/sets')]);
  const {stats, attempts} = results;
  const activity = [
    ...state.documents.map(d => ({at: d.created_at, text: `Uploaded ${d.name}`, link: '#documents'})),
    ...sets.sets.map(s => ({at: s.created_at, text: `Generated ${s.title}`, link: s.kind === 'exam' ? `#paper/${s.id}` : `#take/${s.id}`})),
    ...attempts.map(a => ({at: a.created_at, text: `Completed ${a.title} (${a.percentage}%)`, link: `#results/${a.id}`}))
  ].sort((a, b) => b.at.localeCompare(a.at)).slice(0, 6);
  const name = state.settings.name;
  $('#page-dashboard').replaceChildren(
    head(name ? `Welcome back, ${name}` : 'Welcome to Notewise', 'Turn your study materials into practice that actually sticks.'),
    h('div', {class: 'stats'}, stat('Documents', state.documents.length), stat('Quizzes attempted', stats.quizzes),
      stat('Examinations attempted', stats.exams), stat('Average score', percent(stats.average))),
    card('Practice', modeCards()),
    h('div', {class: 'quick'}, h('a', {class: 'button', href: '#exam'}, 'Create exam paper'),
      h('a', {class: 'button ghost', href: '#documents'}, 'My documents'), h('a', {class: 'button ghost', href: '#ask'}, 'Ask Notewise')),
    h('div', {class: 'columns'},
      card('Recent results', attempts.length ? h('ul', {class: 'rows'}, attempts.slice(0, 4).map(a => attemptRow(a)))
        : h('p', {class: 'muted'}, 'Your scores will appear here after your first quiz.')),
      card('Recent activity', activity.length ? h('ul', {class: 'rows'}, activity.map(a => h('li', {},
        h('a', {href: a.link}, h('strong', {}, a.text), h('small', {}, when(a.at))))))
        : h('p', {class: 'muted'}, 'Nothing yet. Start by uploading a document.'))));
};

// --- documents -------------------------------------------------------------
function renderDocuments(processing = []) {
  const list = $('#documentList');
  if (!state.documents.length && !processing.length) {
    list.replaceChildren(empty('No documents yet', 'Add a PDF or a photo of your notes above.'));
    return;
  }
  const rows = processing.map(name => h('tr', {}, h('td', {}, name), h('td', {}, '—'), h('td', {}, '—'), h('td', {}, 'Now'),
    h('td', {}, h('span', {class: 'badge'}, 'Processing…')), h('td', {})));
  rows.push(...state.documents.map(d => h('tr', {},
    h('td', {}, d.name), h('td', {'data-label': 'Type'}, d.kind.toUpperCase()), h('td', {'data-label': 'Size'}, fileSize(d.size)),
    h('td', {'data-label': 'Uploaded'}, when(d.created_at)),
    h('td', {'data-label': 'Status'}, h('span', {class: `badge ${d.status}`, title: d.error}, capital(d.status))),
    h('td', {class: 'row-actions'},
      h('button', {type: 'button', class: 'button small ghost', onclick: () => preview(d)}, 'Open'),
      h('button', {type: 'button', class: 'button small ghost', onclick: () => documentDetails(d)}, 'Details'),
      h('button', {type: 'button', class: 'button small danger-outline', onclick: () => removeDocument(d)}, 'Delete')))));
  list.replaceChildren(h('table', {class: 'documents'}, h('thead', {}, h('tr', {},
    ['Filename', 'Type', 'Size', 'Uploaded', 'Status', ''].map(t => h('th', {}, t)))), h('tbody', {}, rows)));
}
function preview(d) {
  const url = `/api/documents/${d.id}/file`;
  const view = d.kind === 'pdf' ? h('iframe', {src: url, title: d.name}) : h('img', {src: url, alt: d.name});
  modal(d.name, h('div', {class: 'preview'}, view), [h('a', {class: 'button ghost', href: url, target: '_blank', rel: 'noopener'}, 'Open in new tab')], true);
}
async function documentDetails(d) {
  const data = await api(`/api/documents/${d.id}`).catch(error => toast(error.message, true));
  if (!data) return;
  modal(data.name, [
    h('p', {}, `${data.kind.toUpperCase()} · ${fileSize(data.size)} · ${plural(data.pages, 'page')} · ${data.characters.toLocaleString()} characters · uploaded ${when(data.created_at)}`),
    data.error ? h('p', {class: 'bad-text'}, data.error) : null,
    h('h4', {}, `Extracted text (${plural(data.passages.length, 'passage')})`),
    data.passages.map(p => h('details', {}, h('summary', {}, `Page ${p.page}: ${p.text.slice(0, 70)}…`), h('pre', {}, p.text)))], [], true);
}
async function removeDocument(d) {
  if (!await confirmAction('Delete document?', `“${d.name}” and its search data will be permanently deleted. Saved results are kept.`, 'Delete document')) return;
  try {
    await api(`/api/documents/${d.id}`, {method: 'DELETE'});
    await loadDocuments();
    renderDocuments();
    toast('Document deleted.');
  } catch (error) { toast(error.message, true); }
}
async function upload(files) {
  if (!files.length) return;
  const data = new FormData();
  const names = Array.from(files, file => file.name);
  Array.from(files).forEach(file => data.append('files', file));
  $('#fileInput').value = '';
  const feedback = $('#uploadFeedback');
  feedback.textContent = 'Reading your materials… scanned pages can take a while.';
  renderDocuments(names);
  try {
    const result = await api('/api/upload', {method: 'POST', body: data});
    feedback.textContent = result.warnings.join(' ');
    toast(`${plural(result.documents.length, 'file')} ready.`);
  } catch (error) { feedback.textContent = error.message; }
  await loadDocuments().catch(() => {});
  renderDocuments();
}
pages.documents = async () => { await loadDocuments(); renderDocuments(); };
$('#fileInput').addEventListener('change', event => upload(event.target.files));
['dragenter', 'dragover'].forEach(type => $('#dropzone').addEventListener(type, event => { event.preventDefault(); $('#dropzone').classList.add('dragover'); }));
['dragleave', 'drop'].forEach(type => $('#dropzone').addEventListener(type, event => { event.preventDefault(); $('#dropzone').classList.remove('dragover'); }));
$('#dropzone').addEventListener('drop', event => upload(event.dataTransfer.files));

// --- practice --------------------------------------------------------------
const forms = {};  // kept so a half-filled form survives moving between pages
function setList(sets, title) {
  if (!sets.length) return null;
  return card(title, h('ul', {class: 'rows'}, sets.slice(0, 8).map(s => h('li', {},
    h('a', {href: s.kind === 'exam' ? `#paper/${s.id}` : `#take/${s.id}`}, h('strong', {}, s.title),
      h('small', {}, `${capital(s.difficulty)} · ${s.total_marks} marks · ${when(s.created_at)}`)),
    h('span', {class: 'badge'}, s.kind === 'exam' ? 'View' : 'Attempt')))));
}
function practiceForm(kind) {
  const documents = h('div', {});
  const topics = h('input', {placeholder: 'e.g. kinetic energy, Chapter 3 (leave empty for everything)', maxlength: '500'});
  const count = h('input', {type: 'number', min: '1', max: '20', value: String(state.settings.count), required: true});
  const difficulty = difficultyPicker(`difficulty-${kind}`, state.settings.difficulty);
  const button = h('button', {type: 'submit', class: 'button'}, 'Generate questions');
  const element = h('form', {class: 'card config', onsubmit: event => {
    event.preventDefault();
    const ids = picked(documents);
    if (!ids.length) return toast('Select at least one document.', true);
    busy(button, 'Writing questions…', async () => {
      const set = await api('/api/sets/practice', {method: 'POST', json: {type: kind, document_ids: ids, topics: topics.value,
        difficulty: difficulty.querySelector(':checked').value, count: Number(count.value)}});
      location.hash = `take/${set.id}`;
    });
  }}, h('h2', {}, MODES.find(m => m[0] === kind)[3]),
    h('div', {class: 'field'}, h('span', {}, 'Source documents'), documents),
    h('label', {class: 'field'}, 'Topic or chapter (optional)', topics),
    h('div', {class: 'field-row'}, difficulty, h('label', {class: 'field'}, 'Number of questions', count)), button);
  return {element, documents};
}
pages.practice = async kind => {
  const [, {sets}] = await Promise.all([loadDocuments(), api('/api/sets')]);
  const chosen = MODES.some(m => m[0] === kind) ? kind : null;
  let config = null;
  if (chosen) {
    forms[chosen] ??= practiceForm(chosen);
    const previous = forms[chosen].documents.querySelector('input') ? picked(forms[chosen].documents) : null;
    forms[chosen].documents.replaceChildren(documentPicker(previous));
    config = forms[chosen].element;
  }
  $('#page-practice').replaceChildren(head('Practice', 'Pick a question type, answer in the app, and get marked.'),
    modeCards(chosen), config, setList(sets.filter(s => s.kind !== 'exam'), 'Your question sets') ?? '');
};

// --- attempting ------------------------------------------------------------
let timer;
const draftKey = id => `notewise.draft.${id}`;
function readDraft(id) { try { return JSON.parse(localStorage.getItem(draftKey(id))) || {answers: {}, seconds: 0}; } catch { return {answers: {}, seconds: 0}; } }
function writeDraft(id, draft) { try { localStorage.setItem(draftKey(id), JSON.stringify(draft)); } catch { /* private window */ } }
function answerInput(q, draft, save) {
  const saved = draft.answers[q.id] ??= {id: q.id, choice: null, final: '', text: ''};
  if (q.type === 'mcq') {
    return h('div', {class: 'options'}, q.options.map((option, i) => h('label', {},
      h('input', {type: 'radio', name: q.id, checked: saved.choice === i, onchange: () => { saved.choice = i; save(); }}),
      h('b', {}, 'abcd'[i]), rich(option))));
  }
  const area = h('textarea', {rows: q.type === 'theory' ? 6 : 3, maxlength: '8000',
    placeholder: q.type === 'theory' ? 'Write your answer…' : 'Working (optional, can earn method marks)', oninput: event => { saved.text = event.target.value; save(); }});
  area.value = saved.text;
  if (q.type === 'theory') return area;
  const final = h('input', {maxlength: '100', inputmode: 'text', placeholder: 'Your answer', value: saved.final, oninput: event => { saved.final = event.target.value; save(); }});
  return h('div', {}, h('label', {class: 'final'}, 'Final answer', final, h('span', {}, q.unit)), area);
}
pages.take = async id => {
  const page = $('#page-take');
  if (page.dataset.set === id && page.childElementCount) return startClock(id);
  page.replaceChildren(h('p', {class: 'muted'}, 'Loading questions…'));
  const set = await api(`/api/sets/${id}`);
  const draft = readDraft(id);
  const save = () => writeDraft(id, draft);
  const button = h('button', {type: 'submit', class: 'button'}, 'Submit answers');
  let section;
  const body = set.questions.map(q => {
    const title = set.kind === 'exam' && q.section !== section ? h('h2', {class: 'section-title'}, q.section) : null;
    section = q.section;
    return [title, h('article', {class: 'card question'}, h('div', {class: 'question-head'}, h('b', {}, `Q${q.number}`), h('span', {}, plural(q.marks, 'mark'))),
      rich(q.question), answerInput(q, draft, save))];
  });
  page.dataset.set = id;
  page.dataset.limit = set.duration * 60;
  page.replaceChildren(head(set.title, `${capital(set.difficulty)} · ${set.total_marks} marks`, h('span', {class: 'clock', id: 'clock'})),
    set.warning ? h('div', {class: 'notice'}, set.warning) : '',
    h('form', {onsubmit: async event => {
      event.preventDefault();
      const blank = set.questions.filter(q => { const a = draft.answers[q.id]; return a.choice === null && !a.final.trim() && !a.text.trim(); }).length;
      if (blank && !await confirmAction('Submit with blanks?', `${plural(blank, 'question')} not answered.`, 'Submit anyway')) return;
      busy(button, 'Marking…', async () => {
        const result = await api(`/api/sets/${id}/attempts`, {method: 'POST', json: {answers: Object.values(draft.answers), time_taken: draft.seconds}});
        try { localStorage.removeItem(draftKey(id)); } catch { /* ignore */ }
        clearInterval(timer);
        page.dataset.set = '';
        page.replaceChildren();
        location.hash = `results/${result.id}`;
      });
    }}, body, button));
  page.draft = draft;
  startClock(id);
};
function startClock(id) {
  const page = $('#page-take');
  clearInterval(timer);
  const draw = () => {
    const limit = Number(page.dataset.limit), used = page.draft.seconds;
    const clock = $('#clock');
    if (!clock) return;
    clock.textContent = !limit ? `Time ${duration(used)}` : used < limit ? `${duration(limit - used)} left` : `Time is up · ${duration(used)} used`;
    clock.classList.toggle('over', Boolean(limit) && used >= limit);
  };
  draw();
  timer = setInterval(() => {
    if (page.hidden || document.hidden || page.dataset.set !== id) return;
    page.draft.seconds += 1;
    if (page.draft.seconds % 5 === 0) writeDraft(id, page.draft);
    draw();
  }, 1000);
}

// --- exam papers -----------------------------------------------------------
let examForm;
function buildExamForm() {
  const documents = h('div', {});
  const type = h('fieldset', {class: 'segmented'}, h('legend', {}, 'Examination type'),
    [['mid', 'Mid-Semester · 30 marks'], ['end', 'End-Semester · 50 marks']].map(([value, label], i) =>
      h('label', {}, h('input', {type: 'radio', name: 'exam-type', value, checked: i === 0}), h('span', {}, label))));
  const topics = h('input', {placeholder: 'Comma-separated; leave empty for the whole material', maxlength: '500'});
  const institution = h('input', {placeholder: 'Printed at the top of the paper (optional)', maxlength: '120', value: state.settings.institution});
  const difficulty = difficultyPicker('exam-difficulty', state.settings.difficulty);
  const number = (value, step = '1', max = '40') => h('input', {type: 'number', min: '0', max, step, value: String(value)});
  const counts = {mcq: number(5), numerical: number(3), theory: number(2)};
  const custom = h('input', {type: 'checkbox'});
  const marks = {mcq: number(1, '0.5', '20'), numerical: number(5, '0.5', '20'), theory: number(5, '0.5', '20')};
  const marksRow = h('div', {class: 'field-row', hidden: true}, [['mcq', 'Marks per MCQ'], ['numerical', 'Marks per numerical'], ['theory', 'Marks per theory']]
    .map(([key, label]) => h('label', {class: 'field'}, label, marks[key])));
  const summary = h('div', {class: 'plan', 'aria-live': 'polite'});
  const button = h('button', {type: 'submit', class: 'button', disabled: true}, 'Generate paper');
  const request = () => ({
    exam_type: type.querySelector(':checked').value,
    counts: Object.fromEntries(Object.entries(counts).map(([k, i]) => [k, Number(i.value) || 0])),
    marks: custom.checked ? Object.fromEntries(Object.entries(marks).map(([k, i]) => [k, Number(i.value)])) : null});
  let latest = 0;
  async function plan() {
    const turn = ++latest;
    button.disabled = true;
    marksRow.hidden = !custom.checked;
    let data;
    try { data = await api('/api/exam/plan', {method: 'POST', json: request()}); }
    catch { data = {valid: false, rows: [], error: 'Counts must be whole numbers from 0 to 40, and marks in steps of 0.5.', total: ''}; }
    if (turn !== latest) return;
    const lines = data.rows.map(row => {
      const groups = {};
      row.marks.forEach(m => groups[m] = (groups[m] || 0) + 1);
      return h('li', {}, h('span', {}, row.label), h('span', {}, Object.entries(groups).map(([m, n]) => `${n} × ${plural(Number(m), 'mark')}`).join(' + ')), h('b', {}, String(row.subtotal)));
    });
    const sum = data.rows.reduce((total, row) => total + row.subtotal, 0);
    const parts = [h('h3', {}, 'Marks distribution'), h('ul', {}, lines), h('p', {class: data.valid ? 'good-text' : 'bad-text'},
      data.valid ? `Total ${sum} / ${data.total} ✓` : data.error)];
    if (data.suggestion) {
      const s = data.suggestion;
      parts.push(h('button', {type: 'button', class: 'button small ghost', onclick: () => {
        custom.checked = false;
        Object.keys(counts).forEach(k => counts[k].value = s[k]);
        plan();
      }}, `Use ${s.mcq} MCQ, ${s.numerical} numerical, ${s.theory} theory instead`));
    }
    summary.replaceChildren(...parts);
    button.disabled = !data.valid;
  }
  const element = h('form', {class: 'card config', onsubmit: async event => {
    event.preventDefault();
    const ids = picked(documents);
    if (!ids.length) return toast('Select at least one document.', true);
    if (!await confirmAction('Generate this paper?', summary.querySelector('p').textContent.replace(' ✓', '') + '. Generation can take up to a minute.', 'Generate')) return;
    busy(button, 'Setting your paper…', async () => {
      const set = await api('/api/sets/exam', {method: 'POST', json: {...request(), document_ids: ids, topics: topics.value,
        difficulty: difficulty.querySelector(':checked').value, institution: institution.value}});
      location.hash = `paper/${set.id}`;
    });
  }}, type,
    h('div', {class: 'field'}, h('span', {}, 'Source documents'), documents),
    h('label', {class: 'field'}, 'Topics or chapters (optional)', topics), difficulty,
    h('div', {class: 'field-row'}, [['mcq', 'MCQs'], ['numerical', 'Numerical questions'], ['theory', 'Theoretical questions']]
      .map(([key, label]) => h('label', {class: 'field'}, label, counts[key]))),
    h('label', {class: 'inline'}, custom, ' Set the marks per question myself'), marksRow, summary,
    h('label', {class: 'field'}, 'Institution heading', institution), button);
  element.addEventListener('input', event => { if (event.target !== topics && event.target !== institution && !documents.contains(event.target)) plan(); });
  plan();
  return {element, documents};
}
pages.exam = async () => {
  const [, {sets}] = await Promise.all([loadDocuments(), api('/api/sets')]);
  examForm ??= buildExamForm();
  const previous = examForm.documents.querySelector('input') ? picked(examForm.documents) : null;
  examForm.documents.replaceChildren(documentPicker(previous));
  $('#page-exam').replaceChildren(head('Create Exam Paper', 'A university-style paper from your own material.'), examForm.element,
    setList(sets.filter(s => s.kind === 'exam'), 'Your papers') ?? '');
};
pages.paper = async id => {
  const page = $('#page-paper');
  page.replaceChildren(h('p', {class: 'muted'}, 'Loading paper…'));
  const set = await api(`/api/sets/${id}`);
  const download = (kind, label, ghost = true) => h('a', {class: `button small${ghost ? ' ghost' : ''}`, href: `/api/sets/${id}/pdf?kind=${kind}`, download: ''}, label);
  let section;
  page.replaceChildren(
    head(set.title, 'Answer keys are separate downloads, so the paper stays clean.', h('a', {class: 'button', href: `#take/${id}`}, 'Attempt online')),
    h('div', {class: 'quick'}, download('paper', 'Download PDF', false), h('button', {type: 'button', class: 'button small ghost', onclick: () => window.print()}, 'Print'),
      download('key', 'Answer key PDF'), download('solutions', 'Solutions PDF')),
    set.warning ? h('div', {class: 'notice'}, set.warning) : '',
    h('article', {class: 'sheet'},
      set.institution ? h('h2', {}, set.institution) : null, h('h3', {}, set.title),
      h('p', {class: 'center'}, `Total marks: ${set.total_marks}  |  Difficulty: ${capital(set.difficulty)}${set.duration ? `  |  Time: ${set.duration} minutes` : ''}`),
      set.instructions ? h('div', {}, h('strong', {}, 'General instructions'), h('ol', {}, set.instructions.map(i => h('li', {}, i)))) : null,
      set.questions.map(q => {
        const title = q.section !== section ? h('h4', {}, q.section) : null;
        section = q.section;
        return [title, h('div', {class: 'sheet-question'}, h('b', {}, `Q${q.number}.`),
          h('div', {}, rich(q.question), q.options?.length ? h('ol', {type: 'a'}, q.options.map(o => h('li', {}, rich(o)))) : null),
          h('span', {}, `[${q.marks}]`))];
      })));
};

// --- results ---------------------------------------------------------------
function lineChart(attempts) {
  const points = [...attempts].reverse().slice(-20);
  const ns = 'http://www.w3.org/2000/svg';
  const svg = (tag, attributes, text) => {
    const node = document.createElementNS(ns, tag);
    Object.entries(attributes).forEach(([k, v]) => node.setAttribute(k, v));
    if (text) node.textContent = text;
    return node;
  };
  const x = i => 40 + (points.length === 1 ? 260 : i * 520 / (points.length - 1));
  const y = value => 150 - value * 1.3;
  const chart = svg('svg', {viewBox: '0 0 580 170', class: 'chart', role: 'img', 'aria-label': `Scores of your last ${points.length} attempts, oldest first: ${points.map(p => p.percentage + '%').join(', ')}`});
  [0, 50, 100].forEach(v => chart.append(svg('line', {x1: 36, x2: 570, y1: y(v), y2: y(v), class: 'grid'}), svg('text', {x: 4, y: y(v) + 3}, `${v}%`)));
  chart.append(svg('polyline', {points: points.map((p, i) => `${x(i)},${y(p.percentage)}`).join(' ')}));
  points.forEach((p, i) => {
    const dot = svg('circle', {cx: x(i), cy: y(p.percentage), r: 4});
    dot.append(svg('title', {}, `${p.title}: ${p.percentage}% on ${when(p.created_at)}`));
    chart.append(dot);
  });
  return chart;
}
const bars = (rows, label = text => text) => rows.length ? h('div', {class: 'bars'}, rows.map(r => h('div', {title: `${r.count} ${r.count === 1 ? 'item' : 'items'}`},
  h('span', {}, label(r.label)), h('i', {}, h('em', {style: `width:${r.percentage}%`})), h('b', {}, `${r.percentage}%`)))) : h('p', {class: 'muted'}, 'No data yet.');
async function deleteAttempt(a, done) {
  if (!await confirmAction('Delete this result?', `“${a.title}” from ${when(a.created_at)} (${a.score}/${a.total_marks}) and its answers will be permanently deleted. Your documents and question sets are kept.`, 'Delete result')) return;
  try { await api(`/api/results/${a.id}`, {method: 'DELETE'}); toast('Result deleted.'); done(); }
  catch (error) { toast(error.message, true); }
}
async function resultsList() {
  const {attempts, stats} = await api('/api/results');
  const page = $('#page-results');
  if (!attempts.length) {
    page.replaceChildren(head('My Results', 'Every quiz and exam you complete is recorded here.'),
      empty('No results yet', 'Finish a practice set or an exam to see your performance.', '#practice', 'Start practising'));
    return;
  }
  const clear = h('button', {type: 'button', class: 'button small danger-outline', onclick: async () => {
    if (!await confirmAction('Clear all results?', `This permanently deletes your whole result history (${plural(attempts.length, 'attempt')}). It cannot be undone. Documents, question sets and papers are kept.`, 'Delete all results', 'DELETE')) return;
    try { await api('/api/results?confirm=DELETE', {method: 'DELETE'}); toast('All results deleted.'); resultsList(); }
    catch (error) { toast(error.message, true); }
  }}, 'Clear all results');
  page.replaceChildren(head('My Results', 'Your performance across practice and exams.', clear),
    h('div', {class: 'stats'}, stat('Quizzes', stats.quizzes), stat('Examinations', stats.exams), stat('Average score', percent(stats.average)),
      stat('Highest score', percent(stats.highest)), stat('Overall marks', percent(stats.overall[0]?.percentage))),
    card('Score progression', lineChart(attempts)),
    h('div', {class: 'columns three'}, card('By difficulty', bars(stats.by_difficulty, capital)), card('By question type', bars(stats.by_type, k => KINDS[k])),
      card('By topic', bars(stats.by_topic))),
    card('Recent attempts', h('ul', {class: 'rows'}, attempts.map(a => attemptRow(a,
      h('button', {type: 'button', class: 'button small danger-outline', 'aria-label': `Delete result ${a.title}`, onclick: () => deleteAttempt(a, resultsList)}, 'Delete'))))));
}
async function resultDetail(id) {
  const page = $('#page-results');
  page.replaceChildren(h('p', {class: 'muted'}, 'Loading result…'));
  let a;
  try { a = await api(`/api/results/${id}`); }
  catch (error) { page.replaceChildren(empty('Result unavailable', error.message, '#results', 'Back to results')); return; }
  const given = q => q.type === 'mcq' ? (q.choice === null ? '' : `(${'abcd'[q.choice]}) ${q.options[q.choice]}`) : [q.final && `${q.final} ${q.unit}`.trim(), q.text].filter(Boolean).join('\n\n');
  const right = q => q.type === 'mcq' ? `(${'abcd'[q.correct]}) ${q.options[q.correct]}` : `${q.answer} ${q.unit}`.trim();
  const part = (label, text) => text ? h('div', {class: 'part'}, h('strong', {}, label), rich(text)) : null;
  page.replaceChildren(
    head(a.title, `${KINDS[a.kind]} · ${capital(a.difficulty)} · ${when(a.created_at)}`, h('a', {class: 'button small ghost', href: '#results'}, '← All results'),
      h('a', {class: 'button small', href: `#take/${a.set_id}`}, 'Try again'),
      h('button', {type: 'button', class: 'button small danger-outline', onclick: () => deleteAttempt(a, () => location.hash = 'results')}, 'Delete')),
    h('div', {class: 'stats'}, stat('Marks', `${a.score}/${a.total_marks}`), stat('Percentage', `${a.percentage}%`), stat('Correct', a.correct),
      stat('Partly correct', a.partial), stat('Incorrect', a.incorrect), stat('Unattempted', a.unattempted), stat('Time', a.time_taken ? duration(a.time_taken) : '—')),
    h('p', {class: 'muted'}, `${plural(a.total_questions, 'question')} · Sources: ${a.documents.map(d => d.deleted ? `${d.name} (deleted)` : d.name).join(', ')}`),
    ...a.questions.map(q => h('article', {class: 'card question'},
      h('div', {class: 'question-head'}, h('b', {}, `Q${q.number}`), h('span', {class: `badge ${q.status}`}, capital(q.status)), h('span', {}, `${q.awarded}/${q.marks}`)),
      rich(q.question), q.type === 'mcq' ? h('ol', {type: 'a'}, q.options.map(o => h('li', {}, rich(o)))) : null,
      part('Your answer', given(q) || '_Not answered_'), part(q.type === 'theory' ? 'Reference answer' : 'Correct answer', right(q)), part('Explanation', q.explanation),
      part('What you got right', q.feedback.correct), part('What you missed', q.feedback.missed), part('What was incorrect', q.feedback.incorrect), part('How to improve', q.feedback.improve),
      q.source ? h('p', {class: 'muted'}, `Source: ${q.source.name}, page ${q.source.page}`) : null)));
}
pages.results = id => id ? resultDetail(id) : resultsList();

// --- settings --------------------------------------------------------------
pages.settings = async () => {
  const status = await api('/api/status');
  const s = state.settings;
  const name = h('input', {value: s.name, maxlength: '60'});
  const institution = h('input', {value: s.institution, maxlength: '120'});
  const count = h('input', {type: 'number', min: '1', max: '20', value: String(s.count), required: true});
  const difficulty = difficultyPicker('default-difficulty', s.difficulty);
  const save = h('button', {type: 'submit', class: 'button'}, 'Save preferences');
  const key = h('input', {placeholder: 'Paste an access key', maxlength: '100', autocomplete: 'off'});
  const shown = h('code', {class: 'key'});
  $('#page-settings').replaceChildren(head('Settings'),
    h('form', {class: 'card config', onsubmit: event => {
      event.preventDefault();
      busy(save, 'Saving…', async () => {
        state.settings = (await api('/api/settings', {method: 'PUT', json: {name: name.value.trim(), institution: institution.value.trim(),
          difficulty: difficulty.querySelector(':checked').value, count: Number(count.value)}})).settings;
        examForm = undefined;
        Object.keys(forms).forEach(k => delete forms[k]);
        toast('Preferences saved.');
      });
    }}, h('h2', {}, 'Preferences'), h('label', {class: 'field'}, 'Your name', name), h('label', {class: 'field'}, 'Institution (for exam headings)', institution),
      h('div', {class: 'field-row'}, difficulty, h('label', {class: 'field'}, 'Default number of questions', count)), save),
    h('section', {class: 'card config'}, h('h2', {}, 'Your account'),
      h('p', {}, 'Notewise has no passwords. This browser holds a private access key to your documents and results. Save it to use them on another device, and never share it: anyone with it can see and delete your data.'),
      h('div', {class: 'quick'}, h('button', {type: 'button', class: 'button ghost', onclick: async () => {
        try { shown.textContent = (await api('/api/account/key')).key; } catch (error) { toast(error.message, true); }
      }}, 'Show my access key')), shown,
      h('label', {class: 'field'}, 'Open another account in this browser', key),
      h('button', {type: 'button', class: 'button ghost', onclick: async () => {
        if (!await confirmAction('Switch account?', 'Save your current access key first, or you will lose access to the data shown now.', 'Switch')) return;
        try { await api('/api/account/restore', {method: 'POST', json: {key: key.value.trim()}}); location.hash = 'dashboard'; location.reload(); }
        catch (error) { toast(error.message, true); }
      }}, 'Use this key')),
    h('section', {class: 'card config'}, h('h2', {}, 'System'),
      h('p', {}, `Storage: ${status.storage}${status.persistent ? ' (permanent)' : ' (temporary: set DATABASE_URL)'}`),
      h('p', {}, `AI model: ${status.configured ? 'connected' : 'not configured'} · Scanned-page reading: ${status.ocr_available ? 'available' : 'unavailable'}`),
      h('p', {}, h('a', {href: '#results'}, 'Manage or clear saved results'))));
};

// --- start -----------------------------------------------------------------
window.addEventListener('hashchange', () => { if ($('#modal').open) $('#modal').close(); route(); });
(async () => {
  try {
    state.settings = (await api('/api/me')).settings;
    await loadDocuments();
    const status = await api('/api/status');
    if (!status.persistent) {
      $('#storageNotice').hidden = false;
      $('#storageNotice').textContent = 'Storage is temporary on this server: uploads and results will be lost on restart until DATABASE_URL is set.';
    }
  } catch (error) { toast(error.message, true); }
  route();
})();
