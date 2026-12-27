'use strict';
const $ = id => document.getElementById(id);
const csrf = document.querySelector('meta[name="csrf-token"]').content;
let lastState = null;
let hasStartedCheck = false;
let requestPending = false;
let lastAutoCheck = Date.now();
let manualBrowser = false;
let connectionLost = false;

async function api(path, body) {
  const response = await fetch(path, {
    method: body === undefined ? 'GET' : 'POST', credentials: 'same-origin',
    headers: body === undefined ? {} : {'Content-Type': 'application/json', 'X-CSRF-Token': csrf},
    body: body === undefined ? undefined : JSON.stringify(body)
  });
  if (response.status === 401) { window.location.assign('/login'); throw new Error('Sign in again.'); }
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || 'Request failed.');
  return data;
}

function showError(message) {
  $('app-error').textContent = message;
  $('app-error').hidden = !message;
}

function renderComponent(key, item) {
  const phases = {unknown: 'Unknown', reading: 'Checking…', updating: 'Updating…',
    submitted: 'Applying…', error: 'Unverified'};
  const known = typeof item.enabled === 'boolean' && !['error', 'updating', 'submitted', 'reading'].includes(item.phase);
  const badge = $(key + '-state');
  badge.textContent = known ? (item.enabled ? 'ON' : 'OFF') : (phases[item.phase] || 'Unknown');
  badge.className = 'badge ' + (known ? (item.enabled ? 'on' : 'off') : (item.phase === 'error' ? 'error' : 'unknown' === item.phase ? 'unknown' : 'pending'));
  const time = item.checked_at ? new Date(item.checked_at).toLocaleTimeString([], {hour:'2-digit', minute:'2-digit', second:'2-digit'}) : null;
  $(key + '-detail').textContent = known
    ? (item.phase === 'simulated' ? 'Simulated status' : item.phase === 'verified' ? 'Saved setting verified' : 'Saved setting read') + ' · ' + time
    : item.phase === 'error' ? 'Could not confirm. Check Nebula login or setup.'
    : item.phase === 'submitted' ? 'Waiting to reload the saved setting…'
    : ['reading','updating'].includes(item.phase) ? 'Reading Nebula…' : 'No saved status has been read.';
  return known ? item.enabled : null;
}

function render(data) {
  lastState = data;
  const config = data.configuration;
  const job = data.job;
  const busy = requestPending || Boolean(job && ['queued','running'].includes(job.state));
  const guest = renderComponent('guest', data.components.guest);
  const ethernet = renderComponent('ethernet', data.components.ethernet);
  const allOn = guest === true && ethernet === true;
  const allOff = guest === false && ethernet === false;
  const mixed = guest !== null && ethernet !== null && guest !== ethernet;
  $('overall').textContent = busy ? 'Working…' : allOn ? 'Both ON' : allOff ? 'Both OFF' : mixed ? 'Mixed settings' : 'Not verified';
  $('overall').className = 'badge ' + (busy ? 'pending' : allOn ? 'on' : allOff ? 'off' : 'unknown');
  for (const action of ['off', 'on']) {
    const selected = action === 'on' ? allOn : allOff;
    $(action).setAttribute('aria-pressed', String(selected && !busy));
    $(action).disabled = busy || !config.configured || selected;
  }
  $('check').disabled = busy || !config.configured;
  $('login').disabled = busy;
  $('setup').disabled = busy;
  $('ap-label').textContent = (config.ap_name || 'Garage') + ' · LAN1 output';
  $('setup-state').textContent = config.configured ? 'Configured' : 'Setup required';
  if (!config.configured && !hasStartedCheck) $('setup-panel').open = true;
  if (data.configuration_error) showError(data.configuration_error);
  if (job) {
    $('job-panel').hidden = false;
    $('job-title').textContent = ({off:'Kids OFF',on:'Kids ON',check:'Status check',login:'Nebula sign-in',setup:'Guided setup'})[job.action] || 'Activity';
    $('job-state').textContent = job.state;
    $('job-state').className = 'badge ' + job.state;
    $('job-message').textContent = job.message;
    $('continue').hidden = !job.awaiting_continue;
    $('cancel').hidden = !['queued','running'].includes(job.state);
    if (['off','on','check'].includes(job.action) && job.state === 'succeeded') manualBrowser = false;
  }
}

async function start(action, settings) {
  if (requestPending) return;
  requestPending = true;
  if (lastState) render(lastState);
  showError('');
  if (['login','setup'].includes(action)) manualBrowser = true;
  try {
    await api('/api/jobs', {action, ...(settings ? {settings} : {})});
    lastAutoCheck = Date.now();
  } catch (error) { showError(error.message); }
  finally { requestPending = false; await refresh(); }
}

async function refresh() {
  try {
    const data = await api('/api/status');
    if (connectionLost) { showError(''); connectionLost = false; }
    render(data);
    const busy = data.job && ['queued','running'].includes(data.job.state);
    if (!hasStartedCheck && data.configuration.configured) {
      hasStartedCheck = true;
      if (!busy) await start('check');
    }
    if ($('auto-refresh').checked && !busy && !manualBrowser && !requestPending && data.configuration.configured && Date.now() - lastAutoCheck >= 60000) {
      await start('check');
    }
  } catch (error) {
    connectionLost = true;
    showError('Cannot refresh status: ' + error.message + ' Displayed values may be stale.');
    // Prevent stale values from looking like a successful, current ON/OFF state.
    for (const key of ['guest','ethernet']) {
      $(key + '-state').textContent = 'Stale';
      $(key + '-state').className = 'badge unknown';
    }
    for (const key of ['off','on','check']) {
      $(key).disabled = true;
      if (key !== 'check') $(key).setAttribute('aria-pressed', 'false');
    }
    $('overall').textContent = 'Connection lost';
    $('overall').className = 'badge error';
  }
}

for (const action of ['off','on','check','login']) $(action).addEventListener('click', () => start(action));
$('setup-form').addEventListener('submit', event => {
  event.preventDefault();
  start('setup', {organization:$('organization').value.trim(), site:$('site').value.trim(),
    ap_name:$('ap-name').value.trim(), asus_guest_disabled:$('asus-disabled').checked});
});
for (const signal of ['continue','cancel']) $(signal).addEventListener('click', async () => {
  if (!lastState?.job) return;
  try { await api('/api/jobs/' + lastState.job.id + '/' + signal, {}); await refresh(); }
  catch(error) { showError(error.message); }
});
// A completion-driven poll avoids overlapping status requests on slow connections.
async function poll() { await refresh(); setTimeout(poll, 1200); }
poll();
