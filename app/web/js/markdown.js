// Shows what a model or a document wrote. It makes elements, never HTML, so nothing in the text can run.
// Two pairs of characters that no text uses carry marks through it: a weak sentence, and words to highlight.

import { h } from './dom.js';

export const WEAK = ['\uE000', '\uE001'], PROOF = ['\uE002', '\uE003'];
const HIDDEN = /[\uE000-\uE003]/g;
const LINE = /^([\uE000-\uE003]*)/;

/** The engine writes "<" as "&lt;", for chat apps that show HTML. This one doesn't. */
export const readable = (words) => words.replace(/&(lt|gt|amp|quot);/g, (_, name) => ({ lt: '<', gt: '>', amp: '&', quot: '"' })[name]);

/** The text cut into blocks: paragraphs, lists, tables, code. */
export function blocks(text) {
  const lines = text.replace(/\r\n?/g, '\n').split('\n'), found = [];
  let i = 0;
  const bare = (line) => line.replace(HIDDEN, '');
  const starts = (line) => /^\s{0,3}(#{1,6}\s|```|~~~|>|([-*_])(\s*\2){2,}\s*$)/.test(line) || item(line) !== null;
  while (i < lines.length) {
    const line = lines[i], plain = bare(line);
    if (!plain.trim()) { i += 1; continue; }
    const fence = plain.match(/^\s{0,3}(```+|~~~+)\s*([\w+#.-]*)/);
    if (fence) {
      const body = [];
      for (i += 1; i < lines.length && !bare(lines[i]).trim().startsWith(fence[1]); i += 1) body.push(bare(lines[i]));
      i += 1;
      found.push({ kind: 'code', text: body.join('\n') });
      continue;
    }
    const heading = line.match(/^([\uE000-\uE003]*)\s{0,3}(#{1,6})\s+(.*?)\s*#*$/);
    if (heading) { found.push({ kind: 'heading', depth: heading[2].length, text: heading[1] + heading[3] }); i += 1; continue; }
    if (/^\s{0,3}([-*_])(\s*\1){2,}\s*$/.test(plain)) { found.push({ kind: 'line' }); i += 1; continue; }
    if (/^\s{0,3}>/.test(plain)) {
      const body = [];
      for (; i < lines.length && bare(lines[i]).trim() && (/^\s{0,3}>/.test(bare(lines[i])) || !starts(bare(lines[i]))); i += 1) body.push(lines[i].replace(/^([\uE000-\uE003]*)\s{0,3}>\s?/, '$1'));
      found.push({ kind: 'quote', inside: blocks(body.join('\n')) });
      continue;
    }
    if (plain.includes('|') && i + 1 < lines.length && /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/.test(lines[i + 1]) && lines[i + 1].includes('-') && cells(line).length === cells(lines[i + 1]).length) {
      const rows = [];
      const head = cells(line);
      for (i += 2; i < lines.length && bare(lines[i]).includes('|') && bare(lines[i]).trim(); i += 1) rows.push(cells(lines[i]));
      found.push({ kind: 'table', head, rows });
      continue;
    }
    if (item(plain) !== null) { const [list, next] = listFrom(lines, i, bare); found.push(list); i = next; continue; }
    const body = [line];
    for (i += 1; i < lines.length && bare(lines[i]).trim() && !starts(bare(lines[i])); i += 1) body.push(lines[i]);
    found.push({ kind: 'words', text: body.join('\n') });
  }
  return found;
}

function item(line) {
  const found = line.match(/^(\s*)([-*+•]|\d{1,9}[.)])\s+(?=\S)/);
  return found && { indent: found[1].length, width: found[0].length, ordered: /\d/.test(found[2]), number: parseInt(found[2], 10) };
}

function listFrom(lines, i, bare) {
  const first = item(bare(lines[i])), items = [];
  while (i < lines.length) {
    const here = item(bare(lines[i]));
    if (!here || here.indent > first.indent + 1 || here.indent < first.indent || here.ordered !== first.ordered) break;
    const [, hidden] = lines[i].match(LINE);
    const body = [hidden + lines[i].slice(hidden.length).slice(here.width)];
    for (i += 1; i < lines.length; i += 1) {
      const plain = bare(lines[i]);
      if (!plain.trim()) {
        let next = i + 1;
        while (next < lines.length && !bare(lines[next]).trim()) next += 1;
        if (next === lines.length) break;
        const after = item(bare(lines[next]));
        if (after && after.indent <= first.indent + 1 && after.ordered === first.ordered) { i = next; break; }
        if (bare(lines[next]).match(/^\s*/)[0].length <= here.indent) break;
        body.push('');
        continue;
      }
      const indent = plain.match(/^\s*/)[0].length;
      if (indent <= here.indent + 1 && (item(plain) || /^\s{0,3}(#{1,6}\s|```|~~~)/.test(plain))) break;
      body.push(lines[i].replace(new RegExp(`^\\s{0,${here.width}}`), ''));
    }
    items.push(blocks(body.join('\n')));
  }
  return [{ kind: 'list', ordered: first.ordered, start: first.number, items }, i];
}

function cells(line) {
  const kept = line.trim().replace(/^\|/, '').replace(/\|$/, '');
  return kept.split(/(?<!\\)\|/).map((cell) => cell.trim().replaceAll('\\|', '|'));
}

/** Elements for a text. `cite` makes the button for a mark such as [2]. */
export class Shower {
  constructor(cite = null, { headings = 3 } = {}) { this.cite = cite; this.headings = headings; this.marks = 0; this.on = { weak: false, proof: false }; }

  all(found) { return found.map((each) => this.block(each)); }

  block(one) {
    if (one.kind === 'code') return h('pre', { tabIndex: 0 }, h('code', {}, one.text));
    if (one.kind === 'line') return h('hr');
    if (one.kind === 'heading') return h(`h${Math.min(this.headings + (one.depth > 2 ? 1 : 0), 6)}`, {}, this.words(one.text));
    if (one.kind === 'quote') return h('blockquote', { class: 'stack' }, this.all(one.inside));
    if (one.kind === 'list') {
      const inside = one.items.map((each) => h('li', {}, each.map((part) => part.kind === 'words' ? h('div', {}, this.words(part.text)) : this.block(part))));
      return h(one.ordered ? 'ol' : 'ul', one.ordered && one.start > 1 ? { start: one.start } : {}, inside);
    }
    if (one.kind === 'table') {
      return h('div', { class: 'scroll', tabIndex: 0, role: 'group', 'aria-label': 'Table' }, h('table', {}, h('thead', {}, h('tr', {}, one.head.map((cell) => h('th', { scope: 'col' }, this.words(cell))))),
        h('tbody', {}, one.rows.map((row) => h('tr', {}, one.head.map((_, i) => h('td', {}, this.words(row[i] ?? ''))))))));
    }
    return h('p', {}, this.words(one.text));
  }

  words(text) {
    const made = [];
    // code, escapes, links, addresses, marks of sources, bold, slanted, struck out, line breaks and the hidden characters
    const parts = /(`+)([\s\S]*?[^`])\1(?!`)|\\([\\`*_{}[\]()#+\-.!|>~<])|!?\[([^\]\n]*)\]\((<[^>\n]*>|[^\s()]*(?:\([^\s()]*\)[^\s()]*)*)(?:\s+"[^"\n]*")?\)|\[(\d{1,3})\](?!\()|(https?:\/\/[^\s<>"'`\uE000-\uE003]*[^\s<>"'`.,;:!?)\]\uE000-\uE003])|(\*\*|__)(?=\S)([\s\S]*?\S)\8|(?<![\w*])\*(?=[^\s*])([^*]*?[^\s*])\*(?![\w*])|(?<!\w)_(?=\S)([^_]*?\S)_(?!\w)|~~(?=\S)([\s\S]*?\S)~~|( {2,}\n|<br\s*\/?>)|([\uE000-\uE003])/g;
    let at = 0;
    for (const one of text.matchAll(parts)) {
      if (one.index > at) made.push(this.plain(text.slice(at, one.index)));
      at = one.index + one[0].length;
      const [whole, , code, escaped, label, address, mark, link, , bold, slanted, alsoSlanted, struck, end, hidden] = one;
      if (code !== undefined) made.push(this.plain(code.replace(HIDDEN, '').trim(), 'code'));
      else if (escaped) made.push(this.plain(escaped));
      else if (address !== undefined) made.push(this.link(address.replace(/^<|>$/g, ''), this.words(label)));
      else if (mark) made.push(this.cite?.(Number(mark), this.marks) ?? this.plain(whole)), this.marks += 1;
      else if (link) made.push(this.link(link, [this.plain(link)]));
      else if (bold) made.push(h('b', {}, this.words(bold)));
      else if (slanted || alsoSlanted) made.push(h('em', {}, this.words(slanted || alsoSlanted)));
      else if (struck) made.push(h('s', {}, this.words(struck)));
      else if (end) made.push(h('br'));
      else if (hidden) {
        if (WEAK.includes(hidden)) this.on.weak = hidden === WEAK[0];
        else this.on.proof = hidden === PROOF[0];
      }
    }
    if (at < text.length) made.push(this.plain(text.slice(at)));
    return made;
  }

  plain(words, tag = '') {
    if (!tag) words = readable(words);
    let made = tag ? h(tag, {}, words) : words;
    if (this.on.weak) made = h('span', { class: 'weak' }, made);
    if (this.on.proof) made = h('mark', {}, made);
    return made;
  }

  link(address, words) {
    if (!/^(https?:|mailto:)/i.test(address)) return h('span', {}, words);
    return h('a', { href: address, target: '_blank', rel: 'noopener noreferrer' }, words);
  }
}

/** Put hidden marks around parts of a text, given as [start, end]. */
export function marked(text, places, [open, close]) {
  let out = '', at = 0;
  for (const [start, end] of [...places].sort((a, b) => a[0] - b[0])) {
    if (start < at || end <= start || end > text.length) continue;
    out += text.slice(at, start) + open + text.slice(start, end) + close;
    at = end;
  }
  return out + text.slice(at);
}

/** Where the words of a quote stand in a text, whatever lies between them: line ends, stars, bars. */
export function findQuote(text, quote) {
  const words = quote.normalize('NFKC').match(/[\p{L}\p{N}]+/gu);
  if (!words) return null;
  const between = '[^\\p{L}\\p{N}]*?';
  const found = text.normalize('NFKC').length === text.length && new RegExp(words.map((each) => each.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join(between), 'iu').exec(text);
  return found ? [found.index, found.index + found[0].length] : null;
}
