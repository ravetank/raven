// A question with its answer and what you asked after it.

import { get, post } from './api.js';
import { askBox, placeChooser } from './askbox.js';
import { button, capital, complain, copy, count, h, saveAs, say } from './dom.js';
import { blocks, marked, readable, Shower, WEAK } from './markdown.js';
import { fill, whereIn } from './proof.js';
import { Run, runOf } from './run.js';
import { state } from './state.js';

let handed = null; // a question that has just been asked, on its way to its own page

/** Ask something new, and show it. */
export function begin(question, collection) {
  handed = new Run(question, { collection });
  if (location.hash === '#/ask') dispatchEvent(new HashChangeEvent('hashchange')); else location.hash = '#/ask';
}

const DOING = { reading: 'Searching', searching: 'Looking again', writing: 'Writing the answer', checking: 'Checking each sentence against its source' };

/** Places in a text are counted in whole characters by the engine, and in halves of some by JavaScript. */
function placesOf(text, weak) {
  if (!weak.length || !/[\uD800-\uDFFF]/.test(text)) return weak.map((each) => [each.start, each.end]);
  const at = [0];
  for (const letter of text) at.push(at[at.length - 1] + letter.length);
  return weak.map((each) => [at[each.start], at[each.end]]);
}

export function asText(turn) {
  const used = turn.sources.filter((each) => each.cited);
  const line = (each) => `[${each.number}] ${[each.title, whereIn(each), each.document_url].filter(Boolean).join(', ')}`;
  return readable(turn.answer.trim()) + (used.length ? `\n\nSources:\n${used.map(line).join('\n')}` : '');
}

export async function show(page, key) {
  const run = handed ?? runOf(key);
  handed = null;
  if (!run && !key) { location.replace('#/'); return undefined; }
  let kept = { id: key ?? '', title: run?.turn.question ?? '', collection: run?.collection, turns: [] };
  if (key) kept = await get(`conversations/${key}`);
  if (run && run.turn.number) kept.turns = kept.turns.filter((turn) => turn.number !== run.turn.number);

  const talk = h('div', { class: 'stack talk' }), side = h('aside', { class: 'proof', hidden: true }), views = [];
  const place = placeChooser(kept.collection, (now) => { kept.collection = now; });
  const next = askBox({ label: 'Ask a follow-up', small: true, ask: (words) => { next.field.value = ''; follow(words); } });
  const main = h('main', { class: 'main', id: 'main', tabIndex: -1 },
    h('div', { class: 'row between' }, h('div', { class: 'row' }, h('a', { href: '#/' }, 'All questions'), h('label', { for: 'where' }, 'Search in'), place), h('a', { class: 'btn', href: '#/' }, 'New question')),
    talk, next);
  page.append(main, side);
  let shown = null; // which mark is open: { view, number, index }

  const choose = (view, number, index = null, focus = true) => {
    shown = number ? { view, number, index } : null;
    views.forEach((each) => each.press(shown));
    lay();
    if (focus && matchMedia('(max-width: 1100px)').matches) side.querySelector('h2')?.focus({ preventScroll: matchMedia('(max-width: 600px)').matches });
  };
  const lay = () => {
    const view = shown?.view ?? views[views.length - 1];
    const turn = view?.turn;
    side.hidden = !turn?.sources?.length;
    if (side.hidden) return;
    fill(side, { sources: turn.sources, open: shown?.number, citation: shown?.index === null ? null : turn.citations?.[shown?.index], busy: turn.state === 'writing',
      choose: (number) => choose(view, number), close: () => { const from = shown; choose(view, 0); from?.view.markAt(from.index)?.focus(); } });
  };

  function add(turn, going) {
    const view = new Turn(turn, { choose: (number, index) => choose(view, number, index), stop: () => going?.stop(), again: () => ask(turn.question, turn), wider: () => { place.value = 'all'; kept.collection = 'all'; follow(turn.question); }, key: () => kept.id });
    views.forEach((each) => each.settle());
    views.push(view);
    talk.append(view.place);
    return view;
  }

  function attach(going) {
    const view = add(going.turn, going);
    const heard = (what) => {
      if (what === 'begun' && going.kept) { kept.id = going.conversation; history.replaceState(null, '', `#/q/${kept.id}`); }
      view.hear(what);
      if (what === 'found') lay();
      if (what === 'over') {
        const first = view.turn.citations?.[0];
        if (first && !shown) choose(view, first.number, 0, false); else lay();
        next.hidden = false;
      }
    };
    stops.push(going.listen(heard));
    if (going.conversation && going.kept) { kept.id = going.conversation; history.replaceState(null, '', `#/q/${kept.id}`); }
    next.hidden = true;
    lay();
  }

  function ask(question, again = null) {
    const at = again ? views.findIndex((view) => view.turn === again) : views.length;
    for (const view of views.splice(at)) view.place.remove();
    shown = null;
    kept.turns = views.map((view) => view.turn);
    attach(new Run(question, { collection: place.value, conversation: kept.id, before: kept.turns, again: again?.number ?? 0 }));
    talk.lastElementChild.scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  }
  const follow = (question) => ask(question);

  const stops = [];
  kept.turns.forEach((turn) => add(turn));
  if (run) attach(run);
  else {
    const last = views[views.length - 1];
    const first = last?.turn.citations?.[0];
    if (first && matchMedia('(min-width: 1101px)').matches) choose(last, first.number, 0, false); else lay();
  }
  document.title = `${kept.title || 'Question'} · ${state.name}`;

  const keys = {
    stop: () => { const going = views[views.length - 1]; if (going?.turn.state === 'writing') { going.about.stop(); return true; } if (shown && matchMedia('(max-width: 600px)').matches) { choose(shown.view, 0); return true; } return false; },
    step: (by) => {
      const marks = views.flatMap((view) => view.marks().map((mark) => ({ view, mark })));
      if (!marks.length) return false;
      const now = marks.findIndex(({ view, mark }) => shown?.view === view && Number(mark.dataset.index) === shown?.index);
      const to = marks[now < 0 ? 0 : (now + by + marks.length) % marks.length];
      choose(to.view, Number(to.mark.dataset.number), Number(to.mark.dataset.index), false);
      to.mark.scrollIntoView({ block: 'nearest' });
      say(`Source ${to.mark.dataset.number}. ${side.querySelector('mark')?.textContent ?? ''}`);
      return true;
    },
    copy: () => { const view = shown?.view ?? views[views.length - 1]; if (!view?.turn.answer) return false; view.copy(); return true; },
  };
  const clean = () => stops.forEach((stop) => stop());
  clean.keys = keys;
  return clean;
}

/** One question with its answer. */
class Turn {
  constructor(turn, about) {
    Object.assign(this, { turn, about, blocks: [], made: [], counts: [0], waiting: false });
    this.done = h('ol', { class: 'stack soft tight bare-list', 'aria-label': 'What is done so far' });
    this.answer = h('div', { class: 'answer' });
    this.after = h('div', { class: 'stack' });
    this.place = h('section', { class: 'turn', 'aria-label': turn.question }, h('h1', { tabIndex: -1 }, turn.question), this.done, this.answer, this.after);
    this.last = true;
    this.draw();
    this.finish();
    if (turn.state === 'writing') this.clock = setInterval(() => this.progress(), 1000);
  }

  settle() { this.last = false; if (this.turn.state !== 'writing') this.finish(); }

  hear(what) {
    if (what === 'words') { if (!this.waiting) { this.waiting = true; requestAnimationFrame(() => { this.waiting = false; if (this.turn.state === 'writing') this.draw(); }); } if (this.turn.answer.length > 40) return; }
    if (what === 'over') { clearInterval(this.clock); this.blocks = []; this.made = []; this.counts = [0]; this.answer.replaceChildren(); this.draw(); }
    this.finish();
  }

  /** Write the answer down. What didn't change stays as it is, so that a marked word stays marked while the rest comes. */
  draw() {
    const { turn } = this;
    const weak = turn.check?.weak ?? [];
    const now = blocks(turn.nothing ? '' : marked(turn.answer, placesOf(turn.answer, weak), WEAK));
    let same = 0;
    const shapes = now.map((each) => JSON.stringify(each));
    while (same < shapes.length && shapes[same] === this.blocks[same]) same += 1;
    this.made.splice(same).forEach((each) => each.remove());
    this.counts.length = same + 1;
    const shower = new Shower((number, index) => this.mark(number, index), { headings: 2 });
    shower.marks = this.counts[same];
    for (const each of now.slice(same)) { const made = shower.block(each); this.made.push(made); this.counts.push(shower.marks); this.answer.append(made); }
    this.blocks = shapes;
    this.answer.querySelectorAll('.writing').forEach((each) => each.classList.remove('writing'));
    if (turn.state === 'writing' && turn.doing === 'writing') this.made[this.made.length - 1]?.classList.add('writing');
  }

  mark(number, index) {
    const source = this.turn.sources.find((each) => each.number === number);
    if (!source) return null;
    const quote = this.turn.citations?.[index]?.quote;
    return h('button', { type: 'button', class: 'cite', 'aria-label': `Source ${number}, ${source.title}`, title: quote ? `“${quote.length > 240 ? `${quote.slice(0, 240)}…` : quote}”` : source.title,
      'aria-pressed': 'false', 'data-number': String(number), 'data-index': String(index), onclick: () => this.about.choose(number, index) }, String(number));
  }

  marks() { return [...this.answer.querySelectorAll('.cite')]; }
  markAt(index) { return this.marks().find((each) => Number(each.dataset.index) === index); }

  press(shown) {
    for (const each of this.marks()) each.setAttribute('aria-pressed', String(shown?.view === this && shown.number === Number(each.dataset.number) && (shown.index === null || shown.index === Number(each.dataset.index))));
  }

  progress() {
    const { turn } = this;
    if (turn.state !== 'writing') { this.done.replaceChildren(); this.done.hidden = true; return; }
    const seconds = Math.round((Date.now() - turn.began) / 1000);
    const lines = [];
    if (turn.sources.length) lines.push(`Found ${count(turn.sources.reduce((sum, each) => sum + (each.passages || 1), 0), 'passage')} in ${count(new Set(turn.sources.map((each) => `${each.folder}/${each.file}`)).size, 'document')}`);
    if (turn.looked.length) lines.push(`Looked again for ${turn.looked.map((each) => `“${each}”`).join(', ')}`);
    const now = turn.doing === 'reading' && turn.sources.length ? 'Deciding whether that is enough' : DOING[turn.doing] ?? 'Working';
    this.done.hidden = false;
    this.done.replaceChildren(...lines.map((each) => h('li', {}, each)), h('li', {}, h('b', { class: 'now' }, now), seconds > 2 ? `, ${count(seconds, 'second')} so far` : ''));
  }

  finish() {
    const { turn, about } = this;
    this.progress();
    if (turn.state === 'writing') {
      if (!this.after.querySelector('.stop')) this.after.replaceChildren(h('div', { class: 'row' }, button('Stop', () => about.stop(), 'btn stop'), h('span', { class: 'soft' }, 'or press Escape. What is written stays.')));
      return;
    }
    const again = this.last && button('Ask again', () => about.again(), 'btn go');
    const parts = [];
    if (turn.state === 'stopped') parts.push(h('div', { class: 'card row between', role: 'status' }, h('p', { class: 'grow' }, h('b', {}, turn.answer ? 'You stopped this answer. ' : 'You stopped before the answer began. '), turn.answer && 'It isn’t whole, and it wasn’t checked.'), again));
    if (turn.state === 'failed') parts.push(this.failed(again));
    if (turn.nothing || (turn.state === 'whole' && !turn.citations?.length)) parts.push(...this.nothing());
    if (turn.state === 'whole' && !turn.nothing && turn.citations?.length) parts.push(this.checked());
    if (turn.answer && !turn.nothing) parts.push(h('div', { class: 'row', role: 'group', 'aria-label': 'This answer' }, button('Copy with sources', () => this.copy()), button('Save as a file', () => saveAs(`${turn.question.replace(/[\\/:*?"<>|\n]+/g, ' ').trim().slice(0, 80) || 'Answer'}.md`, `# ${turn.question}\n\n${asText(turn)}\n`)),
      turn.state === 'whole' && this.last && button('Ask again', () => about.again(), 'btn bare')));
    if (turn.steps?.length || turn.seconds) parts.push(this.how());
    this.after.replaceChildren(...parts.filter(Boolean));
  }

  failed(again) {
    const { problem = {}, sources } = this.turn;
    return h('div', { class: 'stack' }, h('div', { class: 'card stack trouble', role: 'alert' }, h('h2', {}, 'No answer could be written'), h('p', {}, problem.message ?? 'Something went wrong.'),
      sources?.length ? h('p', {}, 'The right passages were found first, and they are beside this. Your question is kept.') : h('p', {}, 'Your question is kept.'), h('div', { class: 'row' }, again)));
  }

  nothing() {
    const { turn, about } = this;
    const looked = turn.steps?.flatMap((step) => step.searches) ?? [];
    const near = (turn.sources ?? []).slice(0, 3);
    return [turn.nothing ? h('p', { class: 'lead' }, 'Your documents don’t say.') : h('p', {}, h('b', {}, 'No document stands behind this answer. '), 'The model named none.'),
      turn.nothing && h('p', {}, `${state.name} read the ${count(turn.sources?.length || 0, 'best source')} it found${looked.length ? `, and searched again for ${looked.map((each) => `“${each}”`).join(', ')}` : ''}. Nothing there answers this.`),
      near.length ? h('div', { class: 'card stack' }, h('h2', {}, 'The closest things they do say'), h('ul', { class: 'rule bare-list' }, near.map((each) => h('li', {}, h('button', { type: 'button', class: 'pick', onclick: () => about.choose(each.number, null) }, h('b', {}, each.title), h('span', { class: 'soft' }, whereIn(each))))))) : null,
      h('div', { class: 'row' }, h('a', { class: 'btn', href: '#/add' }, 'Add a document that might'), this.last && state.collections.length > 1 && document.getElementById('where')?.value !== 'all' && button('Search all collections', () => about.wider(), 'btn bare'))];
  }

  checked() {
    const { check, sources } = this.turn;
    if (!check || (!check.checked && !check.problem)) return null;
    if (check.problem) return h('p', { class: 'soft' }, `This answer couldn’t be checked: ${check.problem}`);
    if (!check.weak.length) return h('p', { class: 'row' }, h('span', { class: 'tag' }, check.checked === 1 ? 'The sentence is backed by your documents' : `${check.checked === 2 ? 'Both' : `All ${check.checked}`} sentences are backed by your documents`));
    return h('div', { class: 'card stack' }, h('h2', {}, `${check.checked - check.weak.length} of ${count(check.checked, 'sentence')} ${check.checked - check.weak.length === 1 ? 'is' : 'are'} backed by your documents`),
      check.weak.map((one) => h('div', { class: 'stack' }, h('p', {}, h('span', { class: 'weak' }, readable(one.sentence))), h('p', {}, `${capital(readable(one.why))}.`),
        h('div', { class: 'row' }, sources.some((each) => each.number === one.number) && button('See what the source says', () => this.about.choose(one.number, this.markFor(one))), button('Leave it out', () => this.leaveOut(one), 'btn bare')))));
  }

  /** The mark that stands in a weak sentence, so that its own proof opens. */
  markFor(weak) {
    const index = this.turn.citations.findIndex((each) => each.number === weak.number && weak.sentence.includes(each.sentence));
    return index < 0 ? null : index;
  }

  async leaveOut(weak) {
    const { turn } = this;
    const { answer, citations, check } = await post('leave-out', { answer: turn.answer, citations: turn.citations, check: turn.check, start: weak.start, end: weak.end, conversation: this.about.key(), number: turn.number });
    Object.assign(turn, { answer, citations, check });
    this.hear('over');
    this.about.choose(citations[0]?.number ?? 0, citations.length ? 0 : null);
    say('Left out.');
  }

  how() {
    const { turn } = this;
    const lines = [`Searched for your question and read ${count(turn.sources?.length ?? 0, 'source')}.`,
      ...(turn.steps ?? []).map((step) => `${capital(step.missing || 'Something was missing')}. Searched for ${step.searches.map((each) => `“${each}”`).join(', ')} and found ${count(step.found, 'new passage')}.`),
      turn.check?.checked ? `Read ${count(turn.check.checked, 'sentence')} again beside the sources.` : '', turn.seconds ? `That took ${turn.seconds < 60 ? `${turn.seconds} seconds` : `${Math.floor(turn.seconds / 60)} min ${Math.round(turn.seconds % 60)} s`}.` : ''];
    return h('details', {}, h('summary', {}, `How ${state.name} found this`), h('ol', { class: 'stack soft tight' }, lines.filter(Boolean).map((each) => h('li', {}, each))));
  }

  async copy() {
    try { await copy(asText(this.turn)); say('Copied with its sources.'); this.flash(); } catch (error) { complain(error, this.after); }
  }

  flash() {
    const pressed = [...this.after.querySelectorAll('button')].find((each) => each.textContent === 'Copy with sources');
    if (!pressed) return;
    pressed.textContent = 'Copied';
    setTimeout(() => { pressed.textContent = 'Copy with sources'; }, 1800);
  }
}
