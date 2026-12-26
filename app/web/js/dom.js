// Small helpers for making the page. Everything a document or a model wrote goes in as text, never as HTML.

export function h(tag, about = {}, ...inside) {
  const made = document.createElement(tag);
  for (const [name, value] of Object.entries(about || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (name.startsWith('on')) made.addEventListener(name.slice(2), value);
    else if (name === 'class') made.className = value;
    else if (name in made && typeof value !== 'string' && !name.startsWith('aria')) made[name] = value;
    else if (name === 'value') made.value = value;
    else made.setAttribute(name, value === true ? '' : value);
  }
  made.append(...inside.flat(9).filter((each) => each !== null && each !== undefined && each !== false));
  return made;
}

export function picture(paths) {
  const text = `<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true">${paths}</svg>`;
  return document.importNode(new DOMParser().parseFromString(text, 'image/svg+xml').documentElement, true);
}

/** Say something to people who use a screen reader. */
export function say(words) {
  const place = document.getElementById('said');
  place.textContent = '';
  setTimeout(() => { place.textContent = words; }, 60);
}

/** A button that can't be pressed twice, and that shows what went wrong beside it. */
export function button(words, work, look = 'btn', about = {}) {
  const made = h('button', { type: 'button', class: look, ...about, onclick: async (event) => {
    if (made.disabled) return;
    const result = work(event);
    if (!(result instanceof Promise)) return;
    made.disabled = true;
    try { await result; } catch (error) { complain(error, made); } finally { made.disabled = false; }
  } }, words);
  return made;
}

/** Show a problem beside what was pressed. */
export function complain(error, beside) {
  if (error?.name === 'AbortError') return;
  if (!(error instanceof Error && 'code' in error)) console.error(error);
  const old = document.querySelector('.complaint');
  old?.remove();
  const row = beside?.closest('.row, form, dialog, .card, .main') ?? document.querySelector('.main');
  const made = h('div', { class: 'card trouble complaint row between', role: 'alert' }, h('p', { class: 'grow' }, error?.message || String(error)),
    h('button', { type: 'button', class: 'btn bare', onclick: () => made.remove() }, 'Close'));
  if (row?.matches('.row')) row.after(made); else row?.append(made);
}

/** A window over the page. It gives the focus back to where it was. */
export function dialog(title, inside, { broad = false, closed = () => {} } = {}) {
  const heading = h('h2', { id: `d${Math.random().toString(36).slice(2)}` }, title);
  const made = h('dialog', { class: broad ? 'broad' : '', 'aria-labelledby': heading.id }, h('div', { class: 'stack' }, heading, inside));
  made.addEventListener('close', () => { made.remove(); closed(); });
  made.addEventListener('click', (event) => { if (event.target === made) made.close(); });
  document.body.append(made);
  made.showModal();
  return made;
}

/** Ask for a line of words, such as a name. */
export function askFor(title, label, now, save, { hint = '', button: word = 'Save', kind = 'text' } = {}) {
  const field = h('input', { type: kind, id: 'asked-for', value: now, autocomplete: 'off', maxLength: 300 });
  const wrong = h('p', { class: 'warned', role: 'alert' });
  const send = h('button', { class: 'btn go' }, word);
  const form = h('form', { class: 'stack', onsubmit: async (event) => {
    event.preventDefault();
    send.disabled = true;
    try { await save(field.value.trim()); made.close(); } catch (error) { wrong.textContent = error.message; field.focus(); } finally { send.disabled = false; }
  } }, h('label', { for: 'asked-for' }, label), field, hint && h('p', { class: 'soft' }, hint), wrong,
  h('div', { class: 'row' }, send, h('button', { type: 'button', class: 'btn bare', onclick: () => made.close() }, 'Cancel')));
  const made = dialog(title, form);
  field.select();
  return made;
}

/** The line that says what was removed, with the way back. */
export function undoLine(words, undo) {
  const line = h('div', { class: 'row card between', role: 'status' }, h('p', { class: 'grow' }, words), button('Undo', async () => { await undo(); line.remove(); }, 'btn bare'));
  return line;
}

export const count = (n, one, many) => `${n.toLocaleString('en')} ${n === 1 ? one : many ?? `${one}s`}`;

const DAY = 86400000;

/** "today at 4:31 PM", "yesterday", "December 22" */
export function when(date, withTime = true) {
  if (!date) return '';
  const then = new Date(/^\d{4}-\d{2}-\d{2}$/.test(date) ? `${date}T00:00` : date), now = new Date(); // a day alone is a day here, not in Greenwich
  if (Number.isNaN(then.getTime())) return date;
  const days = Math.round((new Date(now).setHours(0, 0, 0, 0) - new Date(then).setHours(0, 0, 0, 0)) / DAY);
  if (days === 0) return withTime ? `today at ${then.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })}` : 'today';
  if (days === 1) return 'yesterday';
  return then.toLocaleDateString('en', { month: 'long', day: 'numeric', year: then.getFullYear() === now.getFullYear() ? undefined : 'numeric' });
}

export const capital = (words) => words.slice(0, 1).toUpperCase() + words.slice(1);

/** Wait until somebody has stopped typing. */
export function later(work, wait = 200) {
  let timer;
  return (...given) => { clearTimeout(timer); timer = setTimeout(() => work(...given), wait); };
}

export async function copy(words) {
  try { await navigator.clipboard.writeText(words); } catch {
    const field = h('textarea', { class: 'unseen', value: words });
    (document.querySelector('dialog[open]') ?? document.body).append(field);
    field.select();
    const worked = document.execCommand('copy');
    field.remove();
    if (!worked) throw Object.assign(new Error('The clipboard can’t be used here. Mark the words and copy them by hand.'), { code: 'no_clipboard' });
  }
}

export function saveAs(name, words) {
  const address = URL.createObjectURL(new Blob([words], { type: 'text/markdown;charset=utf-8' }));
  const link = h('a', { href: address, download: name });
  link.click();
  setTimeout(() => URL.revokeObjectURL(address), 60000);
}
