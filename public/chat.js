/* Ask Notewise: grounded chat over the selected documents. */
const messages = $('#messages');
const form = $('#chatForm');
const input = $('#messageInput');
const sendButton = $('#sendButton');
let chatHistory = [];
let chatBusy = false;

function setBusy(value) {
  chatBusy = value;
  sendButton.disabled = value;
  $('#topicsButton').disabled = value;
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

async function ask(message, mode = 'chat') {
  if (chatBusy || !message.trim()) return;
  const ids = picked($('#chatDocs'));
  if (!ids.length) { toast(readyDocuments().length ? 'Select at least one document.' : 'Add a document in My Documents first.', true); return; }
  addMessage('user', message);
  input.value = '';
  setBusy(true);
  const loading = addMessage('assistant', 'Looking through your notes…');
  try {
    const data = await api('/api/chat', {method: 'POST', json: {message, mode, document_ids: ids, history: chatHistory}});
    loading.remove();
    addMessage('assistant', data.answer, data.sources || [], {calculations: data.calculations, unverified: data.unverified_numbers});
    chatHistory.push({role: 'user', content: message}, {role: 'assistant', content: data.answer});
    chatHistory = chatHistory.slice(-12);
  } catch (error) {
    loading.remove();
    addMessage('assistant', error.message);
  } finally { setBusy(false); }
}
form.addEventListener('submit', event => { event.preventDefault(); ask(input.value); });
$('#topicsButton').addEventListener('click', () => ask('Identify the most important topics in my notes and explain what I should focus on for an exam.', 'topics'));
pages.ask = async () => {
  await loadDocuments();
  const box = $('#chatDocs div');
  const unchecked = [...box.querySelectorAll('input:not(:checked)')].map(i => i.value);
  box.replaceChildren(documentPicker(readyDocuments().map(d => d.id).filter(id => !unchecked.includes(id))));
};
