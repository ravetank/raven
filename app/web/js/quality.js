// How well the search finds things in a collection, and whether another way of searching does better.

import { get, post, send } from './api.js';
import { button, count, h, say, when } from './dom.js';
import { work } from './facts.js';
import { collection, learn, state, watch } from './state.js';

export async function show(page, name = '') {
  const it = collection(name);
  if (!it) { location.replace('#/library'); return undefined; }
  const at = `collections/${encodeURIComponent(name)}/quality`;
  let now = await get(at), running = null, problem = '';
  const main = h('main', { class: 'main', id: 'main', tabIndex: -1 });
  page.append(main);

  function verdict() {
    const { seen } = now;
    const gained = seen.other - seen.usual, words = now.tuned ? (seen.better ? `Another way finds more here, so ${state.name} uses it` : 'You chose the other way for this collection')
      : seen.same ? 'The usual way suits this collection best' : seen.better ? 'Another way finds more, and you went back to the usual one' : 'Nothing was clearly better, so the usual way stays';
    const line = (title, n, on) => h('div', { class: 'stack tight' }, h('div', { class: 'row between' }, h('span', {}, title, on && [' ', h('span', { class: 'tag' }, 'In use')]), h('b', {}, `${n} of ${seen.questions}`)), h('progress', { class: 'bar', max: seen.questions, value: n, 'aria-label': `${title}: ${n} of ${seen.questions}` }));
    return h('section', { class: 'card stack' }, h('h2', {}, words), h('p', {}, `${state.name} tried ${count(seen.ways, 'other way')} to search ${it.title}, on ${count(seen.questions, 'question')} that your model wrote from it. This is how often the right passage came first:`),
      line('The usual way', seen.usual, !now.tuned), !seen.same && line('The best other way', seen.other, now.tuned),
      !seen.same && !seen.better && h('p', {}, `${gained > 0 ? `${count(gained, 'question')} more out of ${seen.questions} is no clear gain: chance alone does that.` : 'That is no gain.'} ${state.name} only changes the search when the better way wins too often to be luck.`),
      h('p', { class: 'soft' }, `Among the passages that your model reads, the right one was there for ${seen.seen} of ${seen.questions}. Tried ${when(seen.on)}.`),
      now.old && h('p', { class: 'warned' }, 'You have changed the model that searches or the one that sorts since. Try it again to know how it does now.'),
      now.other && !now.old && (gained > 0 || now.tuned) && h('div', {}, button(now.tuned ? 'Go back to the usual way' : 'Use the other way all the same', async () => { now = await send('PUT', at, { key: '', first: !now.tuned }); draw(); say('Saved. It counts from the next question on.'); })));
  }

  function missed() {
    const them = now.seen.missed;
    if (!them.length) return '';
    const line = (each) => h('li', { class: 'line row between' }, h('div', { class: 'grow-wide' }, h('h3', {}, each.question), h('p', { class: 'soft' }, `${each.title}. ${each.place ? `The right passage came ${each.place === 2 ? 'second' : each.place === 3 ? 'third' : `at place ${each.place}`}.` : 'The right passage wasn’t among those that the model reads.'}`), h('p', {}, `The answer: “${each.words}”`)));
    return h('section', { class: 'card stack' }, h('h2', {}, `What the search had trouble with, ${them.length}`), h('p', { class: 'soft' }, 'The worst first. A question here can also be a poor one: your model wrote them.'),
      h('ul', { class: 'bare-list rule' }, them.slice(0, 5).map(line)), them.length > 5 && h('details', {}, h('summary', {}, `The other ${them.length - 5}`), h('ul', { class: 'bare-list rule' }, them.slice(5).map(line))));
  }

  function begin() {
    const others = now.rerankers.map((each) => h('input', { type: 'checkbox', value: each.name })), fresh = h('input', { type: 'checkbox' });
    const many = h('select', { id: 'how-many' }, [['60', '60, the quickest'], ['120', '120, usual'], ['240', '240, the surest']].map(([value, words]) => h('option', { value }, words)));
    many.value = '120';
    return h('section', { class: 'card stack' }, h('h2', {}, now.seen ? 'Try it again' : 'Try the search'),
      h('p', {}, now.seen ? 'Worth it after you added many documents, or changed a model.' : `Your model writes questions about ${it.title} whose answers it knows, and ${state.name} looks how often it finds them, and whether another way of searching finds more.`),
      h('div', { class: 'row bottom' }, h('div', { class: 'stack tight' }, h('label', { for: 'how-many' }, 'Questions'), many),
        button('Begin', async () => { problem = ''; const job = await post(at, { questions: Number(many.value), rerankers: others.filter((each) => each.checked).map((each) => each.value), new: fresh.checked }); learn({ jobs: [...state.jobs.filter((each) => each.id !== job.id), job] }); watch(); now = await get(at); draw(); }, 'btn go')),
      h('details', {}, h('summary', {}, 'More to try'), h('div', { class: 'shows' }, others.length > 0 && h('p', { class: 'soft' }, 'Other models that sort what was found. Each is downloaded once.'), others.map((each, n) => h('label', {}, each, `${now.rerankers[n].name}, about ${now.rerankers[n].size} GB`)), now.seen && h('label', {}, fresh, 'Write new questions, and don’t use those from the last time'))),
      h('p', { class: 'soft' }, 'With a graphics card this takes minutes. Without one it can take a night. It can be stopped, and the questions so far are used again.'));
  }

  function draw() {
    running?.end();
    running = now.job ? work(now.job, (job) => job.doing || 'Getting ready …', async (job) => { problem = job?.problem || ''; now = await get(at); draw(); say(problem ? 'It ended with a problem.' : job?.state === 'stopped' ? 'Stopped.' : 'Done.'); }) : null;
    main.replaceChildren(...[h('nav', { 'aria-label': 'Back' }, h('a', { href: `#/library/${encodeURIComponent(name)}` }, `${it.title} in the library`)), h('h1', { tabIndex: -1 }, `How well ${state.name} finds things in ${it.title}`),
      problem && h('p', { class: 'card trouble', role: 'alert' }, problem), running?.box, now.seen && verdict(), now.seen && missed(),
      now.seen && h('section', { class: 'card stack' }, h('h2', {}, 'What often helps more'), h('ul', {}, h('li', {}, h('a', { href: `#/gaps/${encodeURIComponent(name)}` }, 'Look for gaps'), ': a question fails most often because no document answers it.'), h('li', {}, h('a', { href: `#/library/${encodeURIComponent(name)}` }, 'Look at files that couldn’t be read'), ', above all scans.'), h('li', {}, h('a', { href: '#/settings/all/ANSWER' }, 'Try a larger model'), ' for the answers.'))),
      !running && begin()].filter(Boolean));
  }
  draw();
  return () => { running?.end(); };
}
