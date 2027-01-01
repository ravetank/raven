// The box that questions are typed in, with the choice of where to search.

import { count, h } from './dom.js';
import { state } from './state.js';

const PLACE = 'proofcrow-search-in';
export const lastPlace = () => { const kept = localStorage.getItem(PLACE); return kept === 'all' || state.collections.some((each) => each.name === kept) ? kept : state.collections[0]?.name ?? 'all'; };

export function placeChooser(now, changed = () => {}) {
  const made = h('select', { id: 'where', onchange: () => { localStorage.setItem(PLACE, made.value); changed(made.value); } });
  const fill = (chosen) => {
    made.replaceChildren(...state.collections.map((each) => h('option', { value: each.name }, `${each.title}, ${count(each.documents, 'document')}`)),
      state.collections.length === 1 ? '' : h('option', { value: 'all' }, 'All collections'));
    made.value = chosen;
    if (made.selectedIndex < 0) made.selectedIndex = 0;
  };
  fill(now);
  made.renew = () => fill(made.value);
  return made;
}

/** A box that sends with Enter, and starts a new line with Shift and Enter. */
export function askBox({ label, heading, placeholder = '', small = false, ask, extra }) {
  const field = h('textarea', { id: 'question', rows: small ? 1 : 2, placeholder, maxLength: 100000, required: true, enterkeyhint: 'send' });
  const send = () => { const words = field.value.trim(); if (words) ask(words); else field.focus(); };
  field.addEventListener('keydown', (event) => { if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); send(); } });
  const go = h('button', { class: 'btn go' }, 'Ask');
  const words = h('label', { for: 'question' }, label);
  const inside = small
    ? [words, h('div', { class: 'row keep' }, h('div', { class: 'grow' }, field), go)]
    : [heading ? h('h1', {}, words) : words, field, h('div', { class: 'row between' }, extra, h('div', { class: 'row' }, h('span', { class: 'soft small keys-hint' }, 'Enter sends, Shift+Enter starts a new line'), go))];
  const form = h('form', { class: `card stack ${small ? 'next' : 'ask-box'}`, onsubmit: (event) => { event.preventDefault(); send(); } }, inside);
  form.field = field;
  return form;
}

export const keepPlace = (name) => localStorage.setItem(PLACE, name);
