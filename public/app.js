const fileInput = document.querySelector('#fileInput');
const dropzone = document.querySelector('#dropzone');
const feedback = document.querySelector('#uploadFeedback');
const documentList = document.querySelector('#documentList');
const messages = document.querySelector('#messages');
const form = document.querySelector('#chatForm');
const input = document.querySelector('#messageInput');
const sendButton = document.querySelector('#sendButton');
let documents = [];
let history = [];
let busy = false;

function setBusy(value) {
  busy = value;
  sendButton.disabled = value;
  document.querySelectorAll('.mode-card').forEach(button => button.disabled = value);
}
function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
const sourceLabel = s => `${s.name}${s.page ? `, page ${s.page}` : ''}`;
function sourcePanel(sources) {
  // Show what the answer cites; if it cites nothing, show everything that was retrieved.
  const cited = sources.filter(s => s.cited);
  const shown = cited.length ? cited : sources;
  const panel = element('div', 'sources');
  panel.appendChild(element('div', '', (cited.length ? 'SOURCES  ·  ' : 'PASSAGES SEARCHED  ·  ') + [...new Set(shown.map(sourceLabel))].join('  ·  ')));
  const details = element('details');
  details.appendChild(element('summary', '', 'View supporting passages'));
  shown.forEach(s => {
    const item = element('div', 'source-item');
    item.dataset.source = s.id || '';
    item.appendChild(element('strong', '', `${s.id ? `[${s.id.slice(1)}] ` : ''}${sourceLabel(s)}`));
    item.appendChild(element('blockquote', '', s.excerpt || ''));
    if (s.passage) {
      const full = element('details', 'full-passage');
      full.append(element('summary', '', 'Full passage'), element('pre', '', s.passage));
      item.appendChild(full);
    }
    details.appendChild(item);
  });
  panel.appendChild(details);
  return panel;
}
function showSource(body, id) {
  const item = body.querySelector(`.source-item[data-source="${id}"]`);
  if (!item) return;
  item.closest('details').open = true;
  body.querySelectorAll('.source-item').forEach(other => other.classList.toggle('highlight', other === item));
  item.scrollIntoView({behavior:'smooth', block:'nearest'});
}
function addMessage(role, text, sources = [], extras = {}) {
  const welcome = messages.querySelector('.welcome-message');
  if (welcome) welcome.remove();
  const row = element('div', `message ${role}`);
  if (role === 'assistant') row.appendChild(element('div', 'message-avatar', '✳'));
  const body = element('div', 'message-body');
  if (role === 'assistant' && window.katex && window.markdownit) {
    const answer = element('div', 'md');
    // render() escapes raw HTML; only its own Markdown and KaTeX markup reaches the page.
    answer.innerHTML = NotewiseRender.render(text, window, sources.map(s => s.id));
    body.appendChild(answer);
  } else {
    body.textContent = text;
  }
  if (extras.calculations?.length) {
    const box = element('div', 'calculations');
    box.appendChild(element('strong', '', 'CALCULATED WITH PYTHON'));
    extras.calculations.forEach(c => box.appendChild(element('code', '', `${c.expression} ${c.approximate ? '≈' : '='} ${c.result}`)));
    body.appendChild(box);
  }
  if (extras.unverified?.length) {
    body.appendChild(element('div', 'number-warning', `Please check: ${extras.unverified.join(', ')} did not match a retrieved passage or a Python calculation.`));
  }
  if (sources.length) body.appendChild(sourcePanel(sources));
  body.addEventListener('click', event => {
    const cite = event.target.closest('.cite');
    if (cite) showSource(body, cite.dataset.source);
  });
  row.appendChild(body);
  messages.appendChild(row);
  messages.scrollTop = messages.scrollHeight;
  return row;
}
async function readJson(response, fallback) {
  // Proxies can answer with HTML, and validation errors carry a list instead of a message.
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : fallback);
  return data;
}
const emptyLibrary = documentList.innerHTML;
function renderDocuments() {
  documentList.replaceChildren();
  if (!documents.length) documentList.innerHTML = emptyLibrary;
  documents.forEach(doc => {
    const item = document.createElement('div');
    item.className = 'document';
    const icon = document.createElement('span');
    icon.className = 'document-icon'; icon.textContent = '▤';
    const name = document.createElement('span');
    name.className = 'document-name'; name.textContent = doc.name;
    const meta = document.createElement('small');
    meta.className = 'document-meta'; meta.textContent = `${doc.pages || 1} ${(doc.pages || 1) === 1 ? 'page' : 'pages'} · Ready to study`;
    name.appendChild(meta); item.append(icon, name); documentList.appendChild(item);
  });
}
async function upload(files) {
  if (!files.length) return;
  const formData = new FormData();
  Array.from(files).forEach(file => formData.append('files', file));
  feedback.textContent = 'Reading your materials…';
  try {
    const response = await fetch('/api/upload', {method:'POST', body:formData});
    const data = await readJson(response, 'Could not upload these files.');
    documents.push(...data.documents.filter(added => !documents.some(doc => doc.id === added.id)));
    renderDocuments();
    feedback.textContent = `${data.documents.length} ${data.documents.length === 1 ? 'file' : 'files'} ready. Choose a practice type below or ask a question.`;
    if (data.warnings?.length) feedback.textContent += ` Note: ${data.warnings.join(' ')}`;
  } catch (error) {
    feedback.textContent = error.message || 'Something went wrong while uploading. Please try again.';
  }
  fileInput.value = '';
}
fileInput.addEventListener('change', event => upload(event.target.files));
['dragenter','dragover'].forEach(type => dropzone.addEventListener(type, event => {event.preventDefault(); dropzone.classList.add('dragover');}));
['dragleave','drop'].forEach(type => dropzone.addEventListener(type, event => {event.preventDefault(); dropzone.classList.remove('dragover');}));
dropzone.addEventListener('drop', event => upload(event.dataTransfer.files));

async function ask(message, mode = 'chat') {
  if (busy || !message.trim()) return;
  if (!documents.length) {
    feedback.textContent = 'Add a PDF or image first so Notewise can use your material.';
    document.querySelector('#materials').scrollIntoView({behavior:'smooth', block:'center'});
    return;
  }
  addMessage('user', message);
  input.value = '';
  setBusy(true);
  const loading = addMessage('assistant', 'Looking through your notes…');
  document.querySelector('#chat').scrollIntoView({behavior:'smooth', block:'nearest'});
  try {
    const response = await fetch('/api/chat', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({message, mode, document_ids:documents.map(doc => doc.id), history})});
    const data = await readJson(response, 'Could not generate an answer.');
    loading.remove();
    addMessage('assistant', data.answer, data.sources || [], {calculations: data.calculations, unverified: data.unverified_numbers});
    history.push({role:'user', content:message}, {role:'assistant', content:data.answer});
    history = history.slice(-12);
  } catch (error) {
    loading.remove();
    addMessage('assistant', error.message || 'Something went wrong. Please try again.');
    if (error.message?.startsWith('Some documents are no longer available')) {
      documents = []; history = []; renderDocuments();  // the server restarted, so these ids are gone
    }
  } finally { setBusy(false); }
}
form.addEventListener('submit', event => {event.preventDefault(); ask(input.value);});
const prompts = {
  mcq: 'Create exam-style multiple choice questions from my notes, with answers and explanations.',
  theory: 'Create exam-style theory questions from my notes, with model answers.',
  numerical: 'Create exam-style numerical problems from my notes, with step-by-step solutions where the material supports them.',
  topics: 'Identify the most important topics in my notes and explain what I should focus on for an exam.'
};
document.querySelectorAll('.mode-card').forEach(button => button.addEventListener('click', () => ask(prompts[button.dataset.mode], button.dataset.mode)));
