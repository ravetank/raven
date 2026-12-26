// The facts in a collection: what its documents state, by subject, each with its version, its date and the words that say so.

import { get, post, send } from './api.js';
import { button, count, dialog, h, later, say, when } from './dom.js';
import { collection, isOver, learn, state, watch } from './state.js';

/** How far a piece of work on this collection is, with what can be done about it. It goes on by itself until it is over. */
export function work(job, words, over) {
  let ended = false, timer = 0;
  const told = h('p', { role: 'status' }), bar = h('progress', { class: 'bar', 'aria-label': 'How far it is' }), pause = button('Pause', () => act(now.state === 'paused' ? 'go' : 'pause'), 'btn');
  const box = h('section', { class: 'card stack' }, h('div', { class: 'row between' }, told, h('div', { class: 'row tight' }, pause, button('Stop', () => act('stop'), 'btn'))), bar, h('p', { class: 'soft' }, 'You can go on asking meanwhile, and close this page.'));
  let now = job;
  const act = async (what) => { now = await post(`jobs/${now.id}/${what}`); tell(); };
  function tell() {
    told.textContent = now.state === 'waiting' ? 'In line. It begins when the work before it is done.' : now.state === 'paused' ? 'Paused' : words(now);
    pause.textContent = now.state === 'paused' ? 'Carry on' : 'Pause';
    if (now.of) { bar.max = now.of; bar.value = now.done; } else bar.removeAttribute('value');
  }
  async function look() {
    try {
      const { jobs } = await get('jobs');
      const news = jobs.find((each) => each.id === job.id);
      if (ended) return;
      learn({ jobs });
      if (!news || isOver(news)) { over(news); return; }
      now = news;
      tell();
    } catch { /* it is tried again */ }
    if (!ended) timer = setTimeout(look, 1000);
  }
  tell();
  timer = setTimeout(look, 700);
  return { box, end: () => { ended = true; clearTimeout(timer); } };
}

export async function show(page, name = '') {
  const it = collection(name);
  if (!it) { location.replace('#/library'); return undefined; }
  const at = `collections/${encodeURIComponent(name)}/facts`;
  let now = await get(at), what = '', running = null, skip = 0, problem = '';
  const main = h('main', { class: 'main', id: 'main', tabIndex: -1 }), table = h('div', { class: 'stack' }), chosen = h('h2', { tabIndex: -1 }), subjects = h('div', { class: 'stack' });
  const find = h('input', { type: 'search', id: 'find-fact', autocomplete: 'off', placeholder: 'Find a fact', oninput: later(() => { what = ''; choose(); }) });
  page.append(main);

  function draw() {
    running?.end();
    running = now.job ? work(now.job, (job) => (job.of ? `Read ${job.done.toLocaleString('en')} of ${count(job.of, 'passage')}` : 'Getting ready …'), async (job) => { problem = job?.problem || ''; now = await get(at); draw(); say(problem ? 'It ended with a problem.' : job?.state === 'stopped' ? 'Stopped. What was read counts.' : 'Done.'); }) : null;
    const left = now.passages - now.read;
    main.replaceChildren(...[h('nav', { 'aria-label': 'Back' }, h('a', { href: `#/library/${encodeURIComponent(name)}` }, `${it.title} in the library`)),
      h('div', { class: 'stack' }, h('h1', { tabIndex: -1 }, `Facts in ${it.title}`), h('p', { class: 'soft' }, `Your model reads every passage once and keeps what it states, with the version and the date. ${state.name} then answers questions that no single passage holds, such as which of three is the fastest, and never takes an old version for a new one.`)),
      problem && h('p', { class: 'card trouble', role: 'alert' }, problem),
      running ? running.box : h('section', { class: 'card row between' }, h('div', { class: 'grow-wide' }, h('p', {}, h('b', {}, !now.passages ? 'Nothing to read yet.' : !left ? `Every passage is read, and ${count(now.count, 'fact')} were kept.` : now.read ? `${count(left, 'passage')} are new or not read yet.` : `${count(now.passages, 'passage')} to read, one request each.`)),
        h('p', { class: 'soft' }, now.to ? `${now.model} reads them, so all of ${it.title} goes to ${now.to}.` : `${now.model} reads them on your own computers.`, ' ', h('a', { href: '#/settings/all/FACTS' }, 'Choose another model'))),
      left > 0 && button(now.read ? 'Read the rest' : 'Collect the facts', async () => { problem = ''; const job = await post(at); learn({ jobs: [...state.jobs.filter((each) => each.id !== job.id), job] }); watch(); now = await get(at); draw(); }, 'btn go')),
      now.count > 0 && !now.used && h('p', { class: 'card' }, 'Answers don’t use facts at the moment, because “Connect facts” is off. ', h('a', { href: '#/settings/all/CONNECT_FACTS' }, 'Look at that setting')),
      now.count > 0 && h('div', { class: 'row top wide' }, h('section', { class: 'card stack half', 'aria-labelledby': 'facts-subjects' }, h('h2', { id: 'facts-subjects' }, 'Subjects'), h('label', { class: 'unseen', for: 'find-fact' }, 'Find a fact'), find, subjects), h('section', { class: 'most stack' }, chosen, table)),
      now.count > 0 && !running && h('div', {}, button('Forget these facts', () => {
        const made = dialog(`Forget the facts in ${it.title}?`, [h('p', {}, 'Your documents stay. To have the facts again, every passage has to be read again.'), h('div', { class: 'row' }, button('Forget them', async () => { now = await send('DELETE', at); what = ''; made.close(); draw(); say('Forgotten.'); }, 'btn go'), h('button', { type: 'button', class: 'btn', onclick: () => made.close() }, 'Keep them'))]);
      }, 'btn bare'))].filter(Boolean));
    if (now.count) { what ||= now.subjects[0]?.key ?? ''; list(); choose(); }
  }

  function list() {
    subjects.replaceChildren(h('ul', { class: 'bare-list choices' }, now.subjects.map((each) => h('li', {}, h('button', { type: 'button', 'aria-pressed': String(each.key === what && !find.value), 'data-key': each.key, onclick: () => { what = each.key; find.value = ''; choose(); chosen.focus(); } }, h('b', {}, each.what), h('span', { class: 'soft' }, `${count(each.about, 'thing')}${each.first ? ', at the top' : ''}`))))));
  }

  async function choose(further = false) {
    const words = find.value.trim();
    if (!words && !what) return;
    skip = further ? skip + 100 : 0;
    const told = await get(`${at}?${new URLSearchParams(words ? { find: words, skip } : { what, skip })}`), one = told.subjects.find((each) => each.key === what);
    chosen.textContent = words ? `${count(told.found, 'fact')} with “${words}”` : one?.what ?? what;
    const rows = told.facts.map((each) => h('tr', {}, h('th', { scope: 'row' }, each.about), words ? h('td', {}, each.what) : '', h('td', {}, each.value), h('td', {}, [each.version, each.date && when(each.date, false)].filter(Boolean).join(', ') || '–'),
      h('td', {}, h('details', {}, h('summary', {}, each.title), h('p', {}, h('mark', {}, `“${each.quote}”`))))));
    if (further) table.querySelector('tbody').append(...rows);
    else table.replaceChildren(rows.length ? h('div', { class: 'scroll', tabIndex: 0, role: 'region', 'aria-label': chosen.textContent }, h('table', {}, h('thead', {}, h('tr', {}, ['About', words && 'What', 'Value', 'Holds for', 'Said by'].filter(Boolean).map((each) => h('th', { scope: 'col' }, each)))), h('tbody', {}, rows))) : h('p', { class: 'card soft' }, 'No fact holds those words.'));
    table.querySelector('.more')?.remove();
    table.append(h('div', { class: 'more row' }, told.found > skip + 100 && button('Show more', () => choose(true)), !words && one && button(one.first ? 'No longer at the top' : 'Keep at the top', async () => { now = { ...await post(`${at}/first`, { key: what, first: !one.first }) }; list(); await choose(); say('Saved.'); }, 'btn bare')));
    list();
  }
  draw();
  return () => { running?.end(); };
}
