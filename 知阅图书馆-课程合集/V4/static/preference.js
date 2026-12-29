// Store only the user's explicit choice, never a credential or conversation.
const key = 'zhiyue.v4.provider';
export function saveMode(mode, profiles) {
  localStorage.setItem(key, JSON.stringify({mode, version:profiles[mode]?.version ?? null}));
  window.dispatchEvent(new Event('zhiyue-saved'));
  sessionStorage.removeItem('mode');
}
export function readMode(profiles) {
  const value = localStorage.getItem(key);
  if (!value) {
    const legacy = sessionStorage.getItem('mode');
    if (profiles[legacy]?.version) { saveMode(legacy, profiles); return legacy; }
    return 'local';
  }
  try {
    const {mode,version} = JSON.parse(value);
    if (version && profiles[mode]?.version === version) return mode;
  } catch { /* Ignore invalid preferences. */ }
  return 'local';
}
export function watchMode(update) {
  let known = localStorage.getItem(key);
  async function sync() {
    const value = localStorage.getItem(key);
    if (value === known) return;
    try {
      const response = await fetch('/api/start');
      if (!response.ok || value !== localStorage.getItem(key)) return;
      const {profiles} = await response.json();
      if (profiles && update(profiles, readMode(profiles)) !== false) known = value;
    } catch { /* Retry on return to the page. */ }
  }
  window.addEventListener('storage', e => { if (e.key === key || !e.key) sync(); });
  window.addEventListener('zhiyue-saved', () => { known = localStorage.getItem(key); });
  window.addEventListener('pageshow', sync);
  window.addEventListener('focus', sync);
  return sync;
}
