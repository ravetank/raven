// Adding files, folders and links, and how far the work is.

import { get, post, reach } from './api.js';
import { button, complain, count, h, say } from './dom.js';
import { atWork, collection, isAbout, isOver, learn, listen, state, watch } from './state.js';

const AT_ONCE = 3; // files sent side by side
const NEW = '\n new';

export async function show(page, wanted) {
  const into = h('select', { id: 'into', onchange: () => named() });
  const name = h('input', { type: 'text', 'aria-label': 'Name of the new collection', placeholder: 'Name of the new collection', maxLength: 120 });
  const options = () => {
    const now = into.value;
    into.replaceChildren(...state.collections.map((each) => h('option', { value: each.name }, `${each.title}, ${count(each.documents, 'document')}`)), h('option', { value: NEW }, 'A new collection'));
    into.value = now || (collection(wanted) ? wanted : state.collections.length ? state.collections[0].name : NEW);
    if (into.selectedIndex < 0) into.value = NEW;
    named();
  };
  const named = () => { name.parentElement?.toggleAttribute('hidden', into.value !== NEW); };
  /** Where it goes. A new collection without a name is called after what is added. */
  const target = (otherwise) => (into.value !== NEW ? collection(into.value).title : name.value.trim() || otherwise);

  const queue = async (what, otherwise) => {
    const to = target(otherwise);
    if (!to) { name.focus(); throw Object.assign(new Error('Give the new collection a name first.'), { code: 'no_name' }); }
    const job = await post('add', { to, ...what });
    learn({ jobs: [...state.jobs.filter((each) => each.id !== job.id), job] });
    watch();
    name.value = '';
    say('In line.');
    return job;
  };

  // ── files ──
  const sending = h('div', { role: 'status' });
  async function take(files) {
    const them = files.filter(({ path }) => !path.split('/').some((part) => part.startsWith('.') || part.startsWith('~$')));
    const good = them.filter(({ path }) => state.kinds.some((kind) => path.toLowerCase().endsWith(kind)));
    if (!good.length) throw Object.assign(new Error(them.length ? `None of these can be read. ${KINDS}` : 'There was nothing in it.'), { code: 'nothing' });
    const first = good[0].path.includes('/') ? good[0].path.split('/')[0] : good.length === 1 ? good[0].path.replace(/\.[^.]+$/, '') : '';
    const to = target(first);
    if (!to) { name.focus(); throw Object.assign(new Error('Give the new collection a name first, then choose the files again.'), { code: 'no_name' }); }
    let done = 0;
    const lost = [], left = [...good];
    const bar = h('progress', { class: 'bar', max: good.length, value: 0, 'aria-label': 'Files copied' }), words = h('p', {});
    sending.replaceChildren(h('div', { class: 'card stack' }, words, bar));
    const tell = () => { words.textContent = `Copying ${count(good.length, 'file')} to ${state.name}, ${done} done`; bar.value = done; };
    tell();
    const one = async () => {
      for (let next = left.shift(); next; next = left.shift()) {
        try { await reach(`drop?${new URLSearchParams({ to, file: next.path })}`, { method: 'PUT', body: next.file }); } catch (error) { lost.push(`${next.path}: ${error.message}`); if (error.code === 'away') { left.length = 0; throw error; } }
        done += 1;
        tell();
      }
    };
    try { await Promise.all(Array.from({ length: AT_ONCE }, one)); } finally { sending.replaceChildren(); }
    if (lost.length < good.length) await queue({ dropped: true }, first);
    const others = them.length - good.length;
    if (lost.length || others) sending.replaceChildren(h('div', { class: 'card stack' }, lost.length > 0 && h('p', { class: 'warned' }, `${count(lost.length, 'file')} couldn’t be copied. ${lost[0]}`), others > 0 && h('p', { class: 'soft' }, `${count(others, 'file')} left out, because ${state.name} can’t read ${others === 1 ? 'that kind' : 'those kinds'}. ${KINDS}`)));
  }
  const chooser = (folder) => {
    const made = h('input', { type: 'file', multiple: true, hidden: true, accept: folder ? undefined : state.kinds.join(',') });
    if (folder) made.webkitdirectory = true;
    made.addEventListener('change', async () => { const files = [...made.files].map((file) => ({ file, path: file.webkitRelativePath || file.name })); made.value = ''; try { await take(files); } catch (error) { complain(error, zone); } });
    return made;
  };
  const files = chooser(false), folder = chooser(true);
  const zone = h('section', { class: 'card stack drop most', 'aria-label': 'Files' }, h('h2', {}, 'Drop files or folders here'), h('p', { class: 'soft' }, KINDS_SHORT),
    h('div', { class: 'row' }, h('button', { type: 'button', class: 'btn go', onclick: () => files.click() }, 'Choose files'), h('button', { type: 'button', class: 'btn', onclick: () => folder.click() }, 'Choose a folder')), files, folder);
  const over = (event) => { if (![...event.dataTransfer?.types ?? []].includes('Files')) return; event.preventDefault(); event.dataTransfer.dropEffect = 'copy'; zone.classList.add('over'); };
  const out = (event) => { if (!event.relatedTarget) zone.classList.remove('over'); };
  const dropped = async (event) => {
    if (!event.dataTransfer?.files.length) return;
    event.preventDefault();
    zone.classList.remove('over');
    const entries = [...event.dataTransfer.items].map((item) => item.webkitGetAsEntry?.()).filter(Boolean), plain = [...event.dataTransfer.files];
    try { await take(entries.length ? (await Promise.all(entries.map(within))).flat() : plain.map((file) => ({ file, path: file.name }))); } catch (error) { complain(error, zone); }
  };
  page.addEventListener('dragover', over); page.addEventListener('dragleave', out); page.addEventListener('drop', dropped);

  // ── a place on this computer ──
  const path = h('input', { type: 'text', id: 'path', autocomplete: 'off', spellcheck: 'false', placeholder: /Win/.test(navigator.userAgent) ? 'D:\\Manuals' : '/home/me/manuals' });
  const place = h('form', { class: 'card stack', onsubmit: async (event) => { event.preventDefault(); try { await queue({ path: path.value }, path.value.replace(/[\\/"]+$/, '').split(/[\\/]/).pop()); path.value = ''; } catch (error) { complain(error, place); } } },
    h('label', { for: 'path' }, 'A folder on this computer that changes'), h('div', { class: 'row keep' }, h('div', { class: 'grow' }, path), h('button', { class: 'btn' }, 'Read it')),
    h('p', { class: 'soft small' }, `Paste where it is. ${state.name} reads it there, without a copy, and “Look for changes” in the library brings it up to date.`));

  // ── a link ──
  const link = h('input', { type: 'text', id: 'link', inputmode: 'url', autocomplete: 'off', spellcheck: 'false', placeholder: 'https://example.com/guide' });
  const seen = h('div', { class: 'stack', role: 'status' });
  const look = h('button', { class: 'btn' }, 'Look at it first');
  const web = h('form', { class: 'card stack half', onsubmit: async (event) => {
    event.preventDefault();
    if (!link.value.trim()) { link.focus(); return; }
    look.disabled = true;
    seen.replaceChildren(h('p', { class: 'soft' }, 'Looking …'));
    try { seen.replaceChildren(offer(await post('look', { link: link.value }))); } catch (error) { seen.replaceChildren(h('p', { class: 'warned' }, error.message)); } finally { look.disabled = false; }
  } }, h('label', { for: 'link' }, 'Or paste a link'), link, h('p', { class: 'soft small' }, 'A web page or whole site, a GitHub project, or a YouTube video, playlist or channel.'), h('div', {}, look), seen);

  function offer(found) {
    const done = (what, title) => async () => { await queue({ link: found.link, ...what() }, title); link.value = ''; seen.replaceChildren(); };
    if (found.kind === 'videos') {
      const boxes = found.videos.map((video) => ({ video, box: h('input', { type: 'checkbox', checked: found.videos.length <= 25 }) }));
      const go = button('Add the videos', done(() => { const videos = boxes.filter(({ box }) => box.checked).map(({ video }) => video); if (!videos.length) throw Object.assign(new Error('Choose at least one video.'), { code: 'none' }); return { videos }; }, found.title || 'Videos'), 'btn go');
      return h('div', { class: 'stack' }, h('p', {}, `${count(found.videos.length, 'video')}${found.title ? ` by ${found.title}` : ''}. ${state.name} reads their captions.`),
        found.videos.length > 1 && h('div', { class: 'row tight' }, h('button', { type: 'button', class: 'btn bare', onclick: () => boxes.forEach(({ box }) => { box.checked = true; }) }, 'All'), h('button', { type: 'button', class: 'btn bare', onclick: () => boxes.forEach(({ box }) => { box.checked = false; }) }, 'None')),
        h('ul', { class: 'bare-list stack videos', tabIndex: 0, 'aria-label': 'Videos' }, boxes.map(({ video, box }) => h('li', {}, h('label', { class: 'option' }, box, h('span', {}, video.title))))), h('div', {}, go));
    }
    if (found.kind === 'github') return h('div', { class: 'stack' }, h('p', {}, `The GitHub project ${found.title}: its open and closed issues, discussions and releases.`), h('div', {}, button('Add it', done(() => ({}), found.title), 'btn go')));
    const site = h('input', { type: 'radio', name: 'much', checked: found.links > 0 }), one = h('input', { type: 'radio', name: 'much', checked: !found.links }), most = h('input', { type: 'number', min: 1, max: 5000, value: 200, 'aria-label': 'Pages at most', class: 'number' });
    return h('div', { class: 'stack' }, h('p', {}, h('b', {}, found.title), `, ${count(found.words, 'word')}, with links to ${count(found.links, 'other page')} of this site.`),
      h('label', { class: 'option' }, one, h('span', {}, 'Only this page')), h('div', { class: 'row' }, h('label', { class: 'option' }, site, h('span', {}, 'The whole site, up to')), most, h('span', {}, 'pages')),
      h('div', {}, button('Add it', done(() => ({ most: one.checked ? 1 : Number(most.value) || 200 }), found.title), 'btn go')));
  }

  // ── the work ──
  const works = h('div', { class: 'stack' });
  const cards = new Map();
  const draw = () => {
    const them = state.jobs.filter((each) => !isAbout(each)).reverse();
    for (const [key, card] of cards) if (!them.some((job) => job.id === key)) { card.place.remove(); cards.delete(key); }
    them.forEach((job) => { let card = cards.get(job.id); if (!card) { card = new Work(job); cards.set(job.id, card); } card.fill(job); });
    const order = them.map((job) => cards.get(job.id).place);
    if (order.some((each, i) => works.children[i] !== each)) works.replaceChildren(...order);
    asking.hidden = !atWork().some((job) => job.searchable) && !state.collections.length;
  };
  const asking = h('a', { class: 'btn', href: '#/' }, atWork().length ? 'Ask while this runs' : 'Ask a question');

  try { learn(await get('jobs')); } catch (error) { complain(error); }
  page.append(h('main', { class: 'main', id: 'main', tabIndex: -1 }, h('div', { class: 'row between' }, h('h1', { tabIndex: -1 }, 'Add documents'), asking),
    h('div', { class: 'row' }, h('label', { for: 'into' }, 'Add to'), into, h('div', { class: 'new-name' }, name)),
    h('div', { class: 'row stretch' }, zone, web), state.here && place, sending, works));
  options();
  draw();
  watch();
  const stops = [listen(draw), listen(() => { if (into.options.length !== state.collections.length + 1) options(); })];
  return () => { stops.forEach((stop) => stop()); page.removeEventListener('dragover', over); page.removeEventListener('dragleave', out); page.removeEventListener('drop', dropped); };
}

const KINDS_SHORT = 'PDF, Word, PowerPoint, Excel, web pages, Markdown, text, pictures of pages';
const KINDS = 'PDF, Word, PowerPoint, Excel, HTML, Markdown, text, and pictures of pages can be.';

/** Every file in something that was dropped. */
async function within(entry, before = '') {
  const path = `${before}${entry.name}`;
  if (entry.isFile) return [{ path, file: await new Promise((yes, no) => { entry.file(yes, no); }) }];
  const reader = entry.createReader(), all = [];
  for (;;) {
    const some = await new Promise((yes, no) => { reader.readEntries(yes, no); });
    if (!some.length) break;
    all.push(...some);
  }
  return (await Promise.all(all.map((each) => within(each, `${path}/`)))).flat();
}

const WORDS = { new: ['new or changed', 'new or changed'], unchanged: ['as before', 'as before'], gone: ['gone', 'gone'] };

/** One piece of work, brought up to date in place so that a button keeps the focus. */
class Work {
  constructor(job) {
    this.title = h('h2', {});
    this.pause = button('Pause', () => this.change(this.job.state === 'paused' ? 'go' : 'pause'));
    this.stop = button('Stop', () => this.change('stop'), 'btn bare');
    this.bar = h('progress', { class: 'bar', 'aria-label': 'How far it is' });
    this.line = h('p', { class: 'soft' });
    this.files = h('ul', { class: 'rule bare-list files' });
    this.more = h('details', {}, h('summary', {}, 'Each file'), this.files);
    this.place = h('section', { class: 'card stack', 'aria-label': job.title }, h('div', { class: 'row between top' }, h('div', { class: 'grow' }, this.title), h('div', { class: 'row tight' }, this.pause, this.stop)), this.bar, this.line, this.more);
    this.opened = false;
  }

  async change(what) { const job = await post(`jobs/${this.job.id}/${what}`); learn({ jobs: state.jobs.map((each) => (each.id === job.id ? job : each)) }); watch(); }

  fill(job) {
    const before = this.job;
    this.job = job;
    const things = { files: 'file', videos: 'video' }[job.kind] ?? 'page', over = isOver(job);
    const into = `into ${job.collection_title}`;
    const { result = {} } = job;
    this.title.textContent = {
      waiting: `${job.title} waits its turn, ${into}`, paused: `Paused: ${job.title}, ${job.done} of ${job.of || '?'} done`, stopped: `Stopped: ${job.title}`, failed: `Couldn’t add ${job.title}`, done: `Done: ${job.title}, ${into}`,
      running: job.of ? `Reading ${count(job.of, things)} ${into}, ${job.done} done` : `Reading ${job.title} ${into}${job.done ? `, ${count(job.done, things)} so far` : ''}`,
    }[job.state];
    this.pause.hidden = over || !['files', 'videos'].includes(job.kind);
    if (!this.pause.hidden) this.pause.textContent = job.state === 'paused' ? 'Carry on' : 'Pause';
    this.stop.hidden = over;
    this.bar.hidden = over;
    if (job.of) { this.bar.max = job.of; this.bar.value = job.done; } else this.bar.removeAttribute('value');
    this.line.className = job.state === 'failed' ? 'warned' : 'soft';
    this.line.textContent = job.problem || (over ? this.sum(result, job)
      : [job.doing && `${job.doing}.`, job.state === 'paused' ? 'It carries on from here, also after a restart.' : job.searchable ? 'You can ask about the finished ones now.' : 'You can close this page. It goes on, and after a restart it carries on from here.'].filter(Boolean).join(' '));
    this.more.hidden = !job.files.length;
    if (job.failed && !this.opened) { this.more.open = true; this.opened = true; }
    this.more.firstElementChild.textContent = job.failed ? `Each file, ${count(job.failed, 'problem')}` : 'Each file';
    const shape = JSON.stringify(job.files.slice(0, 60));
    if (shape !== this.shape) { this.shape = shape; this.files.replaceChildren(...job.files.slice(0, 60).map((file) => h('li', { class: 'row between' }, h('div', { class: 'grow' }, h('b', {}, file.name), file.note && h('p', { class: 'warned' }, file.note)), h('span', { class: file.state === 'failed' ? 'warned' : 'soft' }, { read: 'Read', reading: 'Reading', unchanged: 'As before', failed: 'Not added', waiting: 'Waiting' }[file.state] ?? file.state)))); }
    if (over && before && !isOver(before)) say(this.title.textContent);
  }

  sum(result, job) {
    const parts = Object.entries(WORDS).filter(([key]) => result[key]).map(([key, words]) => `${result[key].toLocaleString('en')} ${words[0]}`);
    const lines = [parts.length ? `${parts.join(', ')}.` : job.state === 'stopped' ? 'What was read until then stays.' : ''];
    if (result.passages) lines.push(`${count(result.passages, 'passage')} can be searched now.`);
    if (result.left_out) lines.push(`${count(result.left_out, 'file')} stayed out, because you removed ${result.left_out === 1 ? 'it' : 'them'} before.`);
    if (result.unread) lines.push(`${count(result.unread, 'file')} can’t be read, such as ${result.unread_names[0]}.`);
    return lines.filter(Boolean).join(' ');
  }
}
