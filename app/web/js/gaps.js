// What a collection doesn't cover: questions it had no answer to, topics it names and never explains, thin and old documents.

import { get, post, send } from './api.js';
import { button, count, h, say, when } from './dom.js';
import { lookInto } from './research.js';
import { collection, own, state } from './state.js';

export async function show(page, name = '') {
  const it = collection(name);
  if (!it) { location.replace('#/library'); return undefined; }
  const at = `collections/${encodeURIComponent(name)}/gaps`;
  let { found, unanswered } = await get(at), ended = false;
  const main = h('main', { class: 'main', id: 'main', tabIndex: -1 });
  page.append(main);
  const search = (words, about) => button('Find sources', () => lookInto(words), 'btn', { 'aria-label': `Find sources: ${about}` });
  const about = (one) => (one.document || one.words ? [one.words && h('span', {}, `“${one.words}” `), one.document] : '');
  const topic = (one) => h('li', { class: 'line row between top' }, h('div', { class: 'stack tight grow-wide' }, h('h3', {}, one.topic), one.hunch && h('p', {}, h('span', { class: 'tag' }, 'A hunch')), h('p', {}, own(one.why)),
    one.evidence.length ? h('details', {}, h('summary', {}, 'What shows it'), h('ul', { class: 'bare-list rule' }, one.evidence.map((each) => h('li', { class: 'line' }, h('p', {}, own(each.reason)), (each.where ?? []).slice(0, 3).map((place) => h('p', { class: 'soft' }, about(place))))))) : h('p', { class: 'soft' }, 'No document shows it. It is the model’s own idea.')), search(one.search || `${it.title} ${one.topic}`, one.topic));
  const section = (title, them, words = '') => (them.length ? h('section', { class: 'card stack' }, h('h2', {}, title), words && h('p', { class: 'soft' }, words), h('ul', { class: 'bare-list rule' }, them)) : '');

  function draw() {
    const go = button(found ? 'Look again' : 'Look for gaps', async () => {
      told.textContent = 'Your model reads what the documents name and don’t explain. That takes a while …';
      const news = await post(at);
      if (ended) return;
      ({ found, unanswered } = news);
      draw();
      say('Done.');
    }, found ? 'btn' : 'btn go'), told = h('p', { role: 'status', class: 'soft grow' }, found ? `Looked ${when(found.when)} at ${count(found.documents, 'document')}.` : 'Your model looks at what the documents name and never explain. That takes a while.');
    main.replaceChildren(...[h('nav', { 'aria-label': 'Back' }, h('a', { href: `#/library/${encodeURIComponent(name)}` }, `${it.title} in the library`)), h('h1', { tabIndex: -1 }, `What ${it.title} doesn’t cover yet`), h('div', { class: 'row' }, go, told),
      section(`Questions that ${state.name} couldn’t answer`, unanswered.map((each) => h('li', { class: 'row between' }, h('div', { class: 'grow-wide' }, h('h3', {}, each.question), h('p', { class: 'soft' }, `Asked ${each.times === 1 ? 'once' : each.times === 2 ? 'twice' : `${each.times} times`}, last ${when(each.last, false)}`)),
        h('div', { class: 'row tight' }, search(`${it.title}: ${each.question}`, each.question), button('Forget', async () => { ({ unanswered } = await send('DELETE', `${at}/questions?${new URLSearchParams({ question: each.question })}`)); draw(); }, 'btn bare', { 'aria-label': `Forget: ${each.question}` })))), 'They are kept on this computer only.'),
      found && section('Named and not explained', found.gaps.map(topic)),
      found && section('Thin', found.thin.map((each) => h('li', { class: 'row between' }, h('div', { class: 'grow-wide' }, h('h3', {}, each.document), h('p', { class: 'soft' }, `Only ${count(each.words, 'word')}, much less than the others`)), search(`${it.title}: ${each.document}`, each.document)))),
      found && section('Old', found.old.map((each) => h('li', { class: 'row between' }, h('div', { class: 'grow-wide' }, h('h3', {}, each.document), h('p', { class: 'soft' }, `From ${when(each.date, false)}`)), button('Look for a newer one', () => lookInto(`A newer version of “${each.document}”`), 'btn', { 'aria-label': `Look for a newer one: ${each.document}` })))),
      found?.clues.length ? h('details', { class: 'card' }, h('summary', {}, `${count(found.clues.length, 'more name')} without a document of ${found.clues.length === 1 ? 'its' : 'their'} own`), h('ul', { class: 'bare-list rule' }, found.clues.map(topic))) : '',
      found && ![...found.gaps, ...found.thin, ...found.old, ...unanswered].length ? h('p', { class: 'card' }, 'Nothing stands out. This collection explains what it names.') : ''].filter(Boolean));
  }
  draw();
  return () => { ended = true; };
}
