"use strict";
const shapes = {
  brand: '<path d="M2.8 5.7c3.8-.9 6.9.4 9.2 2.9 2.3-2.5 5.4-3.8 9.2-2.9v12.1c-3.5-.7-6.5.3-9.2 2.4-2.7-2.1-5.7-3.1-9.2-2.4z"/><path d="M12 8.7v11.4M6 3.2c2.6.2 4.6 1.2 6 3 1.4-1.8 3.4-2.8 6-3"/>',
  home: '<path d="m3 10 9-7 9 7v9.5a1.5 1.5 0 0 1-1.5 1.5H15v-7H9v7H4.5A1.5 1.5 0 0 1 3 19.5Z"/>',
  library: '<rect x="3" y="5" width="4" height="15" rx="1"/><rect x="8.5" y="4" width="4" height="16" rx="1"/><path d="m14 5 3.9-1 3.4 14.8-3.9.9z"/>',
  user: '<circle cx="12" cy="8" r="3.4"/><path d="M4.5 20c.6-4 3.2-6.3 7.5-6.3s6.9 2.3 7.5 6.3"/>',
  spark: '<path d="m12.7 3.2 2.1 6.4 6.1 2-6.1 2.1-2.1 6.6-2.1-6.6-6.2-2.1 6.2-2zM4.1 3.4v3.4M2.4 5.1h3.4"/>',
  book: '<path d="M3 5.5c3.9-1 6.9-.1 9 2.3 2.1-2.4 5.1-3.3 9-2.3v13c-3.7-.8-6.5 0-9 2-2.5-2-5.3-2.8-9-2zM12 7.8v12.5"/>',
  stack: '<path d="m3 7.5 9-4.5 9 4.5-9 4.5zM3 12l9 4.5 9-4.5M3 16.5 12 21l9-4.5"/>',
  review: '<path d="M3.7 10.4a8.2 8.2 0 1 1 .8 6.1M3.6 5.1v5.5h5.5M12 7.1v5l3.3 2"/>',
  calendar: '<rect x="3.5" y="5" width="17" height="15.5" rx="2"/><path d="M7.5 3v4M16.5 3v4M3.5 10h17"/>',
  arrow: '<path d="M4 12h15m-6.5-6.5L19 12l-6.5 6.5"/>',
  next: '<path d="m9 5 7 7-7 7"/>', back: '<path d="m14.5 5-7 7 7 7"/>',
  down: '<path d="m6 9 6 6 6-6"/>', close: '<path d="m6 6 12 12M18 6 6 18"/>',
  search: '<circle cx="10.7" cy="10.7" r="6.3"/><path d="m16 16 4.9 4.9"/>',
  edit: '<path d="m4 16-.8 4.7 4.7-.8L20 7.7 16.3 4zM14.7 5.7l3.7 3.7"/>',
  check: '<path d="m4.5 12 5 5 10-10"/>', badge: '<circle cx="12" cy="12" r="9"/><path d="m7.4 12.2 3.1 3.1 6.4-6.4"/>',
  flag: '<path d="M5 21V4c4.4-2.8 8.4 2.7 14 0v10c-5.6 2.7-9.6-2.8-14 0"/>',
  tune: '<path d="M3 7h6m4 0h8M3 17h10m4 0h4"/><circle cx="11" cy="7" r="2"/><circle cx="15" cy="17" r="2"/>',
  note: '<path d="M6 3.5h9l3 3v13a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1v-15a1 1 0 0 1 1-1zM8.5 10h7M8.5 14h5"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 6.8v5.4l3.6 2.1"/>',
  send: '<path d="m3 10.7 17.5-7.2-5.4 17-3.7-6.8zM11.4 13.7l9.1-10.2"/>',
  leaf: '<path d="M20 4c-7.4.1-14.7 1.8-14.7 9.2 0 3.5 2.1 5.6 5.5 5.6C18 18.8 19.8 11.4 20 4ZM4.3 20.2l10.8-10.8"/>',
};
function ico(name, size = 20) {
  return '<svg aria-hidden="true" width="'+size+'" height="'+size+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round">'+(shapes[name] || '')+'</svg>';
}
document.querySelectorAll('[data-icon]').forEach(el => { el.innerHTML = ico(el.dataset.icon); });
