// The first start: which model writes, which documents, and the first question.

import { get, post } from './api.js';
import { button, complain, count, h, say } from './dom.js';
import { learn, refresh, state, watch } from './state.js';

const sleep = (time) => new Promise((done) => { setTimeout(done, time); });

/** Do something as soon as no new start is going on, also when one begins right in the middle of it. */
export async function patient(work) {
  for (;;) {
    while (state.starting) await sleep(200);
    try { return await work(); } catch (error) { if (error.code !== 'away' || !state.starting) throw error; }
  }
}

/** Start the engine again and wait until the new one answers. The old one may still do so for a moment. */
export async function restart() {
  const { run } = state;
  state.starting = true;
  try {
    await post('restart');
    for (let tries = 0; tries < 200; tries += 1) {
      await sleep(700);
      try { if ((await refresh({ silent: true })).run !== run) return; } catch (error) { if (error.code !== 'away') throw error; }
    }
  } finally { state.starting = false; }
  throw Object.assign(new Error(`${state.name} doesn’t answer after its new start. Close it and open it again.`), { code: 'away' });
}

export async function show(page) {
  const model = h('div', { class: 'stack' }), left = h('p', { class: 'soft' }, `${state.name} looks for one on this computer …`);
  let choice = null, ended = false;

  const ready = h('p', { role: 'status' });
  const step2 = h('div', { class: 'row' }, h('a', { class: 'btn', href: '#/add' }, 'Choose files or a folder'), button('Try it with example documents', async () => { const job = await post('examples'); learn({ jobs: [...state.jobs, job] }); watch(); location.hash = '#/add'; }, 'btn bare'));

  function option({ title, about, leaves, fields = null, value, off = false }) {
    const box = h('input', { type: 'radio', name: 'model', disabled: off, onchange: () => { choice = value; leaving.textContent = leaves; for (const each of model.querySelectorAll('.fields')) each.hidden = !each.previousElementSibling?.querySelector('input')?.checked; } });
    return h('div', { class: 'stack' }, h('label', { class: 'option' }, box, h('span', {}, h('b', {}, title), h('br'), h('span', { class: 'soft' }, about))), fields && h('div', { class: 'fields stack', hidden: true }, fields));
  }
  const leaving = h('span', {}, 'nothing yet. Pick one, and it stands here.');
  const input = (id, label, kind = 'text', placeholder = '') => { const field = h('input', { type: kind, id, placeholder, autocomplete: 'off', spellcheck: 'false' }); return [h('div', {}, h('label', { for: id }, label), field), field]; };
  const HERE = 'nothing. Your documents, your questions and the answers all stay here.';
  const OUT = (host) => `your questions, and the passages that fit them. They go to ${host}. The documents themselves stay here.`;

  async function look() {
    let found;
    try { found = await get('setup'); } catch (error) { complain(error, model); return; }
    if (ended) return;
    if (found.work.state === 'running') { follow(); return; }
    const parts = [];
    const missing = found.embedder_problem && !found.ollama;
    if (missing) {
      parts.push(h('div', { class: 'card stack trouble' }, h('h3', {}, 'One free program is needed first: Ollama'), h('p', {}, `It runs the small model that ${state.name} searches with, on this computer. Install it, start it, and look again.`),
        h('div', { class: 'row' }, h('a', { class: 'btn go', href: 'https://ollama.com/download', target: '_blank', rel: 'noopener' }, 'Get Ollama'), button('Look again', look))));
    }
    const servers = found.servers.filter((each) => each.models.length || each.wants_key);
    left.textContent = servers.length ? `${state.name} found ${count(servers.length, 'program')} on this computer that can.` : `${state.name} found none on this computer yet.`;
    for (const [i, each] of servers.entries()) {
      const many = each.models.length > 1 && each.name !== 'TabbyAPI';
      const pick = many && h('select', { id: `m${i}` }, [...each.models].map((one) => h('option', {}, one)));
      if (pick && each.models.includes(found.now.model)) pick.value = found.now.model;
      const [keyRow, key] = each.wants_key ? input(`k${i}`, `The key of ${each.name}`, 'password') : [];
      parts.push(option({ title: each.models.length === 1 ? `Use ${each.models[0]} on ${each.name}` : `Use ${each.name}`, about: each.wants_key ? 'Found running here. It wants its key.' : `Found running here${many ? `, with ${count(each.models.length, 'model')}` : ''}.`,
        leaves: each.outside ? OUT(new URL(each.url).host) : HERE, fields: [many && h('div', {}, h('label', { for: `m${i}` }, 'Model'), ' ', pick), keyRow].filter(Boolean), off: Boolean(missing),
        value: () => ({ url: each.url, model: many ? pick.value : each.models.length === 1 && each.name !== 'TabbyAPI' ? each.models[0] : '', key: key?.value ?? '' }) }));
    }
    const { suggested } = found;
    parts.push(option({ title: `Let ${state.name} fetch one that fits this computer`, about: found.ollama || missing ? `${suggested.name}, a download of ${suggested.size} GB${suggested.card ? `, for your graphics card with ${suggested.card} GB` : '. Without a larger graphics card it answers slowly'}.` : 'For this, Ollama has to run.',
      leaves: 'nothing. The download comes in, and after that it works without the internet.', off: !found.ollama, value: () => ({ fetch: suggested.name }) }));
    const [urlRow, url] = input('paid-url', 'Its address', 'text', 'https://api.example.com/v1'), [nameRow, name] = input('paid-model', 'Model'), [paidRow, paid] = input('paid-key', 'Your key', 'password');
    parts.push(option({ title: 'Use a paid service with my own key', about: 'Good answers without a graphics card. Any service that speaks like OpenAI’s does.', leaves: OUT('the service you choose'), fields: [urlRow, nameRow, paidRow], off: Boolean(missing),
      value: () => { if (!url.value.trim() || !name.value.trim()) { (url.value.trim() ? name : url).focus(); throw Object.assign(new Error('Give the address of the service and the name of the model.'), { code: 'missing' }); } return { url: url.value.trim().replace(/\/+$/, ''), model: name.value.trim(), key: paid.value.trim() }; } }));
    const go = button('Use this one', async () => { if (!choice) throw Object.assign(new Error('Pick one first.'), { code: 'none' }); await post('setup', choice()); await follow(); }, 'btn go');
    model.replaceChildren(...parts, h('p', { role: 'status' }, h('b', {}, 'What leaves this computer: '), leaving), h('div', {}, go));
    if (state.ready && !found.now.problem && !found.embedder_problem) done(found);
  }

  function done(found) {
    ready.replaceChildren(h('span', { class: 'tag' }, `Ready: ${found?.now.model || 'the loaded model'} writes the answers`));
  }

  async function follow() {
    const words = h('p', {}), bar = h('progress', { class: 'bar', max: 100, 'aria-label': 'How far it is' });
    model.replaceChildren(h('div', { class: 'card stack', role: 'status' }, words, bar));
    for (;;) {
      let work;
      try { ({ work } = await get('setup')); } catch (error) { if (error.code !== 'away') throw error; work = {}; }
      if (ended) return;
      if (work.state === 'running') { words.textContent = `${work.doing} …${work.part ? ` ${work.part} percent` : ''}`; if (work.part) bar.value = work.part; else bar.removeAttribute('value'); await sleep(1000); continue; }
      if (work.state === 'failed') { choice = null; await look(); complain(Object.assign(new Error(work.problem), { code: 'setup' }), model); return; }
      break;
    }
    words.textContent = `${state.name} starts again with your choice …`;
    bar.removeAttribute('value');
    await restart();
    const [found, { problems }] = [await get('setup'), await get('problems')];
    if (problems.length) { choice = null; await look(); complain(Object.assign(new Error(problems.join(' ')), { code: 'setup' }), model); return; }
    done(found);
    model.replaceChildren(h('p', {}, 'That works. You can change it at any time in the settings.'));
    say('Ready.');
    step2.querySelector('a').focus();
  }

  page.append(h('main', { class: 'main welcome', id: 'main', tabIndex: -1 }, h('div', { class: 'stack' }, h('p', { class: 'brand welcome-brand' }, h('img', { src: '/app/files/icons/bird-small.svg', alt: '', width: 61, height: 61 }), h('span', {}, state.name)),
    h('h1', { tabIndex: -1 }, 'Ask your own documents, and see the words that prove the answer'), h('p', { class: 'intro' }, 'Three steps, and you can ask your first question.')),
  h('ol', { class: 'card rule bare-list steps' },
    h('li', {}, h('div', {}, h('h2', {}, '1. The model that writes answers'), left, ready), model),
    h('li', {}, h('div', {}, h('h2', {}, '2. Your documents'), h('p', { class: 'soft' }, 'PDF, Word, text, pictures of pages, and links to websites and videos.')), step2),
    h('li', {}, h('div', {}, h('h2', {}, '3. Your first question'), h('p', { class: 'soft' }, 'You can ask as soon as the first document has been read.')), h('div', { class: 'row' }, h('a', { class: 'btn go', href: '#/' }, 'Ask'), h('a', { class: 'btn bare', href: '#/library' }, 'Go to the library'))))));
  document.body.classList.add('starting');
  look();
  return () => { ended = true; document.body.classList.remove('starting'); };
}
