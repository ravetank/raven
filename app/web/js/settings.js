// Every setting: the few that most people change, and all of them. What there is, what it is called and what it takes comes from the engine.

import * as api from './api.js';
import { askFor, button, count, dialog, h, later, say, saveAs } from './dom.js';
import { patient, restart } from './start.js';
import { atWork, learn, refresh, state, watch } from './state.js';

const PLACES = { // servers that need no looking up. Each only fills in the address
  here: [['TabbyAPI', 'http://localhost:5000/v1'], ['Ollama', 'http://localhost:11434/v1'], ['LM Studio', 'http://localhost:1234/v1'], ['llama.cpp', 'http://localhost:8080/v1'], ['vLLM', 'http://localhost:8000/v1']],
  away: [['Claude', 'https://api.anthropic.com'], ['OpenAI', 'https://api.openai.com/v1'], ['OpenRouter', 'https://openrouter.ai/api/v1'], ['Google', 'https://generativelanguage.googleapis.com/v1beta/openai']],
};
const WITHOUT = { EMBED: 'Ollama', RERANKER: 'Inside {name}', SCAN: 'Inside {name}', FACTS: 'The model that writes answers', RESEARCH: 'The model that writes answers' };
const LEAVES = {
  ANSWER: 'Your questions, and the passages that fit them,', EMBED: 'All your documents and questions', RERANKER: 'Your questions, and the passages found for them,', SCAN: 'Pictures of your scanned pages',
  FACTS: 'All your documents, when their facts are collected,', RESEARCH: 'What you want researched, and the pages found for it,',
};
const PARTS = { url: 'Address', key: 'Key', model: 'Model', home: 'Address of Ollama', device: 'Graphics card', options: 'More that it takes', version: 'Exact version', price: 'Price', service: 'Service' };

const { get, reach } = api, post = (...what) => patient(() => api.post(...what)), send = (...what) => patient(() => api.send(...what)); // a change made during a new start is kept after it
let told = null; // what the engine says about all settings
const own = (words) => words.replaceAll('{name}', state.name);
const one = (name) => told.settings.find((each) => each.name === name);
const usualWords = (each) => (each.kind === 'switch' ? (each.usual ? 'on' : 'off') : each.kind === 'choice' ? each.choices.find((choice) => choice.value === each.usual)?.title ?? 'none' : String(each.usual).length > 60 || /\n/.test(each.usual) ? '' : each.usual === '' ? 'empty' : each.usual);

/** A question mark that explains. It opens under the pointer, stays when it is pressed, and closes with Escape. */
function tip(title, inside) {
  const bubble = h('div', { class: 'bubble', hidden: true }, inside);
  let pinned = false;
  const mark = h('button', { type: 'button', class: 'tip', 'aria-label': `About ${title}`, 'aria-expanded': 'false', onclick: () => { pinned = !pinned; open(pinned); } }, '?');
  const box = h('span', { class: 'tipbox', onpointerenter: (event) => { if (event.pointerType === 'mouse') open(true); }, onpointerleave: () => { if (!pinned) open(false); },
    onkeydown: (event) => { if (event.key === 'Escape' && !bubble.hidden) { pinned = false; open(false); event.stopPropagation(); event.preventDefault(); } },
    onfocusout: (event) => { if (!box.contains(event.relatedTarget)) { pinned = false; open(false); } } }, mark, bubble);
  function open(now) {
    bubble.hidden = !now;
    mark.setAttribute('aria-expanded', String(now));
    if (now) { put(); addEventListener('resize', put); } else removeEventListener('resize', put);
  }
  function put() {
    if (!bubble.isConnected) { removeEventListener('resize', put); return; }
    bubble.style.left = '';
    const over = bubble.getBoundingClientRect().right - document.documentElement.clientWidth + 12;
    if (over > 0) bubble.style.left = `${-12 - over}px`;
  }
  return box;
}

const explained = (each) => [h('p', {}, own(each.about)), each.more && h('p', {}, h('b', {}, 'Higher: '), own(each.more)), each.less && h('p', {}, h('b', {}, 'Lower: '), own(each.less)),
  each.read_again && h('p', {}, 'After a change, your documents are read again.'), h('p', { class: 'soft small' }, h('code', {}, each.name))];

/** One setting with its field, and the way back to its usual value. */
function line(name, { words = false, changed }) {
  let each = one(name), at = name.toLowerCase();
  const wrong = h('p', { class: 'warned', role: 'alert', id: `${at}-wrong` }), back = h('div', {}), about = h('div', { class: words ? 'soft' : 'unseen', id: `${at}-about` }, words ? explained(each) : own(each.about));
  const shared = { id: at, 'aria-describedby': `${at}-about ${at}-wrong`, disabled: Boolean(each.fixed) };
  const typed = () => (each.kind === 'switch' ? field.checked : field.value);

  async function keep(value) {
    wrong.textContent = '';
    field.removeAttribute('aria-invalid');
    if (value !== null && each.kind !== 'secret' && value === each.value) return;
    try {
      const { forgotten, ...now } = await post('settings', { changes: { [name]: value } });
      told = now;
      each = one(name);
      draw(true);
      changed();
      say(value === null ? `${each.title} is back at its usual value.` : `${each.title} is saved.${forgotten.length ? ' The key belonged to the address before, so it was forgotten.' : ''}`);
      if (forgotten.length) wrong.textContent = 'The key belonged to the server before, so it was forgotten. Give the new one.';
    } catch (error) {
      wrong.textContent = `${error.message}${error.code === 'wrong_setting' && usualWords({ ...each, usual: each.value }) ? ` ${state.name} still uses ${usualWords({ ...each, usual: each.value })}.` : ''}`;
      field.setAttribute('aria-invalid', 'true');
      if (each.kind === 'switch') field.checked = each.value;
    }
  }

  const change = () => keep(typed());
  let field;
  if (each.kind === 'switch') field = h('input', { type: 'checkbox', role: 'switch', class: 'switch', ...shared, onchange: change });
  else if (each.kind === 'choice') field = h('select', { ...shared, onchange: change }, each.choices.map((choice) => h('option', { value: choice.value }, own(choice.title))));
  else if (['long', 'lines'].includes(each.kind)) field = h('textarea', { rows: each.kind === 'long' ? 6 : 2, spellcheck: each.kind === 'long' ? 'true' : 'false', ...shared, placeholder: each.kind === 'lines' ? 'One to a line' : '', onchange: change });
  else field = h('input', { type: each.kind === 'secret' ? 'password' : 'text', autocomplete: each.kind === 'secret' ? 'new-password' : 'off', spellcheck: 'false', inputMode: each.kind === 'number' ? 'decimal' : each.kind === 'address' ? 'url' : undefined, class: each.kind === 'number' ? 'number' : '', ...shared, onchange: () => { if (each.kind !== 'secret' || field.value) change(); }, onkeydown: (event) => { if (event.key === 'Enter') event.target.blur(); } });

  function draw(fresh = false) {
    if (each.kind === 'switch') field.checked = each.value;
    else if (each.kind === 'secret') { field.placeholder = each.kept ? 'Kept, and never shown. Type a new one to replace it' : 'None'; if (fresh) field.value = ''; } else field.value = each.value;
    const usual = usualWords(each);
    back.replaceChildren(...[each.kind === 'secret' ? each.kept && !each.from_run && button('Forget it', () => keep(null), 'btn bare') : each.changed && !each.fixed && button(usual && usual !== 'empty' ? `Reset to ${own(usual)}` : 'Reset', () => keep(null), 'btn bare')].filter(Boolean));
    row.classList.toggle('changed', each.changed);
  }
  const wide = ['long', 'lines'].includes(each.kind);
  const row = h('div', { class: `setting row top${wide ? ' wide-setting' : ''}`, 'data-name': name },
    h('div', { class: 'setting-words stack tight' }, h('div', { class: 'row keep tight' }, h('label', { for: at }, own(each.title)), !words && tip(own(each.title), explained(each))), about, words && each.kind !== 'secret' && usualWords(each) && h('p', { class: 'soft' }, `Usually ${own(usualWords(each))}.`)),
    h('div', { class: 'setting-field stack tight' }, h('div', { class: 'row tight-row' }, field, each.unit && h('span', { class: 'soft grow unit' }, each.unit)), wrong, each.fixed && h('p', { class: 'soft' }, own(each.fixed)), back));
  draw();
  return row;
}

/** What a setup, a file or the usual values would change, before it happens. */
function preview(title, { changes, left_out: left }, word, done) {
  const shown = (value) => (value === true ? 'On' : value === false ? 'Off' : value === '' ? 'Empty' : String(value).length > 90 ? `${String(value).slice(0, 90)} …` : value);
  const made = dialog(title, [
    changes.length ? h('p', {}, `${count(changes.length, 'setting')} would change:`) : h('p', {}, 'Nothing would change.'),
    changes.length ? h('ul', { class: 'bare-list rule' }, changes.map((each) => h('li', { class: 'line' }, h('b', {}, own(each.title)), h('br'), h('span', { class: 'soft' }, `${shown(each.now)} `, h('span', { 'aria-hidden': 'true' }, '→'), h('span', { class: 'unseen' }, 'becomes'), ` ${shown(each.then)}`)))) : '',
    changes.some((each) => each.read_again) ? h('p', {}, 'Your documents are read again for this.') : '',
    left.length ? h('div', { class: 'warned' }, h('p', {}, 'These lines can’t be used and are left out:'), h('ul', {}, left.map((each) => h('li', {}, own(each))))) : '',
    h('p', { class: 'soft' }, 'Keys stay as they are, and so does who can reach this computer.'),
    h('div', { class: 'row' }, changes.length ? button(word, async () => { const { forgotten, ...now } = await post('settings', { changes: Object.fromEntries(changes.map((each) => [each.name, each.value])) }); told = now; made.close(); done(); say(forgotten.length ? 'Saved. The key of the server before was forgotten.' : 'Saved.'); }, 'btn go') : '', h('button', { type: 'button', class: 'btn', onclick: () => made.close() }, changes.length ? 'Cancel' : 'Close'))].filter(Boolean), { broad: true });
}

// ── a model for each job ──

function jobs(first, changed) {
  const drafts = {}, chosenPlace = {}, list = h('ul', { class: 'choices' }), panel = h('div', { class: 'card stack most job' });
  let now = told.jobs.find((each) => each.key === first)?.key ?? 'ANSWER', turn = 0;
  const draft = () => (drafts[now] ??= {});
  const value = (name) => draft()[name] ?? one(name).value;
  const dirty = () => Object.fromEntries(Object.entries(draft()).filter(([name, typed]) => (one(name).kind === 'secret' ? typed !== '' : typed !== one(name).value)));

  function pick() {
    list.replaceChildren(...told.jobs.map((job) => h('li', {}, h('button', { type: 'button', 'aria-pressed': String(job.key === now), onclick: () => { now = job.key; pick(); show(); } }, h('b', {}, job.title),
      h('span', { class: 'soft' }, [own(job.in_use.model), own(job.in_use.place)].filter(Boolean).join(', '))))));
  }

  function show() {
    const mine = turn += 1, job = told.jobs.find((each) => each.key === now), { parts } = job, result = h('p', { role: 'status', class: 'grow' }), leaves = h('p', {}), wrong = h('p', { class: 'warned', role: 'alert' });
    const names = h('datalist', { id: 'job-models' }), listed = h('span', { class: 'soft' });
    const fields = h('div', { class: 'job-fields' });
    const type = (name, typed) => { draft()[name] = typed; result.textContent = ''; wrong.textContent = ''; save.disabled = !Object.keys(dirty()).length; };
    const wrap = (part, field, more = '') => h('div', { class: `stack tight${part === 'options' ? ' all' : ''}` }, h('div', { class: 'row keep tight' }, h('label', { for: field.id }, own(PARTS[part])), tip(own(one(parts[part]).title), explained(one(parts[part])))), field, more);
    const text = (part, about = {}) => {
      const name = parts[part], secret = one(name).kind === 'secret', field = h(part === 'options' ? 'textarea' : 'input', { ...(part === 'options' ? { rows: 2, placeholder: 'reasoning_effort = "low"' } : { type: secret ? 'password' : 'text' }), id: `job-${part}`, autocomplete: secret ? 'new-password' : 'off', spellcheck: 'false', disabled: Boolean(one(name).fixed), value: secret ? draft()[name] ?? '' : value(name),
        placeholder: secret ? (one(name).kept ? 'Kept, and never shown' : 'None') : undefined, ...about, oninput: (event) => { type(name, event.target.value); about.typed?.(); } });
      return field;
    };

    async function look() { // where it leads, and what is there
      const url = parts.url && now !== 'SEARCH' ? value(parts.url).trim() : '';
      listed.textContent = '';
      names.replaceChildren();
      const goes = async (address) => { try { return await get(`settings/where?${new URLSearchParams({ url: address })}`); } catch { return { outside: false, host: '' }; } };
      if (now === 'SEARCH') { const service = value(parts.service); leaves.replaceChildren(h('b', {}, service === '' ? 'Nothing goes out. ' : service === 'searxng' ? 'Your search words go to your own SearXNG. ' : `Your search words go to ${one(parts.service).choices.find((each) => each.value === service).title}. `), 'Your documents never do.'); return; }
      const { outside, host } = url ? await goes(url) : { outside: WITHOUT[now]?.startsWith('The model') && told.jobs[0].in_use.outside, host: 'the server that writes the answers' };
      if (mine !== turn) return;
      leaves.replaceChildren(h('b', {}, outside ? `${LEAVES[now]} go to ${host}.` : url && host && !/^(localhost|127\.|\[?::1)/.test(host) ? 'Nothing leaves your network.' : 'Nothing leaves this computer.'));
      if (!url && !parts.home) return;
      try {
        const { models } = await post(`settings/jobs/${now}/models`, { changes: dirty() });
        if (mine !== turn) return;
        names.replaceChildren(...models.map((name) => h('option', { value: name })));
        listed.textContent = models.length ? `This server lists ${count(models.length, 'model')}. Type any other name that it knows.` : '';
      } catch (error) { if (mine === turn) listed.textContent = error.message; }
    }
    const soon = later(look, 700);

    if (parts.service) {
      const field = h('select', { id: 'job-service', onchange: (event) => { type(parts.service, event.target.value); show(); } }, one(parts.service).choices.map((each) => h('option', { value: each.value }, own(each.title))));
      field.value = value(parts.service);
      fields.append(wrap('service', field));
      if (field.value === 'searxng') fields.append(wrap('url', text('url', { placeholder: 'http://localhost:8888' })));
      else if (field.value) fields.append(wrap('key', keyField()));
      if (field.value) fields.append(wrap('price', text('price', { placeholder: 'The usual price of the service' })));
    } else {
      const url = parts.url ? value(parts.url) : '';
      if (parts.url) {
        const known = [...PLACES.here, ...PLACES.away].find(([, address]) => address === url), chosen = chosenPlace[now] ?? (url === '' && WITHOUT[now] ? '' : known ? known[1] : 'other');
        const choices = [...(WITHOUT[now] ? [['', WITHOUT[now]]] : []), ...PLACES.here.filter(([name]) => (now === 'EMBED' ? name !== 'Ollama' : ['RERANKER', 'SCAN'].includes(now) ? ['llama.cpp', 'vLLM'].includes(name) : true)).map(([name, address]) => [address, `${name}, on this computer`]), ...(now === 'ANSWER' || now === 'FACTS' || now === 'RESEARCH' ? PLACES.away.map(([name, address]) => [address, `${name}, with your key`]) : []), ['other', 'Another address']];
        const field = h('select', { id: 'job-where', disabled: Boolean(one(parts.url).fixed), onchange: (event) => { chosenPlace[now] = event.target.value; if (event.target.value !== 'other') type(parts.url, event.target.value); show(); document.getElementById(event.target.value === 'other' ? 'job-url' : 'job-where')?.focus(); } }, choices.map(([address, words]) => h('option', { value: address }, own(words))));
        field.value = chosen;
        fields.append(h('div', { class: 'stack tight' }, h('label', { for: 'job-where' }, 'Where it runs'), field));
        if (chosen === 'other') fields.append(wrap('url', text('url', { placeholder: 'http://192.168.1.20:8080/v1', typed: soon })));
        else if (chosen === '' && parts.home) fields.append(wrap('home', text('home', { typed: soon })));
        if (chosen !== '') fields.append(wrap('key', keyField()));
      }
      if (!(WITHOUT[now]?.startsWith('The model') && url === '' && (chosenPlace[now] ?? '') === '')) {
        fields.append(wrap('model', text('model', { list: 'job-models', placeholder: now === 'ANSWER' ? 'The one that is loaded' : now === 'CHECKER' ? 'None, only numbers and names are looked for' : '' }), [names, listed]));
        if (parts.version && url === '') fields.append(wrap('version', text('version')));
      }
      if (parts.device && url === '') fields.append(wrap('device', text('device', { placeholder: 'The one with the most room' })));
      if (parts.options && (url !== '' || !WITHOUT[now])) fields.append(wrap('options', text('options')));
      if (parts.price && url !== '') fields.append(wrap('price', text('price')));
    }
    function keyField() {
      const each = one(parts.key), field = text('key', { typed: soon });
      return each.kept && !each.from_run ? h('div', { class: 'row keep' }, field, button('Forget it', async () => { told = await post('settings', { changes: { [parts.key]: null } }); changed(); pick(); show(); }, 'btn bare')) : field;
    }
    const test = button('Test it', async () => {
      wrong.textContent = '';
      result.textContent = 'Trying it. The first time, a model may have to be loaded or fetched …';
      try { const told = await post(`settings/jobs/${now}/try`, { changes: dirty() }); if (mine !== turn) return; result.textContent = own(`${told.said} ${told.works ? `It took ${told.working} seconds.` : ''}`); result.className = told.works ? 'grow' : 'grow warned'; } catch (error) { if (mine === turn) { result.textContent = error.message; result.className = 'grow warned'; } }
    });
    const save = button('Save', async () => {
      try {
        const { forgotten, ...news } = await post('settings', { changes: dirty() });
        told = news;
        delete drafts[now];
        delete chosenPlace[now];
        changed();
        pick();
        show();
        panel.querySelector('[role=status]').textContent = forgotten.length ? 'Saved. The key belonged to the server before, so it was forgotten. Give the new one.' : 'Saved.';
      } catch (error) { wrong.textContent = error.message; }
    }, 'btn go');
    save.disabled = !Object.keys(dirty()).length;
    panel.replaceChildren(h('div', { class: 'stack tight' }, h('h3', {}, job.title), h('p', {}, own(job.about))), fields, leaves, wrong, h('div', { class: 'row' }, save, test, result));
    look();
  }
  pick();
  show();
  return h('section', { class: 'stack', id: 'jobs' }, h('h2', {}, 'A model or service for each job'), h('div', { class: 'row stretch' }, h('div', { class: 'card half job-list', role: 'group', 'aria-label': 'Jobs' }, list), panel));
}

// ── the two pages ──

export async function show(page, which = '', first = '') {
  told = await get('settings');
  const every = which === 'all', status = h('p', { class: 'soft', role: 'status' }), inside = h('div', { class: 'stack sections' }), notices = h('div', { class: 'stack' }), wait = h('div', { class: 'card row between waiting', role: 'region', 'aria-label': 'New settings', hidden: true });
  const find = h('input', { type: 'search', id: 'find-setting', autocomplete: 'off', placeholder: 'Try “model”, “longer” or “key”', oninput: later(() => draw(), 150) });

  function changed() {
    if (!inside.isConnected && page.dataset.shown) { if (location.hash.startsWith('#/settings')) dispatchEvent(new HashChangeEvent('hashchange')); return; } // the page was drawn again meanwhile, with the values before
    learn({ waiting: told.waiting });
    if (state.starting) { wait.hidden = false; wait.replaceChildren(h('p', { role: 'status' }, `${state.name} starts again …`)); return; }
    wait.hidden = !told.waiting;
    wait.replaceChildren(...(told.waiting ? [h('p', { class: 'grow' }, h('b', {}, `${count(told.waiting, 'new setting')} saved. `), `${state.name} uses ${told.waiting === 1 ? 'it' : 'them'} after a short new start${atWork().length ? ', and then goes on reading' : ''}.`),
      h('div', { class: 'row' }, button('Take the last change back', async () => { told = await post('settings/undo'); changed(); draw(); say('Taken back.'); }, 'btn bare'), button('Use now', () => use(wait), 'btn go'))] : []));
    const lost = told.stale.filter((each) => each.lost);
    notices.replaceChildren(...[
      state.went_back && h('div', { class: 'card trouble' }, h('p', {}, `${state.name} couldn’t start with your newest settings, so it went back to the ones before.`)),
      told.stale.length && !told.waiting && h('div', { class: 'card trouble row between' }, h('p', { class: 'grow' }, lost.length ? `${lost.map((each) => each.title).join(', ')} can’t be asked until ${lost.length === 1 ? 'it is' : 'they are'} read again, because another model searches now.` : 'Your new settings change how documents are kept. They count for documents that are read from now on.'),
        button(lost.length ? 'Read again' : 'Read everything again', async () => { const { jobs: more } = await post('read-again'); learn({ jobs: [...state.jobs.filter((each) => !more.some((job) => job.id === each.id)), ...more] }); watch(); location.hash = '#/add'; }, 'btn go')),
    ].filter(Boolean));
  }

  const group = (names, about) => h('div', { class: 'card rule settings' }, names.map((name) => line(name, { ...about, changed })));

  function draw() {
    const words = find.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    if (words.length) {
      const fits = told.settings.filter((each) => { const all = [each.name, own(each.title), own(each.about), each.more, each.less, each.section, ...each.choices.map((choice) => choice.title)].join(' ').toLowerCase(); return words.every((word) => all.includes(word)); });
      fits.sort((a, b) => words.every((word) => b.title.toLowerCase().includes(word)) - words.every((word) => a.title.toLowerCase().includes(word)));
      status.textContent = fits.length ? `${fits.length} of ${told.settings.length} settings match` : 'No setting matches. Try another word.';
      inside.replaceChildren(fits.length ? group(fits.map((each) => each.name), { words: true }) : '');
      return;
    }
    status.textContent = 'Changes are checked and saved at once.';
    if (every) {
      const sections = Object.groupBy ? Object.entries(Object.groupBy(told.settings.filter((each) => !each.job), (each) => each.section)) : [...told.settings.filter((each) => !each.job).reduce((all, each) => all.set(each.section, [...all.get(each.section) ?? [], each]), new Map())];
      inside.replaceChildren(setups(), jobs(first, changed), ...sections.map(([name, them]) => h('section', { class: 'stack' }, h('h2', {}, own(name)), group(them.map((each) => each.name), {}))), more());
    } else inside.replaceChildren(h('div', { class: 'card rule settings' }, told.simple.map((name) => (one(name).job ? model(one(name).job) : line(name, { words: true, changed }))), ...looks(), signIn()));
  }

  const model = (key) => { const job = told.jobs.find((each) => each.key === key); return h('div', { class: 'setting row top' }, h('div', { class: 'setting-words stack tight' }, h('b', {}, own(one({ SEARCH: 'SEARCH_SERVICE' }[key] ?? job.parts.model).title)), h('p', { class: 'soft' }, own(job.about))),
    h('div', { class: 'setting-field stack tight' }, h('p', { class: 'setting-now' }, h('b', {}, own(job.in_use.model)), job.in_use.place && h('span', { class: 'soft' }, `, ${own(job.in_use.place)}`)), h('div', {}, h('a', { class: 'btn', href: `#/settings/all/${key}`, 'aria-label': `Change: ${job.title}` }, 'Change')))); };

  const looks = () => {
    const field = h('select', { id: 'look', 'aria-describedby': 'look-about', onchange: () => { if (field.value === 'dark') localStorage.removeItem('raven-look'); else localStorage.setItem('raven-look', field.value); dispatchEvent(new Event('raven-look')); } }, h('option', { value: 'dark' }, 'Dark'), h('option', { value: 'light' }, 'Light'), h('option', { value: 'system' }, 'Same as this device'));
    field.value = localStorage.getItem('raven-look') || 'dark';
    return [h('div', { class: 'setting row top' }, h('div', { class: 'setting-words stack tight' }, h('label', { for: 'look' }, 'Colours'), h('p', { class: 'soft', id: 'look-about' }, 'Usually dark. It counts for this device, and at once.')), h('div', { class: 'setting-field' }, field))];
  };

  const signIn = () => {
    if (told.autostart === null) return '';
    const wrong = h('p', { class: 'warned', role: 'alert' }), field = h('input', { type: 'checkbox', role: 'switch', class: 'switch', id: 'autostart', checked: told.autostart, 'aria-describedby': 'autostart-about', onchange: async () => { wrong.textContent = ''; try { const { said, on } = await post('autostart', { on: field.checked }); field.checked = told.autostart = on; say(said); } catch (error) { field.checked = told.autostart; wrong.textContent = error.message; } } });
    return h('div', { class: 'setting row top' }, h('div', { class: 'setting-words stack tight' }, h('label', { for: 'autostart' }, 'Start when I sign in'), h('p', { class: 'soft', id: 'autostart-about' }, `${state.name} then runs quietly for chat apps, assistants and your other devices. Usually off.`)), h('div', { class: 'setting-field stack tight' }, field, wrong));
  };

  function setups() {
    const field = h('select', { id: 'setup', onchange: async () => { const chosen = field.value; field.value = ''; if (chosen) preview(chosen, await post('settings/compare', { name: chosen }), 'Use it', redraw); } }, h('option', { value: '' }, 'Choose one'), told.setups.map((each) => h('option', { value: each.name }, each.own ? each.name : `${each.name}, comes with ${state.name}`)));
    const file = h('input', { type: 'file', accept: '.toml,.txt', hidden: true, onchange: async () => { const [chosen] = file.files; file.value = ''; if (!chosen) return; try { preview(chosen.name, await post('settings/compare', { text: await chosen.text() }), 'Use it', redraw); } catch (error) { note.textContent = error.message; } } }), note = h('p', { class: 'warned', role: 'alert' });
    const mine = told.setups.filter((each) => each.own);
    return h('section', { class: 'card stack', 'aria-label': 'Setups' }, h('div', { class: 'row bottom' }, h('div', { class: 'stack tight' }, h('label', { for: 'setup' }, 'Use a setup'), field),
      button('Keep these settings as a setup', () => askFor('Keep these settings', 'Name of the setup', '', async (name) => { told = await post('settings/setups', { name }); redraw(); }, { hint: 'It holds what you changed, but no keys.' })),
      button('Load from a file', () => file.click()), button('Save to a file', async () => saveAs('settings.toml', await (await reach('settings/file')).text())), file), note,
    mine.length ? h('details', {}, h('summary', {}, 'Your setups'), h('ul', { class: 'bare-list rule' }, mine.map((each) => h('li', { class: 'row between' }, each.name, button('Delete', async () => { told = await send('DELETE', `settings/setups/${encodeURIComponent(each.name)}`); redraw(); }, 'btn bare', { 'aria-label': `Delete ${each.name}` }))))) : '',
    h('p', { class: 'soft' }, `A setup holds what differs from the usual values, but never a key. Before you use one, ${state.name} shows what would change.`));
  }

  const more = () => (told.file ? h('p', { class: 'soft' }, 'All of this is kept in ', h('code', {}, told.file), '. You never have to open it.') : '');
  const redraw = () => { changed(); draw(); };

  page.append(h('main', { class: 'main settings-page', id: 'main', tabIndex: -1 }, h('div', { class: 'row between' }, h('h1', { tabIndex: -1 }, 'Settings'),
    h('nav', { class: 'row', 'aria-label': 'How much to show' }, h('a', { class: `btn${every ? '' : ' go'}`, href: '#/settings', 'aria-current': every ? null : 'page' }, 'Simple'), h('a', { class: `btn${every ? ' go' : ''}`, href: '#/settings/all', 'aria-current': every ? 'page' : null }, 'Everything'),
      button('Reset all', async () => preview('Back to the usual values', await post('settings/compare', {}), 'Reset them', redraw), 'btn bare'))),
  notices, h('div', { class: 'stack tight finder' }, h('label', { for: 'find-setting' }, `Find one of the ${told.settings.length} settings`), find), status, inside, wait));
  redraw();
  page.dataset.shown = 'yes';
  if (first) requestAnimationFrame(() => document.getElementById('jobs')?.scrollIntoView());
  return () => {};
}

/** Start the engine again with what was saved. It can answer at another address after that. */
export async function use(beside) {
  if (state.starting) return;
  const words = h('p', { role: 'status' }, `${state.name} starts again …`);
  beside.replaceChildren(words);
  const { settings } = told ?? await get('settings'), port = settings.find((each) => each.name === 'API_PORT').value;
  if (location.port && port !== location.port && state.here) {
    const there = `${location.protocol}//${location.hostname}:${port}/app/#/settings`;
    await api.post('restart');
    words.replaceChildren(`${state.name} starts again at another address: `, h('a', { href: there }, there));
    setTimeout(() => { location.href = there; }, 12000);
    return;
  }
  try { await restart(); } finally { beside.replaceChildren(); dispatchEvent(new HashChangeEvent('hashchange')); }
  say(state.went_back ? `${state.name} couldn’t start with them, and went back to the ones before.` : `${state.name} uses the new settings.`);
}
