// The first page: ask, and go back to what you asked before.

import { get, send } from './api.js';
import { askBox, lastPlace, placeChooser } from './askbox.js';
import { askFor, button, complain, count, h, later, say, undoLine, when } from './dom.js';
import { begin } from './talk.js';
import { listen, state, titleOf } from './state.js';

const PAGE = 30;
const NOT_WHOLE = { failed: '. No answer yet', stopped: '. You stopped the answer', writing: '. Being answered now' };

export function show(page) {
  const place = placeChooser(lastPlace());
  const box = askBox({ label: 'Ask your documents', heading: true, placeholder: 'Ask as you would ask a person who has read everything', ask: (words) => begin(words, place.value),
    extra: h('div', { class: 'row' }, h('label', { for: 'where' }, 'Search in'), place) });
  const list = h('ul', { class: 'card rule' }), more = h('div'), undo = h('div'), found = h('p', { class: 'unseen', role: 'status' });
  const find = h('input', { type: 'search', 'aria-label': 'Find a question', placeholder: 'Find a question', oninput: later(() => fill()) });
  let shown = 0, latest = 0;

  async function fill(further = false) {
    const mine = latest += 1;
    try {
      const told = await get(`conversations?${new URLSearchParams({ find: find.value, limit: PAGE, skip: further ? shown : 0 })}`);
      if (mine !== latest) return;
      if (!further) { list.replaceChildren(); shown = 0; }
      shown += told.conversations.length;
      list.append(...told.conversations.map(line));
      if (!shown) list.append(h('li', { class: 'soft' }, h('p', {}, find.value ? 'No question of yours holds those words.' : state.remembers ? 'Your questions will stand here, so that you can go back to them.' : 'Questions aren’t kept, as you chose.')));
      more.replaceChildren(told.count > shown ? button(`Show more of the ${told.count.toLocaleString('en')}`, () => fill(true)) : '');
      if (find.value) found.textContent = `${count(told.count, 'question')} found`;
    } catch (error) { complain(error); }
  }

  function line(one) {
    const about = `${titleOf(one.collection)}, ${when(one.changed)}${one.turns > 1 ? `, ${count(one.turns - 1, 'follow-up')}` : ''}${NOT_WHOLE[one.state] ?? ''}`;
    const title = h('b', {}, one.title);
    const made = h('li', { class: 'row keep tight lines' },
      h('a', { class: 'pick grow', href: `#/q/${one.id}` }, title, h('span', { class: 'soft' }, about)),
      button('Rename', () => { askFor('Rename this question', 'Name', title.textContent, async (words) => { title.textContent = (await send('PATCH', `conversations/${one.id}`, { title: words })).title; }); }, 'btn bare', { 'aria-label': `Rename: ${one.title}` }),
      button('Remove', async () => {
        await send('DELETE', `conversations/${one.id}`);
        const next = made.nextElementSibling ?? made.previousElementSibling;
        made.remove();
        undo.replaceChildren(undoLine(`“${title.textContent}” is removed.`, async () => { await send('POST', `conversations/${one.id}/undo`); await fill(); say('It is back.'); }));
        (next?.querySelector('a') ?? find).focus();
      }, 'btn bare', { 'aria-label': `Remove: ${one.title}` }));
    return made;
  }

  const side = h('section', { class: 'half stack', 'aria-labelledby': 'home-collections' });
  const collections = () => {
    place.renew();
    const them = state.collections.slice(0, 6);
    side.replaceChildren(h('div', { class: 'row between' }, h('h2', { id: 'home-collections' }, 'Collections'), state.collections.length > 6 && h('a', { href: '#/library' }, `All ${state.collections.length}`)),
      them.length ? h('ul', { class: 'card rule' }, them.map((each) => h('li', {}, h('a', { class: 'pick', href: `#/library/${encodeURIComponent(each.name)}` }, h('b', {}, each.title), h('span', { class: 'soft' }, count(each.documents, 'document'))))))
        : h('p', { class: 'soft' }, 'None yet. A collection is a group of documents that you ask questions of together.'),
      h('a', { class: `btn ${them.length ? '' : 'go'}`, href: '#/add' }, 'Add documents'));
  };
  collections();
  page.append(h('main', { class: 'main', id: 'main', tabIndex: -1 }, box,
    h('div', { class: 'row top wide' },
      h('section', { class: 'most stack', 'aria-labelledby': 'home-questions' },
        h('div', { class: 'row between' }, h('h2', { id: 'home-questions' }, 'Your questions'), h('div', {}, find)), undo, list, more, found,
        h('p', { class: 'soft small' }, state.remembers ? 'Kept on this computer until you remove them. Settings can turn that off.' : '')),
      side)));
  fill();
  if (matchMedia('(min-width: 900px)').matches) box.field.focus();
  const news = () => { if (shown <= PAGE && !list.contains(document.activeElement)) fill(); }; // a question was noted, or has its answer now
  addEventListener('asked', news);
  const leave = listen(collections);
  return () => { leave(); removeEventListener('asked', news); };
}
