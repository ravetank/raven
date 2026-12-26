// The collections and their documents.

import { get, post, send } from './api.js';
import { askFor, button, complain, count, h, later, say, undoLine, when } from './dom.js';
import { keepPlace } from './askbox.js';
import { learn, listen, refresh, state, watch } from './state.js';

const PAGE = 50;
const STATES = { ready: 'Ready', waiting: 'Not searchable yet', changed: 'Changed since', gone: 'File is gone', doubtful: 'Hard to read', failed: 'Couldn’t be read' };

export async function show(page, wanted) {
  await refresh();
  if (!state.collections.length) return empty(page);

  let name = state.collections.some((each) => each.name === wanted) ? wanted : state.collections[0].name;
  let skip = 0, latest = 0;
  const chosen = new Map();
  const now = () => state.collections.find((each) => each.name === name);
  const undo = h('div');

  // ── the list of collections ──
  const findOne = h('input', { type: 'search', 'aria-label': 'Find a collection', placeholder: 'Find a collection', oninput: () => names() });
  const list = h('ul', { class: 'choices' }), sum = h('p', { class: 'soft small' });
  const names = () => {
    const words = findOne.value.trim().toLowerCase();
    const them = state.collections.filter((each) => `${each.title} ${each.about}`.toLowerCase().includes(words));
    const focused = document.activeElement?.closest?.('.choices button')?.dataset.name;
    list.replaceChildren(...them.map((each) => h('li', {}, h('button', { type: 'button', 'data-name': each.name, 'aria-pressed': String(each.name === name), title: each.title, onclick: () => pick(each.name) },
      h('b', { class: 'cut' }, each.title), h('span', { class: 'soft small' }, `${count(each.documents, 'document')}${each.used ? `, used ${when(each.used, false)}` : ''}`)))));
    if (focused) list.querySelector(`[data-name="${CSS.escape(focused)}"]`)?.focus();
    sum.textContent = words ? `${them.length} of ${count(state.collections.length, 'collection')}` : `${count(state.collections.length, 'collection')}, the last used first`;
    findOne.hidden = state.collections.length < 8;
  };
  const pick = (other) => { name = other; skip = 0; chosen.clear(); find.value = ''; which.value = ''; history.replaceState(null, '', `#/library/${encodeURIComponent(name)}`); undo.replaceChildren(); names(); head(); fill(); };

  // ── one collection ──
  const top = h('div', { class: 'stack' });
  const updating = h('span');
  const head = () => {
    const one = now();
    if (!one) return;
    top.replaceChildren(h('div', { class: 'row between top' }, h('div', { class: 'title-side' }, h('h2', { class: 'lead', id: 'one-title' }, one.title), h('p', { class: 'soft' }, one.about || count(one.documents, 'document'))),
      h('div', { class: 'row tight' }, h('a', { class: 'btn go', href: '#/', onclick: () => keepPlace(name) }, 'Ask it'), h('a', { class: 'btn', href: `#/add/${encodeURIComponent(name)}` }, 'Add to it'), updating,
        h('a', { class: 'btn bare', href: `#/gaps/${encodeURIComponent(name)}` }, 'What’s missing'), h('a', { class: 'btn bare', href: `#/facts/${encodeURIComponent(name)}` }, 'Facts'), h('a', { class: 'btn bare', href: `#/quality/${encodeURIComponent(name)}` }, 'Search quality'), button('Rename', () => describe(), 'btn bare'), button('Remove', () => drop(), 'btn bare'))));
  };
  const describe = () => {
    const one = now();
    askFor('Rename this collection', 'Name', one.title, async (title) => { learn(await send('PATCH', `collections/${encodeURIComponent(name)}`, { title })); names(); head(); say('Renamed.'); }, { hint: `Chat apps go on knowing it as ${one.name}.` });
  };
  const drop = async () => {
    const { title } = now(), gone = name;
    learn(await send('DELETE', `collections/${encodeURIComponent(gone)}`));
    const line = undoLine(`${title} is removed. Your own files are untouched. You can bring it back until tomorrow.`, async () => { learn(await post(`collections/${encodeURIComponent(gone)}/undo`)); if (location.hash.startsWith('#/library')) { page.replaceChildren(); clean(); clean = await show(page, gone); } say(`${title} is back.`); });
    if (!state.collections.length) { page.replaceChildren(); empty(page, line); return; }
    pick(state.collections[0].name);
    undo.replaceChildren(line);
    line.querySelector('button').focus();
  };

  // ── its documents ──
  const find = h('input', { type: 'search', 'aria-label': 'Find a document', placeholder: 'Find a document', oninput: later(() => { skip = 0; fill(); }) });
  const which = h('select', { 'aria-label': 'Show', onchange: () => { skip = 0; fill(); } }, h('option', { value: '' }, 'All states'), h('option', { value: 'trouble' }, 'With a problem'), ['failed', 'doubtful', 'changed', 'gone'].map((each) => h('option', { value: each }, STATES[each])));
  const order = h('select', { 'aria-label': 'Order', onchange: () => { skip = 0; fill(); } }, [['newest', 'Newest first'], ['oldest', 'Oldest first'], ['name', 'By name'], ['largest', 'Largest first']].map(([value, words]) => h('option', { value }, words)));
  const body = h('tbody'), all = h('input', { type: 'checkbox', 'aria-label': 'Choose every document on this page', onchange: () => { for (const box of body.querySelectorAll('input[type=checkbox]:not(:disabled)')) if (box.checked !== all.checked) box.click(); } });
  const table = h('div', { class: 'scroll' }, h('table', { class: 'papers', 'aria-labelledby': 'one-title' }, h('thead', {}, h('tr', {}, h('th', { scope: 'col' }, h('span', { class: 'row keep' }, all, 'Document')), h('th', { scope: 'col' }, 'Kind'), h('th', { scope: 'col' }, 'Added'), h('th', { scope: 'col' }, 'State'))), body));
  const none = h('p', { class: 'card soft' }), foot = h('div', { class: 'row between' }), picked = h('div', { class: 'row card between', hidden: true });

  async function fill() {
    const mine = latest += 1, from = name;
    let told;
    try { told = await get(`collections/${encodeURIComponent(from)}/documents?${new URLSearchParams({ find: find.value, state: which.value, order: order.value, skip, limit: PAGE })}`); } catch (error) { complain(error, top); return; }
    if (mine !== latest) return;
    if (!told.documents.length && skip) { skip = Math.max(0, skip - PAGE); fill(); return; }
    body.replaceChildren(...told.documents.map(line));
    all.checked = false;
    table.hidden = !told.documents.length;
    none.hidden = Boolean(told.documents.length);
    none.textContent = told.all ? 'No document fits that.' : 'This collection is empty.';
    const last = skip + told.documents.length;
    foot.replaceChildren(h('p', { class: 'soft', role: 'status' }, told.count ? `${(skip + 1).toLocaleString('en')} to ${last.toLocaleString('en')} of ${told.count.toLocaleString('en')}${told.count < told.all ? ` that fit, ${told.all.toLocaleString('en')} in all` : ''}` : ''),
      told.count > PAGE ? h('div', { class: 'row' }, step('Before', -PAGE, !skip), step(`Next ${PAGE}`, PAGE, last >= told.count)) : '');
    updating.replaceChildren(told.can_update ? button('Look for changes', async () => { learn({ jobs: [...state.jobs, ...(await post(`collections/${encodeURIComponent(name)}/update`)).jobs] }); watch(); location.hash = '#/add'; }, 'btn bare') : '');
    selection();
  }
  const step = (words, by, off) => { const made = button(words, async () => { skip += by; await fill(); document.getElementById('one-title')?.scrollIntoView({ block: 'nearest' }); }); made.disabled = off; return made; };

  function line(one) {
    const key = `${one.folder}/${one.file}`;
    const box = one.file ? h('input', { type: 'checkbox', 'aria-label': `Choose ${one.title}`, checked: chosen.has(key), onchange: () => { if (box.checked) chosen.set(key, one); else chosen.delete(key); selection(); } }) : null;
    const address = one.file && `/documents/${[one.folder, ...one.file.split('/')].map(encodeURIComponent).join('/')}`;
    return h('tr', {}, h('th', { scope: 'row' }, h('span', { class: 'row keep top' }, box, address ? h('a', { href: address, target: '_blank', rel: 'noopener', title: one.place }, one.title) : h('span', { title: one.place }, one.title))),
      h('td', {}, one.pages > 1 ? `${one.kind}, ${one.pages} pages` : one.kind), h('td', {}, one.added ? cap(when(one.added, false)) : ''),
      h('td', {}, one.state === 'ready' ? 'Ready' : h('span', { class: one.state === 'waiting' ? 'soft' : 'warned' }, one.note || STATES[one.state]), one.state === 'failed' && h('div', {}, button('Try again', async () => { const { jobs } = await post(`collections/${encodeURIComponent(name)}/update`); learn({ jobs: [...state.jobs, ...jobs] }); watch(); location.hash = '#/add'; }, 'btn bare', { 'aria-label': `Try again: ${one.title}` }))));
  }

  function selection() {
    picked.hidden = !chosen.size;
    if (!chosen.size) return;
    picked.replaceChildren(h('p', { class: 'grow', role: 'status' }, `${count(chosen.size, 'document')} chosen`), button('Choose none', () => { chosen.clear(); fill(); }, 'btn bare'), button(`Remove ${count(chosen.size, 'document')}`, dropChosen));
  }

  async function dropChosen() {
    const keys = [], them = [...chosen.values()];
    let trouble = null;
    for (const one of them) {
      try { keys.push((await post(`collections/${encodeURIComponent(name)}/documents/remove`, { folder: one.folder, file: one.file })).undo); chosen.delete(`${one.folder}/${one.file}`); } catch (error) { trouble = error; break; }
    }
    if (keys.length) {
      const line = undoLine(`${keys.length === 1 ? `“${them[0].title}” is` : `${keys.length} documents are`} removed. Your own files are untouched.`, async () => { for (const key of keys) await post(`documents/undo/${key}`); await refresh(); names(); head(); await fill(); say('Back again.'); });
      undo.replaceChildren(line);
    }
    await refresh(); names(); head(); await fill();
    if (trouble) complain(trouble, top); else undo.querySelector('button')?.focus();
  }

  names(); head();
  page.append(h('main', { class: 'main', id: 'main', tabIndex: -1 }, h('div', { class: 'row between' }, h('h1', { tabIndex: -1 }, 'Library'), h('div', { class: 'row' }, h('a', { class: 'btn go', href: '#/add' }, 'Add documents'))),
    h('div', { class: 'row top wide' }, h('section', { class: 'half stack', 'aria-label': 'Collections' }, findOne, list, sum),
      h('section', { class: 'most stack papers-side', 'aria-label': 'Documents' }, undo, top, h('div', { class: 'row' }, h('div', { class: 'find-side' }, find), which, order), picked, table, none, foot))));
  fill();
  let before = JSON.stringify(state.collections);
  let clean = listen(() => { const after = JSON.stringify(state.collections); if (after === before) return; before = after; names(); head(); if (now()) fill(); });
  return () => clean();
}

const cap = (words) => words.slice(0, 1).toUpperCase() + words.slice(1);

function empty(page, line = null) {
  page.append(h('main', { class: 'main', id: 'main', tabIndex: -1 }, h('h1', { tabIndex: -1 }, 'Library'), line,
    h('div', { class: 'card stack welcome-card' }, h('h2', {}, 'Nothing here yet'), h('p', {}, 'A collection is a group of documents that you ask questions of together, such as everything about one machine or one project.'),
      h('div', { class: 'row' }, h('a', { class: 'btn go', href: '#/add' }, 'Add your first documents'), button('Try it with example documents', async () => { const job = await post('examples'); learn({ jobs: [...state.jobs, job] }); watch(); location.hash = '#/add'; }, 'btn bare')),
      h('p', { class: 'soft' }, `Your own files stay where they are. ${state.name} reads them and keeps its own copy of the text.`))));
  return () => {};
}
