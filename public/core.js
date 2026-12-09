/* Shared helpers, API access, dialogs and page routing. */
const $ = selector => document.querySelector(selector);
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
  box.textContent = message;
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
async function loadDocuments() { state.documents = (await api('/api/documents')).documents; return state.documents; }

function empty(title, text, link, linkText) {
  return h('div', {class: 'empty'}, h('strong', {}, title), h('p', {}, text),
    link ? h('a', {class: 'button', href: link}, linkText) : null);
}
function documentPicker(chosen) {
  const ready = readyDocuments();
  if (!ready.length) return empty('No documents yet', 'Upload your study material first.', '#documents', 'Add documents');
  return h('div', {class: 'checks'}, ready.map(d => h('label', {},
    h('input', {type: 'checkbox', value: d.id, checked: chosen ? chosen.includes(d.id) : true}), ' ', d.name)));
}
const picked = box => [...box.querySelectorAll('input[type=checkbox]:checked')].map(i => i.value);
function difficultyPicker(name, value) {
  return h('fieldset', {class: 'segmented'}, h('legend', {}, 'Difficulty'), ['easy', 'medium', 'hard'].map(level =>
    h('label', {}, h('input', {type: 'radio', name, value: level, checked: level === value}), h('span', {}, capital(level)))));
}

const pages = {};  // name -> function(argument) that fills the page
const TITLES = {dashboard: 'DASHBOARD', documents: 'MY DOCUMENTS', practice: 'PRACTICE', exam: 'CREATE EXAM PAPER',
  take: 'ATTEMPT', paper: 'EXAM PAPER', results: 'MY RESULTS', settings: 'SETTINGS', ask: 'ASK NOTEWISE'};
const PARENT = {take: 'practice', paper: 'exam', ask: ''};
async function route() {
  let [name, argument] = location.hash.slice(1).split('/');
  if (!TITLES[name]) name = 'dashboard';
  document.querySelectorAll('.page').forEach(page => page.hidden = page.id !== `page-${name}`);
  const active = PARENT[name] ?? name;
  document.querySelectorAll('[data-nav]').forEach(link => {
    const current = link.dataset.nav === active;
    link.classList.toggle('active', current);
    if (current) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current');
  });
  $('#crumb').textContent = TITLES[name];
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
  $('#collapseButton').setAttribute('aria-label', value ? 'Expand sidebar' : 'Collapse sidebar');
}
try { setCollapsed(localStorage.getItem('notewise.collapsed') === '1'); } catch { /* private window */ }
$('#collapseButton').addEventListener('click', () => {
  setCollapsed(!document.body.classList.contains('collapsed'));
  try { localStorage.setItem('notewise.collapsed', document.body.classList.contains('collapsed') ? '1' : '0'); } catch { /* ignore */ }
});
