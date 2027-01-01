// The side beside an answer: what was found, and the source itself with the words that prove a sentence.

import { get, reach } from './api.js';
import { button, count, h, say } from './dom.js';
import { blocks, Shower } from './markdown.js';

const SHADE = 'proofcrow-pages-as-printed', LARGER = [1, 1.35, 1.8, 2.4];

export function whereIn(source) {
  const parts = [];
  if (source.place && !/^(page )?[\d:]+$/.test(source.place)) parts.push(`Section “${source.place}”`);
  if (source.page) parts.push(`page ${source.page}`);
  if (timed(source)) parts.push(`at ${clock(source.second)}`);
  return parts.join(', ');
}

const timed = (source) => source.second !== null && source.second !== undefined;

export const clock = (seconds) => {
  const s = Math.floor(seconds);
  return `${s >= 3600 ? `${Math.floor(s / 3600)}:${String(Math.floor(s / 60) % 60).padStart(2, '0')}` : Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
};

const inWords = (seconds) => { const s = Math.floor(seconds), m = Math.floor(s / 60); return m ? `${count(m, 'minute')} ${s % 60}` : count(s, 'second'); };
const kindOfLink = (source) => (timed(source) ? 'Open the video' : /\/documents\//.test(source.url || '') ? 'Open the file' : 'Open the page');

/** Where the citation's own link leads: a page and a moment can differ from the ones that the passage begins with. */
function spot(source, citation) {
  const url = citation?.url || source.url || '';
  const page = Number(url.match(/#page=(\d+)/)?.[1]) || source.page || 0;
  const second = url.match(/[?&#]t=(\d+)s?\b/)?.[1];
  return { url, page, second: second === undefined ? source.second : Number(second) };
}

/**
 * Fill the side. `open` is the number of the source that is shown, and `citation` what a mark in the answer stands for.
 */
export function fill(side, { sources, open, citation, busy, choose, close }) {
  side.looking?.abort();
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
  const at = spot(source, citation), place = h('p', { class: 'soft' }, whereIn({ ...source, page: at.page, second: at.second, place: citation?.place && !/^(page )?[\d:]+$/.test(citation.place) ? citation.place : source.place }));
  const body = h('div', { class: 'stack shown', 'aria-busy': 'true' });
  side.replaceChildren(h('div', { class: 'row between top' },
    h('div', { class: 'title-side' }, h('h2', { tabIndex: -1 }, source.title), place),
    h('div', { class: 'row tight' }, at.url && h('a', { class: 'btn', href: at.url, target: '_blank', rel: 'noopener' }, kindOfLink(source)),
      h('button', { type: 'button', class: 'btn bare', onclick: close }, 'Close'))), body);
  if (others.length) side.append(h('details', {}, h('summary', {}, `${count(others.length, 'other source')} that ${document.body.dataset.name} read`), list(others)));
  side.scrollTop = 0;
  show(side, body, source, at, citation?.quote || '');
}

async function show(side, body, source, at, quote) {
  const looking = side.looking = new AbortController(), { signal } = looking;
  const ask = (more) => get(`source?${new URLSearchParams({ folder: source.folder, file: source.file, ...more })}`, { signal });
  const wait = setTimeout(() => body.replaceChildren(h('p', { class: 'soft' }, 'Opening …')), 250);
  try {
    if (!source.file) throw Object.assign(new Error(''), { code: 'no_file' });
    const found = await ask({ quote, ...(at.page ? { page: at.page } : {}), ...(at.second !== null && at.second !== undefined ? { second: at.second } : {}) });
    clearTimeout(wait);
    if (signal.aborted) return;
    ({ pages: paper, video: film, text: words })[found.kind](side, body, { found, ask, source, quote, signal });
  } catch (error) {
    clearTimeout(wait);
    if (signal.aborted || error.name === 'AbortError') return;
    // A document that was taken out since: what the model read of it is kept with the answer
    body.replaceChildren(error.code === 'document_not_found' ? h('p', { class: 'warned' }, 'This document isn’t in the library any more. This is what the model read of it.') : error.message ? h('p', { class: 'warned' }, error.message) : '',
      h('div', { class: 'card sheet' }, h('div', { class: 'answer' }, new Shower(null, { headings: 3 }).all(blocks(source.excerpt || '')))));
  } finally { body.removeAttribute('aria-busy'); }
}

const bring = (side, mark) => { // only the side moves, never the answer beside it
  if (!mark) return;
  const at = mark.getBoundingClientRect(), within = side.getBoundingClientRect();
  if (at.top >= Math.max(0, within.top) && at.bottom <= Math.min(innerHeight, within.bottom)) return;
  const scrolls = side.scrollHeight > side.clientHeight + 4 ? side : null;
  const top = mark.getBoundingClientRect().top - (scrolls ? side.getBoundingClientRect().top : 0);
  if (scrolls) side.scrollTop += top - side.clientHeight * .33;
};

// ── a page as it was printed ──

function paper(side, body, { found: first, source, ask, quote, signal }) {
  let now = first, size = 0, own = null;
  const sheet = h('div', { class: 'page-paper' }), frame = h('div', { class: 'page-frame', tabIndex: 0, role: 'group', 'aria-label': 'Page' }, sheet);
  const told = h('span', { role: 'status' }), notes = h('div', { class: 'stack' }), text = h('div', { class: 'answer' });
  const before = button('Page before', () => turn(now.page - 1)), next = button('Next page', () => turn(now.page + 1)), back = button('Back to the words', () => turn(first.page), 'btn bare');
  const shade = h('button', { type: 'button', class: 'btn bare', onclick: () => { localStorage.setItem(SHADE, localStorage.getItem(SHADE) ? '' : '1'); look(); } });
  const smaller = button('Smaller', () => { size -= 1; look(); draw(); }, 'btn bare'), larger = button('Larger', () => { size += 1; look(); draw(); }, 'btn bare');
  const look = () => {
    const printed = Boolean(localStorage.getItem(SHADE));
    sheet.classList.toggle('printed', printed);
    shade.hidden = document.documentElement.classList.contains('light');
    shade.textContent = printed ? 'Dark' : 'As printed';
    sheet.style.width = `${LARGER[size] * 100}%`;
    smaller.disabled = size === 0;
    larger.disabled = size === LARGER.length - 1;
  };
  const turn = async (page) => { now = page === first.page ? first : await ask({ page }); fillIn(); frame.focus({ preventScroll: true }); };

  async function draw() {
    const width = Math.min(2400, Math.round((frame.clientWidth || 700) * LARGER[size] * Math.min(window.devicePixelRatio || 1, 2) / 100) * 100 || 700), { page } = now;
    try {
      const reply = await reach(`page?${new URLSearchParams({ folder: source.folder, file: source.file, page, width })}`, { signal });
      const address = URL.createObjectURL(await reply.blob());
      if (signal.aborted || page !== now.page) { URL.revokeObjectURL(address); return; }
      const picture = h('img', { alt: `Page ${page} of ${source.title}. Its text stands below the picture.`, src: address });
      await picture.decode().catch(() => {});
      sheet.querySelector('img')?.remove();
      sheet.prepend(picture);
      if (own) URL.revokeObjectURL(own);
      own = address;
    } catch (error) { if (error.name !== 'AbortError') notes.replaceChildren(h('p', { class: 'warned' }, error.message)); }
  }

  function fillIn() {
    sheet.style.aspectRatio = String(now.ratio);
    sheet.replaceChildren(...now.boxes.map(([left, top, right, bottom]) => { const mark = h('span', { class: 'proof-box' }); Object.assign(mark.style, { left: `${left * 100}%`, top: `${top * 100}%`, width: `${(right - left) * 100}%`, height: `${(bottom - top) * 100}%` }); return mark; }));
    told.textContent = now.pages > 1 ? `Page ${now.page} of ${now.pages}` : '';
    before.hidden = next.hidden = now.pages < 2;
    before.disabled = now.page <= 1;
    next.disabled = now.page >= now.pages;
    back.hidden = now.page === first.page;
    const doubts = now.doubts?.length;
    notes.replaceChildren(doubts ? h('p', { class: 'warned' }, `This page was hard to read in ${count(doubts, 'place')}. Compare numbers with the picture.`) : '', quote && !now.boxes.length && now === first ? h('p', { class: 'soft' }, 'The exact words couldn’t be found on the picture of this page. They are marked in its text below.') : '');
    text.replaceChildren(...new Shower(null, { headings: 3 }).all(blocks(now.text || 'There is no text on this page.')));
    more.open = Boolean(quote && !now.boxes.length && now === first);
    draw();
    const box = sheet.querySelector('.proof-box');
    requestAnimationFrame(() => { bring(side, box); if (box) frame.scrollLeft = box.offsetLeft - frame.clientWidth * .1; });
  }
  const more = h('details', {}, h('summary', {}, 'The text of this page'), h('div', { class: 'card sheet' }, text));
  body.replaceChildren(h('div', { class: 'row between' }, h('div', { class: 'row tight' }, before, next, told, back), h('div', { class: 'row tight' }, smaller, larger, shade)), notes, frame, more);
  look();
  fillIn();
  signal.addEventListener('abort', () => { if (own) URL.revokeObjectURL(own); });
}

// ── a moment of a video ──

function film(side, body, { found, source }) {
  if (window.noPlayers) found.video = ''; // the window on Linux can't tell a player's own pages from links
  const begin = Math.max(0, Math.floor(found.lines[found.first]?.[0] ?? source.second ?? 0));
  const screen = h('div', { class: 'film' });
  const play = (from) => {
    screen.replaceChildren(h('iframe', { src: `https://www.youtube-nocookie.com/embed/${found.video}?start=${from}&autoplay=1&rel=0`, title: source.title, allow: 'autoplay; encrypted-media; fullscreen; picture-in-picture', allowFullscreen: true, referrerpolicy: 'strict-origin-when-cross-origin' }));
  };
  if (found.video) screen.append(h('button', { type: 'button', class: 'play', 'aria-label': `Play from ${inWords(begin)}`, onclick: () => play(begin) }, h('span', { class: 'triangle', 'aria-hidden': 'true' })));
  const spoken = h('ol', { class: 'card rule bare-list spoken' });
  const AROUND = 12;
  let from = Math.max(0, found.first - AROUND), to = Math.min(found.lines.length, Math.max(found.last, 0) + AROUND + 1);
  const line = ([at, words], i) => {
    const marked = i >= found.first && i <= found.last;
    const time = found.video ? h('button', { type: 'button', class: 'time', 'aria-label': `${clock(at)}, play from here`, onclick: () => { play(Math.floor(at)); screen.scrollIntoView({ block: 'nearest' }); } }, clock(at)) : h('b', { class: 'time' }, clock(at));
    return h('li', { class: marked ? '' : 'soft' }, time, h('span', {}, marked ? h('mark', {}, words) : words));
  };
  const earlier = button('Earlier', () => { from = Math.max(0, from - 40); draw(); }, 'btn bare'), later = button('Later', () => { to = Math.min(found.lines.length, to + 40); draw(); }, 'btn bare');
  const draw = () => { spoken.replaceChildren(...found.lines.slice(from, to).map((each, i) => line(each, i + from))); earlier.hidden = from === 0; later.hidden = to >= found.lines.length; };
  draw();
  body.replaceChildren(...[found.video && screen, found.video && h('p', { class: 'soft small' }, 'Play shows the video from YouTube, which then knows that you watch it. The words below are on this computer.'), h('div', {}, earlier), spoken, h('div', {}, later)].filter(Boolean));
  requestAnimationFrame(() => bring(side, found.first > 2 ? spoken.querySelector('mark') : null));
}

// ── a text ──

function words(side, body, { found, ask }) {
  let { start, end } = found;
  const inside = h('div', { class: 'answer' });
  const make = (text) => new Shower(null, { headings: 3 }).all(blocks(text));
  inside.append(...make(found.text));
  const above = button('Show what comes before', async () => {
    const more = await ask({ start: Math.max(0, start - 12000), end: start });
    const height = side.scrollHeight;
    inside.prepend(...make(more.text.slice(0, start - more.start)));
    side.scrollTop += side.scrollHeight - height;
    start = more.start;
    above.parentElement.hidden = start === 0;
  }, 'btn bare'), below = button('Show what comes after', async () => {
    const more = await ask({ start: end, end: end + 12000 });
    inside.append(...make(more.text.slice(end - more.start)));
    end = more.end;
    below.parentElement.hidden = end >= found.all;
  }, 'btn bare');
  body.replaceChildren(h('div', { hidden: start === 0 }, above), h('div', { class: 'card sheet' }, inside), h('div', { hidden: end >= found.all }, below));
  const mark = inside.querySelector('mark');
  if (mark) requestAnimationFrame(() => bring(side, mark)); else if (found.found === false) say('The exact words couldn’t be marked in this document.');
}
