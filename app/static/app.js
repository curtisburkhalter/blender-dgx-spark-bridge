const $ = (selector) => document.querySelector(selector);
let running = false;
let session = null;
let built = false;
let bannerTimer;

function note(text) {
  $('#banner').textContent = text;
  $('#banner').hidden = false;
  clearTimeout(bannerTimer);
  bannerTimer = setTimeout(() => { $('#banner').hidden = true; }, 10000);
}

function message(text, role = 'assistant') {
  const node = document.createElement('div');
  node.className = `message ${role}`;
  const label = document.createElement('span');
  label.className = 'speaker';
  label.textContent = role === 'user' ? 'YOU' : role === 'error' ? 'ACTION NEEDED' : 'STUDIO';
  const body = document.createElement('p');
  body.textContent = text;
  node.append(label, body);
  $('#messages').append(node);
  while ($('#messages').children.length > 60) $('#messages').firstElementChild.remove();
  $('#messages').scrollTop = $('#messages').scrollHeight;
}

function activity(text) {
  if ($('#activity .muted')) $('#activity').replaceChildren();
  const item = document.createElement('li');
  const time = document.createElement('time');
  time.textContent = new Date().toLocaleTimeString([], {hour12: false});
  item.append(time, document.createTextNode(text));
  $('#activity').append(item);
  while ($('#activity').children.length > 80) $('#activity').firstElementChild.remove();
  $('#activity').scrollTop = $('#activity').scrollHeight;
}

function setBusy(value) {
  running = value;
  document.querySelectorAll('button, textarea').forEach(el => { el.disabled = value; });
  $('#run-state').textContent = value ? 'Working · keep Blender open' : 'Ready when you are';
}

function handle(event) {
  if (event.type === 'session') session = event.session;
  if (event.type === 'activity') {
    $('#run-state').textContent = event.text;
    activity(event.text + (event.arguments ? '  ' + JSON.stringify(event.arguments) : ''));
  }
  if (event.type === 'tool_result') {
    activity(event.text);
    if (event.tool === 'build_demo_scene') {
      built = true;
      $('#reset').textContent = 'Reset scene';
      $('#render').hidden = true;
      $('#render-label').hidden = true;
      $('#empty').hidden = false;
      $('#empty h3').textContent = 'Your scene is ready.';
      $('#empty p').textContent = 'Render a preview, or describe a design change.';
      $('#empty button').textContent = 'Render preview ↗';
      $('#empty button').dataset.action = 'render_preview';
    }
    if (['set_material', 'set_camera', 'set_lighting'].includes(event.tool) && !$('#render').hidden)
      $('#render-label').textContent = 'PREVIOUS RENDER · EDITS PENDING';
    // Render metadata is plain tool output, never invented UI telemetry.
    const match = event.text.match(/(?:OPTIX|CUDA|CPU)[^'"\n}]*/);
    if (match) $('#device').textContent = match[0];
  }
  if (event.type === 'preview') {
    if (!['image/png', 'image/jpeg'].includes(event.mime)) return;
    $('#render').src = `data:${event.mime};base64,${event.data}`;
    $('#render').hidden = false;
    $('#empty').hidden = true;
    $('#render-label').hidden = false;
    $('#render-label').textContent = 'ACTUAL BLENDER RENDER';
  }
  if (event.type === 'done') message(event.text);
  if (event.type === 'error') { message(event.text, 'error'); activity('Action stopped: ' + event.text); }
}

async function run(url, body = {}) {
  if (running) return;
  setBusy(true);
  $('#banner').hidden = true;
  try {
    const response = await fetch(url, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Demo-Request': '1'}, body: JSON.stringify(body)});
    if (!response.ok) {
      const error = await response.json();
      throw new Error(typeof error.detail === 'string' ? error.detail : 'Request was rejected. Check the request and try again.');
    }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let finished = false;
    while (true) {
      const {value, done} = await reader.read();
      buffer += decoder.decode(value, {stream: !done});
      const lines = buffer.split('\n');
      buffer = lines.pop();
      for (const line of lines) {
        if (!line.trim()) continue;
        const event = JSON.parse(line);
        if (event.type === 'done' || event.type === 'error') finished = true;
        handle(event);
      }
      if (done) break;
    }
    if (!finished) throw new Error('Connection closed before completion. Check Blender before retrying; an edit may have completed.');
  } catch (error) {
    message(error.message || 'Connection interrupted. Check the Windows SSH launcher.', 'error');
  } finally {
    setBusy(false);
    updateStatus();
  }
}

async function updateStatus() {
  if (running) return;
  try {
    const response = await fetch('/api/status', {signal: AbortSignal.timeout(7000)});
    if (!response.ok) throw new Error('Status check failed');
    const state = await response.json();
    if (state.busy || running) return;
    for (const [key, prefix] of [['inference', 'ai'], ['blender', 'blender']]) {
      const info = state[key];
      $(`#${prefix}-dot`).className = `dot ${info.ok ? 'ok' : 'off'}`;
      $(`#${prefix}-status`).textContent = info.ok ? 'Connected' : info.message;
    }
    $('#vision-mode').textContent = state.vision ? 'Visual feedback enabled' : 'Text tools · previews shown to you';
    if (state.blender.ok && state.blender.scene.built) {
      built = true;
      $('#reset').textContent = 'Reset scene';
      $('#device').textContent = state.blender.scene.device;
    }
  } catch (_) {
    for (const prefix of ['ai', 'blender']) $(`#${prefix}-dot`).className = 'dot off';
    $('#ai-status').textContent = 'UI connection interrupted; check SSH launcher.';
    $('#blender-status').textContent = 'Status unavailable';
  }
}

document.querySelectorAll('[data-action]').forEach(button => button.addEventListener('click', () => {
  const action = button.dataset.action;
  if (action === 'build_demo_scene' && built && !window.confirm('Reset the synthetic demo scene and discard its current edits? Saved files are kept.')) return;
  run('/api/action/' + action);
}));
document.querySelectorAll('[data-prompt]').forEach(button => button.addEventListener('click', () => {
  $('#prompt').value = button.dataset.prompt;
  $('#prompt').focus();
}));
$('#chat-form').addEventListener('submit', event => {
  event.preventDefault();
  const prompt = $('#prompt').value.trim();
  if (!prompt || running) return;
  message(prompt, 'user');
  $('#prompt').value = '';
  run('/api/chat', {message: prompt, session});
});
$('#prompt').addEventListener('keydown', event => {
  if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); $('#chat-form').requestSubmit(); }
});
$('#new-chat').addEventListener('click', () => {
  session = null;
  $('#messages').replaceChildren();
  message('New conversation. Your Blender scene is unchanged.');
});
$('#check-tools').addEventListener('click', async () => {
  if (running) return;
  setBusy(true);
  activity('Checking real model tool calling. This uses local inference and makes no scene edit.');
  try {
    const response = await fetch('/api/check/tools', {method: 'POST', headers: {'X-Demo-Request': '1'}});
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail);
    activity(result.message);
    note(result.message);
  } catch (error) { note(error.message); }
  finally { setBusy(false); updateStatus(); }
});
updateStatus();
setInterval(updateStatus, 12000);
