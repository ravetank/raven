// Research on the web: from a request in plain words to the sources that you approve, and what they agree on.

import { get, post, send } from './api.js';
import { button, capital, count, dialog, h, later, say, when } from './dom.js';
import { own, refresh, state } from './state.js';

const R = '/v1/research';
const STOPS = [['exact', 'Exact'], ['close', 'Close'], ['related', 'Related'], ['wide', 'Wide']];
const PILES = [['fits', 'Fits'], ['doesn\'t say', 'Doesn’t say'], ['doesn\'t fit', 'Doesn’t fit']];
const KINDS = { maker: 'The maker', manual: 'Manual', review: 'Review', forum: 'Forum', guide: 'Guide', video: 'Video', paper: 'Research paper', news: 'News', code: 'Source code', official: 'Official', shop: 'Shop', other: 'Page' };
const STATES = { question: 'Waits for your answer', ready: 'Not started yet', searching: 'Broke off', stopped: 'Stopped', done: '' };
const at = (id) => `${R}/${encodeURIComponent(id)}`;
const site = (url) => { try { return new URL(url).hostname.replace(/^www\./, ''); } catch { return url; } };
const lines = (text) => text.split(/[\n,]/).map((each) => each.trim()).filter(Boolean);
const link = (url, words) => (/^https?:/.test(url) ? h('a', { href: url, target: '_blank', rel: 'noopener noreferrer' }, words) : words);

export async function show(page, id = '', part = '', ...rest) {
  if (id === 'about') return begin(page, [part, ...rest].filter(Boolean).join('/'));
  if (!id) return begin(page);
  return part === 'claims' ? claims(page, id) : one(page, id);
}

// ── a new one, and the earlier ones ──

async function begin(page, words = '', parent = '') {
  const given = sessionStorage.getItem('raven-research');
  if (given) { sessionStorage.removeItem('raven-research'); ({ words = '', parent = '' } = JSON.parse(given)); }
  const { research: earlier } = await get(R);
  const field = h('textarea', { id: 'wanted', rows: 2, value: words, placeholder: 'Everything about getting the most out of my Tern 3 on version 3.4, not the older Terns', onkeydown: (event) => { if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); form.requestSubmit(); } } });
  const starts = h('textarea', { id: 'starts', rows: 2, placeholder: 'https://example.com/a-good-page', spellcheck: 'false' }), without = h('textarea', { id: 'without', rows: 1, placeholder: 'example.com', spellcheck: 'false' });
  const go = h('button', { class: 'btn go' }, 'Go on'), told = h('p', { role: 'status', class: 'soft' }), wrong = h('p', { role: 'alert', class: 'warned' });
  const form = h('form', { class: 'card ask-box stack', onsubmit: async (event) => {
    event.preventDefault();
    if (!field.value.trim()) { field.focus(); return; }
    go.disabled = true;
    wrong.textContent = '';
    told.textContent = 'Working out what you mean …';
    try { const made = await post(R, { request: field.value.trim(), starts: lines(starts.value), without: lines(without.value), parent }); location.hash = `#/research/${encodeURIComponent(made.id)}`; } catch (error) { wrong.textContent = error.message; told.textContent = ''; go.disabled = false; }
  } }, h('label', { for: 'wanted' }, 'Say it in your own words'), field,
  h('details', {}, h('summary', {}, 'Begin from pages that you know, or leave sites out'), h('div', { class: 'columns' }, h('div', { class: 'stack tight' }, h('label', { for: 'starts' }, 'Begin with these pages'), starts), h('div', { class: 'stack tight' }, h('label', { for: 'without' }, 'Leave these sites out'), without))),
  wrong, h('div', { class: 'row between' }, told, go));
  const list = h('ul', { class: 'card rule' }), old = h('section', { class: 'stack' }, h('h2', {}, 'Earlier research'), list);
  const fill = () => {
    old.hidden = !earlier.length;
    list.replaceChildren(...earlier.map((each) => h('li', { class: 'row between' }, h('a', { class: 'pick grow', href: `#/research/${encodeURIComponent(each.id)}` }, h('b', {}, each.about || each.request), h('span', { class: 'soft' }, [when(each.started, false), count(each.pages, 'page'), STATES[each.state]].filter(Boolean).join(', '))),
      button('Delete', () => { const made = dialog('Delete this research?', [h('p', {}, `“${each.about || each.request}”, with the ${count(each.pages, 'page')} that it read. What you put in a collection stays there. This can’t be undone.`), h('div', { class: 'row' }, button('Delete it', async () => { await send('DELETE', at(each.id)); earlier.splice(earlier.indexOf(each), 1); made.close(); fill(); say('Deleted.'); }, 'btn go'), h('button', { type: 'button', class: 'btn', onclick: () => made.close() }, 'Keep it'))]); }, 'btn bare', { 'aria-label': `Delete ${each.about || each.request}` }))));
  };
  fill();
  page.append(h('main', { class: 'main', id: 'main', tabIndex: -1 }, h('h1', { tabIndex: -1 }, 'What do you want to know more about?'),
    h('p', { class: 'soft' }, state.offline ? `Research needs the web, and ${state.name} is set to stay offline.` : `${state.name} searches the web, reads the pages, and shows which ones fit and why. Nothing gets into a collection before you say so.`), form, old));
  field.focus();
}

/** Go to a new research with these words in the field. */
export function lookInto(words, parent = '') {
  sessionStorage.setItem('raven-research', JSON.stringify({ words, parent }));
  if (location.hash === '#/research') dispatchEvent(new HashChangeEvent('hashchange')); else location.hash = '#/research';
}

// ── one piece of research ──

async function one(page, id) {
  let now = await get(at(id)), pile = 'fits', ended = false, timer = 0, into = '', newName = now.subject.about;
  const main = h('main', { class: 'main', id: 'main', tabIndex: -1 }), side = h('aside', { class: 'proof topics', 'aria-label': 'Side topics', hidden: true });
  page.append(main, side);
  const take = (news) => { now = news; draw(); follow(); };
  const act = (path, body) => async () => take(await post(`${at(id)}/${path}`, body));

  function follow() {
    clearTimeout(timer);
    if (ended || !now.busy) return;
    timer = setTimeout(async () => {
      const before = now.busy;
      try { now = await get(at(id)); } catch { follow(); return; }
      if (ended) return;
      if (before && !now.busy) { draw(); say('Done.'); } else progress();
      follow();
    }, 1000);
  }

  const doing = h('p', { role: 'status' }), log = h('ul', { class: 'bare-list soft small log' }), counted = h('p', { class: 'soft' });
  function progress() {
    doing.textContent = now.doing ? `${now.doing[0].toUpperCase()}${now.doing.slice(1)} …` : '';
    log.replaceChildren(...now.progress.slice(-6).map((each) => h('li', { class: 'cut' }, own(each))));
    const read = Object.values(now.piles).flat().length;
    counted.textContent = [count(now.searches.length, 'search', 'searches'), `${count(read, 'page')} read`, now.refused.length && `${now.refused.length} refused`, now.spent ? `$${now.spent.toFixed(3)} of at most $${now.limit.toFixed(2)}` : ''].filter(Boolean).join(', ');
  }

  function understood() {
    const { subject } = now, fact = (name, words) => words && h('div', {}, h('dt', { class: 'soft' }, name), h('dd', {}, words));
    return h('section', { class: 'card stack' }, h('h2', {}, `Here is what ${state.name} understood`), h('dl', { class: 'columns facts-list' }, fact('About', subject.about), fact('You want to know', subject.wants),
      subject.limits.map((each) => fact(each.name[0].toUpperCase() + each.name.slice(1), each.value)), fact('Never include', subject.without.join(', ')), fact('Kinds of source', subject.kinds.map((each) => KINDS[each] ?? each).join(', ')), fact('Sites that you named', subject.sites.join(', '))),
    now.state === 'ready' && h('div', {}, button('That isn’t what I mean', () => lookInto(subject.request), 'btn bare')));
  }

  async function ready() {
    const cost = await get(`${R}/cost`);
    return h('div', { class: 'card row between' }, h('div', { class: 'grow' }, h('p', {}, h('b', {}, cost.service ? `Up to ${count(cost.searches, 'search', 'searches')} with ${cost.service}.` : 'No search service is chosen.')), h('p', { class: 'soft' }, cost.service ? own(cost.said) : [`${state.name} then only follows links from the pages that you name. `, h('a', { href: '#/settings/all/SEARCH' }, 'Choose a search service')])),
      button('Find sources', act('start'), 'btn go'));
  }

  function question() {
    const { subject } = now, field = h('input', { type: 'text', id: 'answer', autocomplete: 'off' });
    const reply = (words) => async () => { if (words()) take(await post(`${at(id)}/answer`, { answer: words() })); };
    return h('section', { class: 'card stack' }, h('h2', {}, 'One question first'), h('p', { class: 'lead' }, subject.question), h('div', { class: 'row' }, subject.choices.map((each) => button(each, reply(() => each)))),
      h('form', { class: 'row bottom', onsubmit: async (event) => { event.preventDefault(); await reply(() => field.value.trim())(); } }, h('div', { class: 'stack tight grow' }, h('label', { for: 'answer' }, 'Or in your own words'), field), h('button', { class: 'btn' }, 'Answer')));
  }

  const why = (each) => { const [first, ...others] = each.why; return first ? [h('p', {}, `${{ fits: 'It fits: ', "doesn't fit": 'It doesn’t fit: ' }[pile] ?? ''}${own(first.reason)}`, first.words && [' ', h('mark', {}, `“${first.words}”`)]), others.filter((one) => one.words).slice(0, 2).map((one) => h('p', { class: 'soft' }, `${capital(own(one.reason))} `, h('span', {}, `“${one.words}”`)))] : ''; };

  function sources() {
    const them = now.piles[pile];
    return h('div', { class: 'stack' }, h('div', { class: 'row', role: 'group', 'aria-label': 'Piles' }, PILES.map(([key, words]) => h('button', { type: 'button', class: `btn${key === pile ? ' go' : ''}`, 'aria-pressed': String(key === pile), onclick: () => { pile = key; draw(); } }, `${words}, ${now.piles[key].length}`))),
      them.length ? h('ul', { class: 'card rule' }, them.map((each) => h('li', { class: 'row top source' }, h('div', { class: 'stack tight grow-wide' }, h('h3', {}, link(each.url, each.title || each.url)), h('p', { class: 'soft' }, [KINDS[each.sort] ?? '', site(each.url), when(each.changed || each.published, false)].filter(Boolean).join(', ')), why(each), each.collected && h('p', {}, h('span', { class: 'tag' }, `In ${state.collections.find((one) => one.name === each.collected)?.title ?? each.collected}`))),
        h('div', { class: 'row tight' }, button('More like this', act('more-like', { url: each.url }), 'btn bare', { disabled: now.busy, 'aria-label': `More like this: ${each.title}` }), button('Remove', async () => { take(await post(`${at(id)}/remove`, { url: each.url })); const undo = h('div', { class: 'row card between', role: 'status' }, h('p', { class: 'grow' }, `${each.title} is removed. Later research leaves it out too.`), button('Undo', act('bring-back', { url: each.url }), 'btn bare')); main.querySelector('.piles')?.prepend(undo); }, 'btn', { 'aria-label': `Remove ${each.title}` }))))) : h('p', { class: 'card soft' }, pile === 'fits' ? 'No page fits at this setting. Try a wider one, or look under “Doesn’t say”.' : 'None.'));
  }

  function collecting() {
    const fits = now.piles.fits.filter((each) => !each.collected);
    const field = h('select', { id: 'collect-into', onchange: () => { into = field.value; name.parentElement.hidden = field.value !== ''; } }, h('option', { value: '' }, 'A new collection'), state.collections.map((each) => h('option', { value: each.name }, each.title)));
    field.value = into;
    const name = h('input', { type: 'text', id: 'collect-name', value: newName, maxLength: 120, oninput: () => { newName = name.value; } }), told = h('p', { role: 'status', class: 'soft' });
    return h('section', { class: 'card stack' }, h('div', { class: 'row bottom' }, h('div', { class: 'stack tight' }, h('label', { for: 'collect-into' }, 'Put them into'), field), h('div', { class: 'stack tight new-name', hidden: into !== '' }, h('label', { for: 'collect-name' }, 'Its name'), name),
      button(fits.length ? `Collect ${count(fits.length, 'source')}` : 'All of them are collected', async () => {
        told.textContent = 'Saving the pages and making them searchable …';
        const done = await post(`${at(id)}/collect`, { collection: into || newName.trim() || now.subject.about, urls: fits.map((each) => each.url) });
        await refresh();
        take(await get(at(id)));
        const line = main.querySelector('.collected');
        line.replaceChildren(h('p', {}, `${count(done.saved.length, 'page')} can be asked about now, in ${state.collections.find((each) => each.name === done.collection)?.title ?? done.collection}.${Object.keys(done.missed).length ? ` ${count(Object.keys(done.missed).length, 'page')} couldn’t be saved.` : ''}`), h('a', { class: 'btn', href: `#/library/${encodeURIComponent(done.collection)}` }, 'Open it'));
        line.hidden = false;
      }, 'btn go', { disabled: !fits.length || now.busy })), told, h('div', { class: 'collected row between', hidden: true, role: 'status' }));
  }

  function rules() {
    const field = h('input', { type: 'text', id: 'never', autocomplete: 'off', placeholder: 'Tern 2' }), never = now.rules.filter((each) => each.never), others = now.rules.filter((each) => !each.never);
    return h('details', {}, h('summary', {}, `What always holds${now.rules.length ? `, ${now.rules.length}` : ''}`), h('div', { class: 'stack' }, h('ul', { class: 'bare-list rule' }, [...others, ...never].map((each) => h('li', { class: 'row between' }, each.never ? `Never ${each.value}` : `${each.name}: ${each.value}`, button('Drop it', async () => take(await send('DELETE', `${at(id)}/rules?${new URLSearchParams({ key: each.key })}`)), 'btn bare', { 'aria-label': `Drop ${each.value}` })))),
      h('form', { class: 'row bottom', onsubmit: async (event) => { event.preventDefault(); if (field.value.trim()) take(await post(`${at(id)}/rules`, { value: field.value.trim(), never: true })); } }, h('div', { class: 'stack tight grow' }, h('label', { for: 'never' }, 'Never include'), field), h('button', { class: 'btn', disabled: now.busy }, 'Add'))));
  }

  function topics() {
    side.hidden = !Object.values(now.piles).flat().length || now.busy && !now.topics;
    side.replaceChildren(h('h2', {}, 'You didn’t ask, but'), ...(now.topics?.length ? now.topics.map((each) => h('div', { class: 'card stack' }, h('h3', {}, each.topic), each.hunch && h('p', {}, h('span', { class: 'tag' }, 'A hunch')), h('p', {}, own(each.why)), each.hunch ? h('p', { class: 'soft' }, 'No page led here. It is the model’s own idea.') : h('details', {}, h('summary', {}, 'What shows it'), h('ul', { class: 'bare-list rule' }, each.evidence.map((one) => h('li', { class: 'line' }, h('p', {}, own(one.reason)), (one.where ?? []).slice(0, 3).map((place) => h('p', { class: 'soft' }, place.words && h('span', {}, `“${place.words}” `), place.document)))))),
      h('div', {}, button('Look into it', () => lookInto(each.search || each.topic, id), 'btn')))) : [h('p', { class: 'soft' }, now.topics ? 'Nothing stood out beside what you asked for.' : 'Side topics that these pages point to, and that you may not know of.'), !now.topics && button('Suggest some', act('topics'), 'btn', { disabled: now.busy })]),
    now.piles.fits.length > 1 ? h('a', { class: 'btn', href: `#/research/${encodeURIComponent(id)}/claims` }, 'See what the sources agree on') : '');
  }

  const restrict = later(async (stop) => { take(await post(`${at(id)}/strictness`, { stop })); }, 0);
  async function draw() {
    const { subject } = now, all = Object.values(now.piles).flat(), found = all.length > 0;
    const busyNow = now.busy && h('section', { class: 'card stack' }, h('div', { class: 'row between' }, h('div', { class: 'grow' }, doing, counted), button('Stop', act('stop'), 'btn')), h('progress', { class: 'bar', 'aria-label': 'It is working' }), log);
    const head = found ? `${count(now.piles.fits.length, 'source')} ${now.piles.fits.length === 1 ? 'fits' : 'fit'}: ${subject.about}` : subject.about;
    const parts = [h('nav', { 'aria-label': 'Back' }, h('a', { href: '#/research' }, 'All research')), h('h1', { tabIndex: -1 }, head), now.error && h('p', { class: 'card trouble', role: 'alert' }, own(now.error)), now.note && !now.error && h('p', { class: 'card' }, own(now.note)), busyNow];
    if (now.state === 'question') parts.push(question());
    else if (!found && !now.busy) parts.push(understood(), await ready());
    else if (!found) parts.push(understood());
    else {
      parts.push(now.state === 'stopped' && !now.busy && h('div', { class: 'card row between' }, h('p', { class: 'grow' }, 'This stopped before it was through.'), button('Go on', act('start'), 'btn')), collecting(),
        now.stops.exact && h('section', { class: 'card stack', 'aria-label': 'How strict to be' }, h('div', { class: 'row between' }, h('h2', {}, `How strict should ${state.name} be?`), h('p', { class: 'soft' }, 'This sorts again what was read. It doesn’t search again.')),
          h('div', { class: 'stops', role: 'group', 'aria-label': 'Strictness' }, STOPS.map(([key, words]) => h('button', { type: 'button', class: `btn${now.stop === key ? ' go' : ''}`, 'aria-pressed': String(now.stop === key), 'data-stop': key, onclick: () => restrict(key) }, words))), h('p', { class: 'lead' }, now.stops[now.stop]), rules()),
        h('section', { class: 'stack piles', 'aria-label': 'Sources' }, sources()),
        now.refused.length ? h('details', { class: 'card' }, h('summary', {}, `${count(now.refused.length, 'page')} refused ${state.name}`), h('p', { class: 'soft' }, `${state.name} never tries to get round a refusal. You can open these yourself, and add what you save.`), h('ul', { class: 'bare-list rule' }, now.refused.map((each) => h('li', { class: 'line' }, link(each.url, each.url), h('p', { class: 'soft' }, own(each.why ?? '')))))) : '',
        h('details', { class: 'card' }, h('summary', {}, `How ${state.name} looked for them`), understood(), h('ul', { class: 'bare-list rule' }, now.searches.map((each) => h('li', { class: 'line' }, h('b', {}, each.words), each.why && h('p', { class: 'soft' }, each.why))))));
    }
    if (ended) return;
    const focused = document.activeElement?.dataset?.stop;
    main.replaceChildren(...parts.filter(Boolean));
    if (focused) main.querySelector(`[data-stop=${focused}]`)?.focus();
    progress();
    topics();
  }
  await draw();
  follow();
  return () => { ended = true; clearTimeout(timer); };
}

// ── what the sources agree on ──

async function claims(page, id) {
  let now = await get(at(id)), ended = false, timer = 0;
  const main = h('main', { class: 'main', id: 'main', tabIndex: -1 });
  page.append(main);
  const about = (url) => Object.values(now.piles).flat().find((each) => each.url === url);
  const who = (each) => { const source = about(each.source); return h('p', { class: 'soft' }, link(each.source, source?.title ?? site(each.source)), `, ${site(each.source)}${each.date ? `, ${when(each.date, false)}` : ''}${each.version ? `, for ${each.version}` : ''}`); };
  const answer = (them) => h('div', { class: 'stack tight half' }, h('p', { class: 'lead' }, them[0].answer), them.slice(0, 4).map((each) => [h('p', {}, h('mark', {}, `“${each.words}”`)), who(each)]));

  function draw() {
    const found = now.findings, of = (name) => (found ?? []).filter((each) => each.state === name);
    const simple = (title, them, words) => them.length ? h('section', { class: 'card stack' }, h('h2', {}, title), words && h('p', { class: 'soft' }, words), h('ul', { class: 'bare-list rule' }, them.map((each) => h('li', { class: 'line stack tight' }, h('h3', {}, each.question), answer(each.answers[0]))))) : '';
    main.replaceChildren(...[h('nav', { 'aria-label': 'Back' }, h('a', { href: `#/research/${encodeURIComponent(id)}` }, 'Back to the sources')), h('div', { class: 'stack' }, h('h1', { tabIndex: -1 }, 'Where the sources agree, and where they don’t'), h('p', { class: 'soft' }, `${state.name} can’t promise that a claim is true. It shows who says it. Copies of one text count once.`)),
      now.error && h('p', { class: 'card trouble', role: 'alert' }, own(now.error)),
      now.busy ? h('section', { class: 'card stack' }, h('p', { role: 'status' }, `${now.doing[0].toUpperCase()}${now.doing.slice(1)} …`), h('progress', { class: 'bar', 'aria-label': 'It is working' })) : h('div', { class: 'row' }, button(found ? 'Compare again' : 'Compare what they claim', async () => { now = await post(`${at(id)}/claims`); draw(); follow(); }, found ? 'btn' : 'btn go'), !found && h('p', { class: 'soft grow' }, 'Your model reads every page that fits, which takes a while.')),
      of('disputed').length ? h('section', { class: 'stack' }, h('h2', {}, 'Disputed'), of('disputed').map((each) => h('div', { class: 'card stack trouble-soft' }, h('h3', {}, each.question), h('div', { class: 'row wide top' }, each.answers.map(answer))))) : '',
      simple('Agreed by independent sources', of('agreed')), simple('Said by one source only', of('single source')), found && !found.length ? h('p', { class: 'card' }, 'These pages make no claims that can be compared.') : ''].filter(Boolean));
  }
  function follow() { clearTimeout(timer); if (!ended && now.busy) timer = setTimeout(async () => { try { now = await get(at(id)); } catch { /* it is tried again */ } if (!ended) { if (!now.busy) { draw(); say('Done.'); } follow(); } }, 1000); }
  draw();
  follow();
  return () => { ended = true; clearTimeout(timer); };
}
