// The frame around every page: the menu, going from one page to the next, and the keys.

import { keepKey, onKeyWanted } from './api.js';
import { button, count, dialog, h, picture } from './dom.js';
import { atWork, isAbout, listen, refresh, state } from './state.js';

const PAGES = { '': () => import('./home.js'), q: () => import('./talk.js'), ask: () => import('./talk.js'), library: () => import('./library.js'), add: () => import('./add.js'), start: () => import('./start.js'), settings: () => import('./settings.js'), research: () => import('./research.js'), gaps: () => import('./gaps.js'), connect: () => import('./connect.js'), facts: () => import('./facts.js'), quality: () => import('./quality.js') };
const TITLES = { '': 'Ask', library: 'Library', add: 'Add documents', start: 'First start', settings: 'Settings', research: 'Research', gaps: 'Gaps', connect: 'Connections', facts: 'Facts', quality: 'Search quality' };
const MENU = [
  ['', '#/', 'Ask', '<path d="M4 5h16v11H11l-5 4v-4H4z"/>'],
  ['library', '#/library', 'Library', '<path d="M5 4h4v16H5zM11 4h4v16h-4zM17 5l3-1 2 15-3 1z"/>'],
  ['add', '#/add', 'Add documents', '<path d="M12 5v14M5 12h14"/>'],
  ['research', '#/research', 'Research', '<circle cx="11" cy="11" r="6"/><path d="M16 16l5 5M11 8v6M8 11h6"/>'],
  ['connect', '#/connect', 'Connections', '<circle cx="6" cy="12" r="3"/><circle cx="18" cy="6" r="3"/><circle cx="18" cy="18" r="3"/><path d="M8.7 10.7l6.6-3.4M8.7 13.3l6.6 3.4"/>'],
  ['settings', '#/settings', 'Settings', '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>'],
];
const page = document.getElementById('page');
let clean = null, going = 0;

// ── the menu ──
const items = h('ul', {}, MENU.map(([key, href, words, paths]) => h('li', {}, h('a', { href, 'data-key': key }, picture(paths), words))));
const WORDS = { facts: 'Collecting facts', tune: 'Trying the search' };
const busy = h('a', { class: 'busy', href: '#/add', hidden: true }), leaves = h('p', {}), fresh = h('div', { class: 'busy', hidden: true }), under = h('div', { class: 'under' }, busy, fresh, button('Keyboard shortcuts', () => keys(), 'btn bare keys-hint'), leaves);
document.getElementById('side').append(items, under);

const menu = () => {
  const work = atWork();
  busy.hidden = !work.length;
  if (work.length) {
    const job = work.find((each) => !isAbout(each)) ?? work[0], page = { facts: 'facts', tune: 'quality' }[job.kind], bar = h('progress', { class: 'bar', 'aria-label': 'How far it is' });
    busy.setAttribute('href', page ? `#/${page}/${encodeURIComponent(job.collection)}` : '#/add');
    if (job.of) { bar.max = job.of; bar.value = job.done; }
    busy.replaceChildren(h('span', {}, job.state === 'paused' ? 'Paused' : job.of ? `${WORDS[job.kind] ?? 'Reading'}, ${job.done} of ${job.of} done` : WORDS[job.kind] ?? 'Reading'), bar);
  }
  fresh.hidden = !state.waiting || /^#\/(settings|connect)/.test(location.hash);
  if (!fresh.hidden && !state.starting && fresh.dataset.waiting !== String(state.waiting)) {
    fresh.dataset.waiting = String(state.waiting);
    fresh.replaceChildren(h('span', {}, `${count(state.waiting, 'new setting')} not in use yet`), button('Use now', async () => { const { use } = await PAGES.settings(); delete fresh.dataset.waiting; await use(fresh); }, 'btn bare'));
  }
  leaves.textContent = state.leaves.length ? `${state.leaves.join('. ')}.` : `Your documents, questions and answers stay ${state.stays}.`;
};
listen(menu);

// ── going from page to page ──
async function go() {
  const mine = going += 1;
  const [key = '', ...rest] = location.hash.replace(/^#\/?/, '').split('/').map(decodeURIComponent);
  if (!state.ready && state.here && key === '' && !sessionStorage.getItem('later')) { sessionStorage.setItem('later', '1'); location.replace('#/start'); return; }
  const load = PAGES[key];
  if (!load) { location.replace('#/'); return; }
  clean?.();
  clean = null;
  document.querySelectorAll('dialog[open]').forEach((each) => each.close());
  menu();
  page.replaceChildren();
  document.title = TITLES[key] ? `${TITLES[key]} · ${state.name}` : state.name;
  for (const link of items.querySelectorAll('a')) { const here = link.dataset.key === ({ q: '', ask: '', gaps: 'library', facts: 'library', quality: 'library' }[key] ?? key); if (here) link.setAttribute('aria-current', 'page'); else link.removeAttribute('aria-current'); }
  const place = h('div', { class: 'page-inside' });
  page.append(place);
  try {
    const { show } = await load().catch((error) => { console.warn(error); throw Object.assign(new Error('The program behind this page doesn’t answer. It may have been stopped.'), { code: 'away' }); });
    const cleaner = await show(place, ...rest);
    if (mine !== going) { cleaner?.(); place.remove(); return; }
    clean = cleaner;
    if (key !== '' || !document.activeElement || document.activeElement === document.body) (place.querySelector('h1[tabindex]') ?? place.querySelector('main'))?.focus({ preventScroll: true });
    scrollTo(0, 0);
  } catch (error) {
    if (mine !== going) return;
    place.replaceChildren(trouble(error));
    if (error.code === 'away') wait();
  }
}

/** Go on by itself as soon as the program behind the pages answers again. */
function wait() { setTimeout(() => { if (state.starting) wait(); else if (page.querySelector('.trouble[role=alert], .starting')) begin(); }, state.starting ? 500 : 3000); }

function trouble(error) {
  if (!error.code) console.error(error);
  if (state.starting && error.code === 'away') return h('main', { class: 'main starting', id: 'main', tabIndex: -1 }, h('h1', { tabIndex: -1 }, `${state.name} starts again …`), h('p', { class: 'soft', role: 'status' }, 'That takes a few seconds. This page then goes on by itself.'));
  const again = button('Try again', () => begin(), 'btn go');
  return h('main', { class: 'main', id: 'main', tabIndex: -1 }, h('h1', { tabIndex: -1 }, error.code === 'away' ? `${state.name} isn’t running` : 'This page can’t be shown'), h('div', { class: 'card stack trouble', role: 'alert' }, h('p', {}, error.message),
    error.code === 'away' && h('p', {}, `Close this window and open ${state.name} again, or run `, h('code', {}, 'proofcrow start'), '. This page goes on by itself as soon as it answers.'), h('div', { class: 'row' }, again, h('a', { class: 'btn', href: '#/' }, 'First page'))));
}

// ── keys. Every one needs Ctrl or Alt, or is Escape, so that typing or speaking never sets one off ──
const SHORT = [
  ['Anywhere', [['Ask a new question', 'Ctrl', 'K'], ['Library', 'Alt', 'L'], ['Add documents', 'Alt', 'N'], ['Research', 'Alt', 'R'], ['Settings', 'Ctrl', ','], ['This list', 'Ctrl', '/']]],
  ['In an answer', [['Stop writing', 'Esc'], ['Next source', 'Alt', '↓'], ['Source before', 'Alt', '↑'], ['Copy with sources', 'Alt', 'C']]],
];
function keys() {
  const open = document.querySelector('dialog.keys');
  if (open) { open.close(); return; }
  const made = dialog('Keyboard shortcuts', [h('div', { class: 'columns' }, SHORT.map(([name, them]) => h('section', {}, h('h3', {}, name), h('dl', { class: 'rule' }, them.map(([words, ...press]) => h('div', { class: 'row between line' }, h('dt', {}, words), h('dd', {}, press.map((each) => [h('kbd', {}, each), ' '])))))))),
    h('p', { class: 'soft' }, 'Every one of them needs Ctrl or Alt, or is Escape, so typing or speaking never sets one off.'), h('div', {}, h('button', { type: 'button', class: 'btn', onclick: () => made.close() }, 'Close'))], { broad: true });
  made.classList.add('keys');
}
const ask = () => { if (location.hash === '#/' || !location.hash) document.getElementById('question')?.focus(); else location.hash = '#/'; };
addEventListener('keydown', (event) => {
  if (event.isComposing || event.repeat && event.key === 'Escape') return;
  const ctrl = (event.ctrlKey || event.metaKey) && !event.altKey, alt = event.altKey && !event.ctrlKey && !event.metaKey, letter = event.key.toLowerCase(), at = event.target;
  if (ctrl && letter === ',') { event.preventDefault(); location.hash = '#/settings'; return; }
  const covered = document.querySelector('dialog[open]');
  if (ctrl && (letter === '/' || event.code === 'Slash')) { event.preventDefault(); keys(); return; }
  if (covered) return;
  let work = null;
  if (ctrl && !event.shiftKey && letter === 'k') work = ask;
  else if (alt && event.code === 'KeyL') work = () => { location.hash = '#/library'; };
  else if (alt && event.code === 'KeyN') work = () => { location.hash = '#/add'; };
  else if (alt && event.code === 'KeyR') work = () => { location.hash = '#/research'; };
  else if (alt && event.code === 'KeyC') work = clean?.keys?.copy;
  else if (alt && letter === 'arrowdown' && at.tagName !== 'SELECT') work = () => clean?.keys?.step(1);
  else if (alt && letter === 'arrowup' && at.tagName !== 'SELECT') work = () => clean?.keys?.step(-1);
  else if (letter === 'escape' && !ctrl && !alt && !(at.type === 'search' && at.value)) work = clean?.keys?.stop;
  if (work && work() !== false) event.preventDefault();
});

// A file that misses the place for it must not replace the app
addEventListener('dragover', (event) => { if ([...event.dataTransfer?.types ?? []].includes('Files')) event.preventDefault(); });
addEventListener('drop', (event) => { if (event.dataTransfer?.files.length) event.preventDefault(); });

// ── the key, on another computer or phone ──
let asking = null;
onKeyWanted((wrong) => {
  asking ??= new Promise((done) => {
    const field = h('input', { type: 'password', id: 'key', autocomplete: 'current-password', required: true });
    const made = dialog(`${state.name} asks for its key`, h('form', { class: 'stack', onsubmit: (event) => { event.preventDefault(); keepKey(field.value.trim()); made.close(); } }, h('p', {}, wrong ? 'That key isn’t the right one.' : 'You are on another device than the one it runs on. The key is in the file data/api_key there. It is kept in this browser.'), h('label', { for: 'key' }, 'Key'), field, h('div', {}, h('button', { class: 'btn go' }, 'Go on'))),
      { closed: () => { asking = null; done(); } });
    field.focus();
  });
  return asking;
});

document.querySelector('.skip').addEventListener('click', (event) => { event.preventDefault(); document.getElementById('main')?.focus(); });

let begun = false; // a link that is followed before the first news is here is opened with it, and not twice
async function begin() {
  begun = false;
  try {
    await refresh();
    begun = true;
    document.body.dataset.name = state.name;
    await go();
    Object.values(PAGES).forEach((load) => load()); // so that every page opens at once, and also when the program has stopped
  } catch (error) {
    page.replaceChildren(trouble(error));
    if (error.code === 'away') wait();
  }
}
/** A phone that looked at the code on the screen comes with the key in its address. It is kept, and taken out of the address. */
function bringsKey() {
  const [, key] = /^#\/key\/([\w-]{20,200})$/.exec(location.hash) ?? [];
  if (!key) return;
  keepKey(key);
  history.replaceState(null, '', '#/');
}
addEventListener('hashchange', () => { bringsKey(); if (begun) go(); });
document.body.dataset.name = document.title;
bringsKey();
begin();
