/* Dashboard, My Documents, Practice, exam papers, attempts, results and settings. */
// A panel that says what the AI is doing, so a slow request never looks like a hang.
function working(form, message) {
  form.querySelector('.working-panel')?.remove();
  form.append(h('div', {class: 'working-panel'}, h('i', {}), h('span', {}, message)));
}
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
// Separate spans rather than a dot-joined string, so the meta stays scannable.
const meta = (...parts) => h('small', {}, parts.filter(Boolean).map(t => h('span', {}, t)));
const attemptRow = (a, extra) => h('li', {}, h('a', {href: `#results/${a.id}`}, h('strong', {}, a.title),
  meta(capital(a.difficulty), when(a.created_at))),
  h('span', {class: `badge ${a.kind === 'exam' ? 'exam-tag' : ''}`}, KINDS[a.kind]),
  h('b', {}, `${a.score}/${a.total_marks}`, h('small', {}, `${a.percentage}%`)), extra);

// Recent scores as a small drawn line: the first thing a returning student wants to see.
function sparkline(attempts) {
  const points = [...attempts].reverse().slice(-12).map(a => a.percentage);
  if (points.length < 2) return null;
  const ns = 'http://www.w3.org/2000/svg';
  const node = (tag, attributes) => {
    const el = document.createElementNS(ns, tag);
    Object.entries(attributes).forEach(([k, v]) => el.setAttribute(k, v));
    return el;
  };
  const x = i => i * 200 / (points.length - 1);
  const y = v => 54 - v * 0.48;
  const svg = node('svg', {viewBox: '-3 -3 206 60', role: 'img',
    'aria-label': `Your last ${points.length} scores, oldest first: ${points.map(p => p + '%').join(', ')}`});
  svg.append(node('path', {d: points.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(p).toFixed(1)}`).join(' ')}));
  svg.append(node('circle', {cx: x(points.length - 1), cy: y(points.at(-1)), r: 4}));
  return svg;
}

const FEATURES = [
  ['documents', 'My Documents', 'Upload PDFs and photos of your notes. They stay until you delete them.'],
  ['exam', 'Create Exam Paper', 'A 30 or 50 mark paper from your own material, with answer key and solutions.'],
  ['results', 'My Results', 'Every attempt, with marks, feedback and how you are trending.'],
  ['settings', 'Settings', 'Your name, default difficulty, and your private access key.'],
];
const featureCards = counts => h('div', {class: 'features'}, FEATURES.map(([key, title, text]) =>
  h('a', {class: 'feature', href: `#${key}`},
    h('span', {class: 'feature-icon'}, icon(key)),
    h('span', {class: 'feature-body'}, h('strong', {}, title), h('small', {}, text)),
    h('span', {class: 'feature-go'}, counts[key] ? h('em', {}, counts[key]) : null, icon('next')))));

// --- dashboard -------------------------------------------------------------
pages.dashboard = async () => {
  const [, results, sets] = await Promise.all([loadDocuments(), api('/api/results'), api('/api/sets')]);
  const {stats, attempts} = results;
  const activity = [
    ...state.documents.map(d => ({at: d.created_at, text: `Added ${d.name}`, link: '#documents'})),
    ...sets.sets.map(s => ({at: s.created_at, text: `Made ${s.title}`, link: s.kind === 'exam' ? `#paper/${s.id}` : `#take/${s.id}`})),
    ...attempts.map(a => ({at: a.created_at, text: `Finished ${a.title}, scoring ${a.percentage}%`, link: `#results/${a.id}`}))
  ].sort((a, b) => b.at.localeCompare(a.at)).slice(0, 6);

  const name = state.settings.name;
  const latest = attempts[0];
  const line = sparkline(attempts);
  const greeting = latest
    ? [h('h1', {}, name ? `Welcome back, ${name}.` : 'Welcome back.'),
       h('p', {}, `You last scored ${latest.percentage}% on the ${latest.title}. `
         + (readyDocuments().length ? 'Pick up where you left off, or try a different question type.' : 'Add more notes to widen what you can be asked.'))]
    : [h('h1', {}, 'Your notes, ', h('i', {}, 'exam ready'), '.'),
       h('p', {}, readyDocuments().length
         ? 'Your material is in. Generate some questions and see what actually stuck.'
         : 'Add a PDF or a photo of your notes. Notewise reads them and writes practice questions you can answer here.')];

  $('#page-dashboard').replaceChildren(
    h('section', {class: 'hero'},
      h('div', {}, greeting,
        h('div', {class: 'hero-actions'},
          readyDocuments().length
            ? [h('a', {class: 'button', href: '#practice'}, 'Practise now'), h('a', {class: 'button ghost', href: '#exam'}, 'Make an exam paper')]
            : [h('a', {class: 'button', href: '#documents'}, 'Add your notes'), h('a', {class: 'button ghost', href: '#practice'}, 'See how practice works')])),
      line ? h('div', {class: 'spark'}, line, h('b', {}, `${latest.percentage}%`), h('span', {}, 'latest score')) : null),

    h('div', {class: 'stats'}, stat('Documents', state.documents.length), stat('Quizzes attempted', stats.quizzes),
      stat('Exams attempted', stats.exams), stat('Average score', percent(stats.average))),

    card('Practice', modeCards()),

    h('section', {class: 'card'}, h('h2', {}, 'Everything else'),
      featureCards({documents: state.documents.length, results: attempts.length,
        exam: sets.sets.filter(s => s.kind === 'exam').length})),

    h('div', {class: 'columns'},
      card('Recent results', attempts.length ? h('ul', {class: 'rows'}, attempts.slice(0, 4).map(a => attemptRow(a)))
        : h('p', {class: 'muted'}, 'Scores show up here once you finish a set.')),
      card('Recent activity', activity.length ? h('ul', {class: 'rows'}, activity.map(a => h('li', {},
        h('a', {href: a.link}, h('strong', {}, a.text), meta(when(a.at))))))
        : h('p', {class: 'muted'}, 'Nothing yet. Start by adding a document.'))));
};

// --- documents -------------------------------------------------------------
let uploading = [];  // names of files still being sent to the server
function renderDocuments() {
  const list = $('#documentList');
  if (!state.documents.length && !uploading.length) {
    list.replaceChildren(empty('No notes yet', 'Drop a PDF or a photo of your notes above and Notewise will read them.'));
    return;
  }
  const fileName = (name, kind) => h('span', {class: 'file-name'}, icon(kind === 'pdf' ? 'pdf' : 'image', 'file-icon'), h('span', {}, name));
  const working = label => [h('span', {class: 'badge working-badge'}, label), h('span', {class: 'progress'})];
  const rows = uploading.map(name => h('tr', {class: 'working'},
    h('td', {}, fileName(name, name.toLowerCase().endsWith('.pdf') ? 'pdf' : 'image')),
    h('td', {}, '—'), h('td', {}, '—'), h('td', {}, 'Just now'),
    h('td', {'data-label': 'Status'}, working('Uploading…')),
    h('td', {})));
  rows.push(...state.documents.map(d => h('tr', {class: d.status === 'processing' ? 'working' : null},
    h('td', {}, fileName(d.name, d.kind)), h('td', {'data-label': 'Type'}, d.kind.toUpperCase()),
    h('td', {'data-label': 'Size'}, fileSize(d.size)), h('td', {'data-label': 'Added'}, when(d.created_at)),
    h('td', {'data-label': 'Status'}, d.status === 'processing' ? working('Reading…')
      : h('span', {class: `badge ${d.status}`, title: d.error}, d.status === 'ready' ? 'Ready' : capital(d.status))),
    h('td', {class: 'row-actions'},
      h('button', {type: 'button', class: 'button small ghost', title: `Preview ${d.name}`, onclick: () => preview(d)}, icon('eye'), 'Open'),
      h('button', {type: 'button', class: 'button small ghost', title: 'Size, pages and extracted text', onclick: () => documentDetails(d)}, 'Details'),
      h('button', {type: 'button', class: 'button small danger-outline', title: `Delete ${d.name}`, onclick: () => removeDocument(d)}, icon('trash'), 'Delete')))));
  list.replaceChildren(h('table', {class: 'documents'}, h('thead', {}, h('tr', {},
    ['File', 'Type', 'Size', 'Added', 'Status', ''].map(t => h('th', {}, t)))), h('tbody', {}, rows)));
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
    h('p', {}, `${data.kind.toUpperCase()}, ${fileSize(data.size)}, ${plural(data.pages, 'page')}, `
      + `${data.characters.toLocaleString()} characters of readable text. Added ${when(data.created_at)}.`),
    data.error ? h('p', {class: data.status === 'failed' ? 'bad-text' : 'muted'}, data.error) : null,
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
  feedback.textContent = 'Uploading…';
  uploading = names;
  renderDocuments();
  try {
    const result = await api('/api/upload', {method: 'POST', body: data});
    const reading = result.documents.filter(d => d.status === 'processing').length;
    feedback.textContent = [reading ? `Reading ${plural(reading, 'file')}. You can keep using Notewise while this happens.` : '',
      ...result.warnings].filter(Boolean).join(' ');
    if (!reading) toast(`${plural(result.documents.length, 'file')} ready.`);
  } catch (error) { feedback.textContent = error.message; }
  uploading = [];
  await loadDocuments().catch(() => {});
  renderDocuments();
}
pages.documents = async () => {
  await loadDocuments();
  $('#page-documents .page-head').replaceChildren(
    h('div', {}, h('h1', {}, 'My Documents'),
      h('p', {}, 'Upload PDFs or photos of your notes. They stay here, on any device you sign in from, until you delete them.')),
    h('div', {class: 'actions'}, h('button', {type: 'button', class: 'button', onclick: () => $('#fileInput').click()},
      icon('upload'), 'Upload document')));
  renderDocuments();
};
$('#fileInput').addEventListener('change', event => upload(event.target.files));
['dragenter', 'dragover'].forEach(type => $('#dropzone').addEventListener(type, event => { event.preventDefault(); $('#dropzone').classList.add('dragover'); }));
['dragleave', 'drop'].forEach(type => $('#dropzone').addEventListener(type, event => { event.preventDefault(); $('#dropzone').classList.remove('dragover'); }));
$('#dropzone').addEventListener('drop', event => upload(event.dataTransfer.files));

// --- practice --------------------------------------------------------------
const forms = {};  // kept so a half-filled form survives moving between pages
function setList(sets, title) {
  if (!sets.length) return null;
  return card(title, h('ul', {class: 'rows'}, sets.slice(0, 8).map(s => {
    const link = s.kind === 'exam' ? `#paper/${s.id}` : `#take/${s.id}`;
    return h('li', {}, h('a', {href: link}, h('strong', {}, s.title),
      meta(capital(s.difficulty), `${s.total_marks} marks`, when(s.created_at))),
      h('a', {class: 'button small ghost', href: link}, s.kind === 'exam' ? 'Open paper' : 'Attempt'));
  })));
}
function practiceForm(kind) {
  const documents = h('div', {});
  const topics = h('input', {placeholder: 'e.g. kinetic energy, Chapter 3', maxlength: '500'});
  const count = h('input', {type: 'number', min: '1', max: '20', value: String(state.settings.count), required: true});
  const difficulty = difficultyPicker(`difficulty-${kind}`, state.settings.difficulty);
  const button = h('button', {type: 'submit', class: 'button'}, 'Generate questions');
  const element = h('form', {class: 'card config', onsubmit: event => {
    event.preventDefault();
    const ids = picked(documents);
    if (!ids.length) return toast('Select at least one document.', true);
    working(element, 'Reading your material and writing questions. This usually takes under a minute.');
    busy(button, 'Writing questions…', async () => {
      try {
        const set = await api('/api/sets/practice', {method: 'POST', json: {type: kind, document_ids: ids, topics: topics.value,
          difficulty: difficulty.querySelector(':checked').value, count: Number(count.value)}});
        location.hash = `take/${set.id}`;
      } finally { element.querySelector('.working-panel')?.remove(); }
    });
  }}, h('h2', {}, MODES.find(m => m[0] === kind)[3]),
    h('div', {class: 'field'}, h('span', {}, 'Source documents'), documents),
    h('label', {class: 'field'}, 'Topic or chapter',
      h('span', {class: 'hint'}, 'Narrow the questions to one idea. Leave empty to use everything.'), topics),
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
  $('#page-practice').replaceChildren(head('Practice', 'Pick a question type, answer it here, and get marked straight away.'),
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
  page.replaceChildren(h('p', {class: 'muted'}, 'Loading your questions…'));
  const set = await api(`/api/sets/${id}`);
  const draft = readDraft(id);
  const save = () => { writeDraft(id, draft); drawProgress(); };
  const answered = q => {
    const a = draft.answers[q.id] || {};
    return q.type === 'mcq' ? a.choice !== null && a.choice !== undefined : Boolean((a.final || a.text || '').trim());
  };

  let current = 0;
  const cards = set.questions.map((q, index) => h('article', {class: 'card question'},
    h('div', {class: 'question-head'},
      h('b', {}, `Q${q.number}`),
      q.section ? h('span', {class: 'badge'}, q.section.replace(/^Section \w+ – /, '')) : null,
      h('span', {}, plural(q.marks, 'mark'))),
    rich(q.question),
    answerInput(q, draft, save)));

  // One question at a time by default; the whole paper is a click away.
  let mode = 'one';
  const dots = h('div', {class: 'dots'});
  const counter = h('span', {class: 'progress-count'});
  const bar = h('i', {}, h('em', {}));
  const previous = h('button', {type: 'button', class: 'button ghost', onclick: () => go(current - 1)}, icon('back'), 'Previous');
  const next = h('button', {type: 'button', class: 'button ghost', onclick: () => go(current + 1)}, 'Next', icon('next'));
  const submit = h('button', {type: 'submit', class: 'button'}, 'Finish and submit');
  const toggle = h('button', {type: 'button', class: 'button small ghost', onclick: () => {
    mode = mode === 'one' ? 'all' : 'one';
    toggle.textContent = mode === 'one' ? 'View whole paper' : 'One at a time';
    drawProgress();
  }}, 'View whole paper');

  function drawProgress() {
    const done = set.questions.filter(answered).length;
    counter.textContent = mode === 'one'
      ? `Question ${current + 1} of ${set.questions.length} · ${done} answered`
      : `${done} of ${set.questions.length} answered`;
    bar.firstChild.style.width = `${100 * done / set.questions.length}%`;
    dots.replaceChildren(...set.questions.map((q, i) => h('button', {type: 'button',
      class: `dot${answered(q) ? ' done' : ''}${mode === 'one' && i === current ? ' here' : ''}`,
      'aria-label': `Question ${i + 1}${answered(q) ? ', answered' : ''}`, onclick: () => { mode = 'one'; toggle.textContent = 'View whole paper'; go(i); }})));
    cards.forEach((cardNode, i) => cardNode.hidden = mode === 'one' && i !== current);
    previous.disabled = mode !== 'one' || current === 0;
    next.disabled = mode !== 'one' || current === set.questions.length - 1;
    previous.hidden = next.hidden = mode !== 'one';
  }
  function go(index) {
    current = Math.min(Math.max(index, 0), set.questions.length - 1);
    drawProgress();
    cards[current].scrollIntoView({block: 'nearest', behavior: 'smooth'});
    cards[current].querySelector('input, textarea')?.focus({preventScroll: true});
  }

  page.dataset.set = id;
  page.dataset.limit = set.duration * 60;
  page.replaceChildren(
    head(set.title, `${capital(set.difficulty)} difficulty, ${set.total_marks} marks in total. Your answers are saved as you go.`,
      h('a', {class: 'button small ghost', href: set.kind === 'exam' ? `#paper/${id}` : '#practice'}, icon('back'), 'Leave'),
      h('span', {class: 'clock', id: 'clock'})),
    set.warning ? h('div', {class: 'notice'}, set.warning) : '',
    h('div', {class: 'progress-bar'}, counter, bar, toggle),
    dots,
    h('form', {onsubmit: async event => {
      event.preventDefault();
      const blank = set.questions.filter(q => !answered(q)).length;
      if (blank && !await confirmAction('Submit with blanks?',
        `${plural(blank, 'question')} not answered. They will score zero.`, 'Submit anyway')) return;
      busy(submit, 'Marking your answers…', async () => {
        const result = await api(`/api/sets/${id}/attempts`,
          {method: 'POST', json: {answers: Object.values(draft.answers), time_taken: draft.seconds}});
        try { localStorage.removeItem(draftKey(id)); } catch { /* ignore */ }
        clearInterval(timer);
        page.dataset.set = '';
        page.replaceChildren();
        location.hash = `results/${result.id}`;
      });
    }}, cards, h('div', {class: 'attempt-footer'}, previous, next, submit)));
  page.draft = draft;
  drawProgress();
  startClock(id);
};

function startClock(id) {
  const page = $('#page-take');
  clearInterval(timer);
  const draw = () => {
    const limit = Number(page.dataset.limit), used = page.draft.seconds;
    const clock = $('#clock');
    if (!clock) return;
    clock.textContent = !limit ? `Time ${duration(used)}` : used < limit ? `${duration(limit - used)} left` : `Time is up, ${duration(used)} used`;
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
    [['mid', 'Mid-semester, 30 marks'], ['end', 'End-semester, 50 marks']].map(([value, label], i) =>
      h('label', {}, h('input', {type: 'radio', name: 'exam-type', value, checked: i === 0}), h('span', {}, label))));
  const topics = h('input', {placeholder: 'Leave empty for the whole material', maxlength: '500'});
  const institution = h('input', {placeholder: 'Your college or university', maxlength: '120', value: state.settings.institution});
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
  const step = (number, title, note, ...body) => h('section', {class: 'step'},
    h('div', {class: 'step-head'}, h('span', {class: 'step-number'}, String(number)),
      h('div', {}, h('h3', {}, title), note ? h('p', {}, note) : null)),
    h('div', {class: 'step-body'}, body));
  const element = h('form', {class: 'card config wizard', onsubmit: async event => {
    event.preventDefault();
    const ids = picked(documents);
    if (!ids.length) return toast('Choose at least one document to set the paper from.', true);
    if (!await confirmAction('Generate this paper?', summary.querySelector('p').textContent.replace(' ✓', '') + '. This can take up to a minute.', 'Generate')) return;
    working(element, 'Choosing passages, writing questions and checking every calculation. This can take a minute.');
    busy(button, 'Setting your paper…', async () => {
      try {
        const set = await api('/api/sets/exam', {method: 'POST', json: {...request(), document_ids: ids, topics: topics.value,
          difficulty: difficulty.querySelector(':checked').value, institution: institution.value}});
        location.hash = `paper/${set.id}`;
      } finally { element.querySelector('.working-panel')?.remove(); }
    });
  }},
    step(1, 'What to set it from', 'Questions are written only from the material you pick here.',
      h('div', {class: 'field'}, h('span', {}, 'Source documents'), documents),
      h('label', {class: 'field'}, 'Topics or chapters',
        h('span', {class: 'hint'}, 'Comma-separated, for example: kinetic energy, momentum. Leave empty to cover everything.'), topics)),
    step(2, 'The shape of the paper', 'Pick the exam and how many questions of each type. The marks are worked out for you.',
      type, difficulty,
      h('div', {class: 'field-row'}, [['mcq', 'MCQs'], ['numerical', 'Numerical questions'], ['theory', 'Theoretical questions']]
        .map(([key, label]) => h('label', {class: 'field'}, label, counts[key]))),
      h('label', {class: 'inline'}, custom, ' Set the marks per question myself'), marksRow, summary),
    step(3, 'Finish up', null,
      h('label', {class: 'field'}, 'Institution heading',
        h('span', {class: 'hint'}, 'Printed at the top of the paper and its PDFs. Optional.'), institution),
      button));
  element.addEventListener('input', event => { if (event.target !== topics && event.target !== institution && !documents.contains(event.target)) plan(); });
  plan();
  return {element, documents};
}
pages.exam = async () => {
  const [, {sets}] = await Promise.all([loadDocuments(), api('/api/sets')]);
  examForm ??= buildExamForm();
  const previous = examForm.documents.querySelector('input') ? picked(examForm.documents) : null;
  examForm.documents.replaceChildren(documentPicker(previous));
  $('#page-exam').replaceChildren(head('Create Exam Paper', 'A university-style paper built from your own material, with the marks adding up exactly.'), examForm.element,
    setList(sets.filter(s => s.kind === 'exam'), 'Your papers') ?? '');
};
pages.paper = async id => {
  const page = $('#page-paper');
  page.replaceChildren(h('p', {class: 'muted'}, 'Loading paper…'));
  const set = await api(`/api/sets/${id}`);
  const download = (kind, label, ghost = true) => h('a', {class: `button small${ghost ? ' ghost' : ''}`,
    href: `/api/sets/${id}/pdf?kind=${kind}`, download: ''}, icon('download'), label);
  let section;
  page.replaceChildren(
    head(set.title, 'The answer key and solutions are separate downloads, so you can sit the paper first.',
      h('a', {class: 'button small ghost', href: '#exam'}, icon('back'), 'All papers'),
      h('a', {class: 'button', href: `#take/${id}`}, 'Attempt online')),
    h('div', {class: 'quick'}, download('paper', 'Download PDF', false), h('button', {type: 'button', class: 'button small ghost', onclick: () => window.print()}, icon('print'), 'Print'),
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
    page.replaceChildren(head('My Results', 'Every quiz and exam you finish is kept here.'),
      empty('Nothing scored yet', 'Finish a practice set and your marks, feedback and progress will appear here.', '#practice', 'Start practising'));
    return;
  }
  const clear = h('button', {type: 'button', class: 'button small danger-outline', onclick: async () => {
    if (!await confirmAction('Clear all results?', `This permanently deletes your whole result history (${plural(attempts.length, 'attempt')}). It cannot be undone. Documents, question sets and papers are kept.`, 'Delete all results', 'DELETE')) return;
    try { await api('/api/results?confirm=DELETE', {method: 'DELETE'}); toast('All results deleted.'); resultsList(); }
    catch (error) { toast(error.message, true); }
  }}, 'Clear all results');
  let filter = 'all';
  const list = h('ul', {class: 'rows'});
  const tabs = h('div', {class: 'tabs', role: 'tablist'}, [['all', 'All'], ['practice', 'Practice'], ['exam', 'Exams']]
    .map(([key, label]) => h('button', {type: 'button', role: 'tab', class: `tab${key === 'all' ? ' on' : ''}`,
      onclick: event => {
        filter = key;
        tabs.querySelectorAll('.tab').forEach(t => t.classList.toggle('on', t === event.currentTarget));
        draw();
      }}, label, h('em', {}, String(key === 'all' ? attempts.length : attempts.filter(a => (a.kind === 'exam') === (key === 'exam')).length)))));
  function draw() {
    const shown = attempts.filter(a => filter === 'all' || (a.kind === 'exam') === (filter === 'exam'));
    list.replaceChildren(...(shown.length ? shown.map(a => attemptRow(a,
      h('button', {type: 'button', class: 'button small danger-outline', 'aria-label': `Delete result for ${a.title}`,
        onclick: () => deleteAttempt(a, resultsList)}, icon('trash'), 'Delete')))
      : [h('li', {}, h('p', {class: 'muted'}, `No ${filter === 'exam' ? 'exam' : 'practice'} attempts yet.`))]));
  }
  draw();
  page.replaceChildren(head('My Results', 'How you are doing across practice and exams.', clear),
    h('div', {class: 'stats'}, stat('Quizzes', stats.quizzes), stat('Examinations', stats.exams), stat('Average score', percent(stats.average)),
      stat('Highest score', percent(stats.highest)), stat('Overall marks', percent(stats.overall[0]?.percentage))),
    card('Score progression', lineChart(attempts)),
    h('div', {class: 'columns three'}, card('By difficulty', bars(stats.by_difficulty, capital)), card('By question type', bars(stats.by_type, k => KINDS[k])),
      card('By topic', bars(stats.by_topic))),
    h('section', {class: 'card'}, h('div', {class: 'card-head'}, h('h2', {}, 'All attempts'), tabs), list));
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
    head(a.title, `${KINDS[a.kind]}, ${a.difficulty} difficulty. Attempted ${when(a.created_at)}.`,
      h('a', {class: 'button small ghost', href: '#results'}, 'All results'),
      h('a', {class: 'button small', href: `#take/${a.set_id}`}, 'Try again'),
      h('button', {type: 'button', class: 'button small danger-outline', onclick: () => deleteAttempt(a, () => location.hash = 'results')}, 'Delete')),
    h('div', {class: 'stats'}, stat('Marks', `${a.score}/${a.total_marks}`), stat('Percentage', `${a.percentage}%`), stat('Correct', a.correct),
      stat('Partly correct', a.partial), stat('Incorrect', a.incorrect), stat('Unattempted', a.unattempted), stat('Time', a.time_taken ? duration(a.time_taken) : '—')),
    h('p', {class: 'muted'}, `${plural(a.total_questions, 'question')}, from ${a.documents.map(d => d.deleted ? `${d.name} (deleted)` : d.name).join(', ')}.`),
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
    h('section', {class: 'card config'}, h('h2', {}, 'This install'),
      h('p', {}, `Storage: ${status.storage}${status.persistent ? ' (permanent)' : ' (temporary: set DATABASE_URL)'}`),
      h('p', {}, `AI model: ${status.configured ? 'connected' : 'not configured'}.`),
      h('p', {}, `Reading scanned pages and photos: ${status.ocr_available ? 'available' : 'unavailable'}.`),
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
