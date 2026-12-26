// The side beside an answer: what was found, and the words that prove a sentence.

import { count, h } from './dom.js';
import { blocks, findQuote, marked, PROOF, Shower } from './markdown.js';

export function whereIn(source) {
  const parts = [];
  if (source.place) parts.push(`Section “${source.place}”`);
  if (source.page) parts.push(`page ${source.page}`);
  if (source.second !== null && source.second !== undefined) parts.push(`at ${clock(source.second)}`);
  return parts.join(', ');
}

export const clock = (seconds) => {
  const s = Math.floor(seconds);
  return `${s >= 3600 ? `${Math.floor(s / 3600)}:${String(Math.floor(s / 60) % 60).padStart(2, '0')}` : Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
};

const kindOfLink = (source) => (source.second !== null && source.second !== undefined ? 'Open the video' : /\/documents\//.test(source.url || '') ? 'Open the file' : 'Open the page');

/** The passages of one source, with the words of a citation marked. */
export function passages(source, quotes = []) {
  const text = source.excerpt || '';
  const places = quotes.map((quote) => findQuote(text, quote)).filter(Boolean);
  const sheet = h('div', { class: 'card sheet' }, h('div', { class: 'answer' }, new Shower(null, { headings: 4 }).all(blocks(marked(text, places, PROOF)))));
  const missing = quotes.length > places.length && quotes.filter((quote) => !findQuote(text, quote));
  return [missing && missing.length ? h('p', {}, h('mark', {}, missing[0])) : null, sheet];
}

/**
 * Fill the side. `open` is the number of the source that is shown, `quote` the words that a mark stands for.
 */
export function fill(side, { sources, open, quote, busy, choose, close }) {
  const source = sources.find((each) => each.number === open);
  const others = sources.filter((each) => each !== source);
  side.classList.toggle('open', Boolean(source));
  side.setAttribute('aria-label', source ? `Source ${source.number}` : 'What was found');
  const list = (them) => h('ol', { class: 'card rule bare-list' }, them.map((each) => h('li', {}, h('button', { type: 'button', class: 'pick', onclick: () => choose(each.number) },
    h('b', {}, `${each.number}. ${each.title}`), h('span', { class: 'soft' }, whereIn(each) || count(each.passages || 1, 'passage'))))));
  if (!source) {
    side.replaceChildren(h('h2', {}, 'What was found'), h('p', { class: 'soft' }, busy ? 'You can read these while the answer is being written.' : 'These passages went to the model.'), list(others));
    return;
  }
  const head = h('div', { class: 'row between top' },
    h('div', { class: 'grow' }, h('h2', { tabIndex: -1 }, source.title), h('p', { class: 'soft' }, whereIn(source))),
    h('div', { class: 'row tight' }, source.url && h('a', { class: 'btn', href: source.url, target: '_blank', rel: 'noopener' }, kindOfLink(source)),
      h('button', { type: 'button', class: 'btn bare', onclick: close }, 'Close')));
  side.replaceChildren(head, ...passages(source, quote ? [quote] : []).filter(Boolean));
  if (others.length) side.append(h('details', {}, h('summary', {}, `${count(others.length, 'other source')} that Raven read`.replace('Raven', document.body.dataset.name)), list(others)));
  side.scrollTop = 0;
  const mark = side.querySelector('mark');
  if (mark) requestAnimationFrame(() => { const top = mark.getBoundingClientRect().top - side.getBoundingClientRect().top; if (top > side.clientHeight * .6) side.scrollTop = top - side.clientHeight * .3; });
}
