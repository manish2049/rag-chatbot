/* Shared helpers, API access, dialogs and page routing. */
const $ = selector => document.querySelector(selector);
const ICONS = {
  dashboard: '<path d="M4 4h7v7H4zM13 4h7v4h-7zM13 11h7v9h-7zM4 14h7v6H4z"/>',
  documents: '<path d="M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6"/>',
  practice: '<path d="M4 20l4-1L19 8l-3-3L5 16zM14 7l3 3"/>',
  exam: '<path d="M7 4h10v17H7zM9 4V3h6v1M10 10h4M10 14h4M10 18h2"/>',
  results: '<path d="M4 20V4M4 20h16M8 16v-4M12 16V8M16 16v-6"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2"/>',
  ask: '<path d="M21 12a8 8 0 1 1-3.2-6.4M12 17v.01M12 14c0-2 2.5-2 2.5-4A2.5 2.5 0 0 0 10 8.5"/>',
  upload: '<path d="M12 16V4m0 0L8 8m4-4 4 4M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3"/>',
  pdf: '<path d="M6 3h8l4 4v14H6zM14 3v4h4"/><path d="M9 17v-5h1.5a1.5 1.5 0 0 1 0 3H9M14 17v-5h2"/>',
  image: '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="8.5" cy="10" r="1.5"/><path d="M21 16l-5-5-7 8"/>',
  back: '<path d="M15 5l-7 7 7 7"/>',
  next: '<path d="M9 5l7 7-7 7"/>',
  download: '<path d="M12 4v11m0 0 4-4m-4 4-4-4M5 19h14"/>',
  print: '<path d="M7 9V3h10v6M7 19H5a2 2 0 0 1-2-2v-5h18v5a2 2 0 0 1-2 2h-2M7 15h10v6H7z"/>',
  trash: '<path d="M4 7h16M9 7V5h6v2M6 7l1 13h10l1-13M10 11v6M14 11v6"/>',
  eye: '<path d="M2 12s3.6-6 10-6 10 6 10 6-3.6 6-10 6-10-6-10-6z"/><circle cx="12" cy="12" r="2.5"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8v.01"/>',
  check: '<path d="M5 13l4 4L19 7"/>',
  sidebar: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M10 4v16"/>',
};
function icon(name, className = 'icon') {
  const node = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  node.setAttribute('viewBox', '0 0 24 24');
  node.setAttribute('aria-hidden', 'true');
  node.setAttribute('class', className);
  node.innerHTML = ICONS[name] || '';
  return node;
}
const state = {documents: [], settings: {name: '', institution: '', difficulty: 'medium', count: 5}};

function h(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key === 'class') node.className = value;
    else if (key in node && typeof value !== 'string') node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children.flat(Infinity).filter(c => c !== null && c !== undefined && c !== false));
  return node;
}
// Question text may contain Markdown and LaTeX. render() escapes raw HTML.
function rich(text, className = 'md') {
  const node = h('div', {class: className});
  if (window.katex && window.markdownit) node.innerHTML = NotewiseRender.render(text || '', window);
  else node.textContent = text || '';
  return node;
}
async function api(path, options = {}) {
  if (options.json !== undefined) {
    options = {...options, headers: {'Content-Type': 'application/json'}, body: JSON.stringify(options.json)};
  }
  let response;
  try { response = await fetch(path, options); }
  catch { throw new Error('Could not reach the server. Check your connection and try again.'); }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Something went wrong. Please try again.');
  return data;
}
let toastTimer;
function toast(message, bad = false) {
  const box = $('#toast');
  box.replaceChildren(icon(bad ? 'info' : 'check', 'icon'), h('span', {}, message));
  box.className = `toast show${bad ? ' bad' : ''}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => box.className = 'toast', bad ? 7000 : 3500);
}
function modal(title, body, actions = [], wide = false) {
  const box = $('#modal');
  box.className = `modal${wide ? ' wide' : ''}`;
  box.replaceChildren(h('div', {class: 'modal-head'}, h('h3', {}, title),
    h('button', {type: 'button', class: 'icon-button', 'aria-label': 'Close', onclick: () => box.close()}, '×')),
    h('div', {class: 'modal-body'}, body), h('div', {class: 'modal-actions'}, actions));
  box.showModal();
  return box;
}
// Resolves true only when the user presses the confirming button. `word` must be typed for bulk deletion.
function confirmAction(title, message, label, word) {
  return new Promise(resolve => {
    let agreed = false;
    const confirm = h('button', {type: 'button', class: 'button danger', disabled: Boolean(word), onclick: () => { agreed = true; box.close(); }}, label);
    const body = [h('p', {}, message)];
    if (word) body.push(h('label', {class: 'field'}, `Type ${word} to confirm`,
      h('input', {autocomplete: 'off', oninput: event => confirm.disabled = event.target.value.trim() !== word})));
    const box = modal(title, body, [h('button', {type: 'button', class: 'button ghost', onclick: () => box.close()}, 'Cancel'), confirm]);
    box.addEventListener('close', () => resolve(agreed), {once: true});
  });
}
// Disable a button and show progress while a slow request (usually the AI) runs.
async function busy(button, label, task) {
  const original = button.textContent;
  button.disabled = true;
  button.classList.add('loading');
  button.textContent = label;
  try { return await task(); }
  catch (error) { toast(error.message, true); }
  finally { button.disabled = false; button.classList.remove('loading'); button.textContent = original; }
}
const when = iso => new Date(iso).toLocaleString(undefined, {dateStyle: 'medium', timeStyle: 'short'});
const fileSize = bytes => bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;
const duration = seconds => seconds >= 60 ? `${Math.floor(seconds / 60)} min ${seconds % 60} s` : `${seconds} s`;
const capital = text => text.charAt(0).toUpperCase() + text.slice(1);
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
const KINDS = {mcq: 'MCQ', numerical: 'Numerical', theory: 'Theory', exam: 'Examination'};
const readyDocuments = () => state.documents.filter(d => d.status === 'ready');
async function loadDocuments() {
  state.documents = (await api('/api/documents')).documents;
  watchProcessing();
  return state.documents;
}
// Uploads are read on the server in the background. While any are, check every few seconds and say when each is done.
let watching = null;
function watchProcessing() {
  if (watching || !state.documents.some(d => d.status === 'processing')) return;
  watching = setInterval(async () => {
    const before = new Map(state.documents.map(d => [d.id, d.status]));
    try { state.documents = (await api('/api/documents')).documents; } catch { return; }
    const finished = state.documents.filter(d => before.get(d.id) === 'processing' && d.status !== 'processing');
    for (const d of finished) {
      if (d.status === 'ready') toast(`${d.name} is ready.`);
      else toast(d.error || `${d.name} could not be read.`, true);
    }
    const changed = finished.length || state.documents.length !== before.size;
    if (changed && !$('#page-documents').hidden) renderDocuments();
    if (!state.documents.some(d => d.status === 'processing')) {
      clearInterval(watching);
      watching = null;
      const feedback = $('#uploadFeedback');
      if (feedback?.textContent.startsWith('Reading ')) feedback.textContent = '';
    }
  }, 2500);
}

function empty(title, text, link, linkText) {
  return h('div', {class: 'empty'}, h('strong', {}, title), h('p', {}, text),
    link ? h('a', {class: 'button', href: link}, linkText) : null);
}
function documentPicker(chosen) {
  const ready = readyDocuments();
  if (!ready.length) return empty('Nothing to work from yet', 'Add a PDF or a photo of your notes, and it will show up here.', '#documents', 'Add your notes');
  return h('div', {class: 'checks'}, ready.map(d => h('label', {title: d.name},
    h('input', {type: 'checkbox', value: d.id, checked: chosen ? chosen.includes(d.id) : true}), h('span', {}, d.name))));
}
const picked = box => [...box.querySelectorAll('input[type=checkbox]:checked')].map(i => i.value);
function difficultyPicker(name, value) {
  return h('fieldset', {class: 'segmented'}, h('legend', {}, 'Difficulty'), ['easy', 'medium', 'hard'].map(level =>
    h('label', {}, h('input', {type: 'radio', name, value: level, checked: level === value}), h('span', {}, capital(level)))));
}

const pages = {};  // name -> function(argument) that fills the page
const TITLES = {dashboard: 'Dashboard', documents: 'My Documents', practice: 'Practice', exam: 'Create Exam Paper',
  take: 'Attempt', paper: 'Exam paper', results: 'My Results', settings: 'Settings', ask: 'Ask Notewise'};
const PARENT = {take: 'practice', paper: 'exam', ask: null, results: null, documents: null, practice: null, exam: null, settings: null, dashboard: null};
async function route() {
  let [name, argument] = location.hash.slice(1).split('/');
  if (!TITLES[name]) name = 'dashboard';
  const shown = $(`#page-${name}`);
  document.querySelectorAll('.page').forEach(page => page.hidden = page !== shown);
  shown.classList.remove('entering');
  void shown.offsetWidth;  // restart the transition even when the hash changes within a page
  shown.classList.add('entering');
  const active = PARENT[name] ?? name;
  document.querySelectorAll('[data-nav]').forEach(link => {
    const current = link.dataset.nav === active;
    link.classList.toggle('active', current);
    if (current) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current');
  });
  const parent = PARENT[name];
  const trail = [h('a', {href: '#dashboard'}, 'Notewise')];
  if (parent) trail.push(h('a', {href: `#${parent}`}, TITLES[parent]));
  trail.push(h('strong', {id: 'crumb'}, TITLES[name]));
  $('#breadcrumb').replaceChildren(...trail.flatMap((node, i) => i ? [h('span', {'aria-hidden': 'true'}, '/'), node] : [node]));
  closeMenu();
  window.scrollTo(0, 0);
  try { await pages[name]?.(argument); }
  catch (error) { toast(error.message, true); }
}
function closeMenu() { document.body.classList.remove('menu-open'); $('#menuButton').setAttribute('aria-expanded', 'false'); }
$('#menuButton').addEventListener('click', () => {
  const open = document.body.classList.toggle('menu-open');
  $('#menuButton').setAttribute('aria-expanded', String(open));
});
$('#scrim').addEventListener('click', closeMenu);
function setCollapsed(value) {
  document.body.classList.toggle('collapsed', value);
  const label = value ? 'Show sidebar' : 'Hide sidebar';
  $('#collapseText').textContent = label;
  $('#collapseButton').setAttribute('aria-label', label);
  $('#collapseButton').title = label;  // the only label left once the sidebar is narrow
}
// One of these shows at the foot of the sidebar, changing with the day.
const TIPS = ['Testing yourself beats rereading. Even getting it wrong helps it stick.',
  'Short sets, often. Ten questions today will outlast an hour on Sunday.',
  'Check every number against the page it came from. Notewise shows you where.',
  'Stuck on a topic? Put it in the topic box and practise only that.',
  'Sit the paper before you open the answer key. It is worth more that way.'];
$('.collapse-icon').replaceChildren(icon('sidebar'));
document.querySelectorAll('.nav-item[data-nav]').forEach(link => link.querySelector('.nav-icon')?.replaceChildren(icon(link.dataset.nav)));
$('#sideTip').textContent = TIPS[Math.floor(Date.now() / 864e5) % TIPS.length];
try { setCollapsed(localStorage.getItem('notewise.collapsed') === '1'); } catch { /* private window */ }
$('#collapseButton').addEventListener('click', () => {
  setCollapsed(!document.body.classList.contains('collapsed'));
  try { localStorage.setItem('notewise.collapsed', document.body.classList.contains('collapsed') ? '1' : '0'); } catch { /* ignore */ }
});
