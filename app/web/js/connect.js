// What leaves this computer, and what may reach the collections: chat apps, AI assistants, phones and other computers.

import { get, post, send } from './api.js';
import { button, copy, count, dialog, h, say, when } from './dom.js';
import { learn, own, refresh, state } from './state.js';

const paste = (words, about, block = false) => h('div', { class: 'paste' }, h(block ? 'pre' : 'code', block ? { tabIndex: 0, 'aria-label': about } : {}, words), button('Copy', async () => { await copy(words); say('Copied.'); }, 'btn', { 'aria-label': `Copy ${about}` }));

/** A QR code as a picture: dark squares on a light ground, with room around them, which cameras need. */
function drawn(rows, words) {
  const NS = 'http://www.w3.org/2000/svg', size = rows.length + 8, svg = document.createElementNS(NS, 'svg'), path = document.createElementNS(NS, 'path');
  for (const [name, value] of Object.entries({ class: 'qr', viewBox: `0 0 ${size} ${size}`, role: 'img', 'aria-label': words, 'shape-rendering': 'crispEdges' })) svg.setAttribute(name, value);
  path.setAttribute('d', rows.flatMap((row, y) => [...row].map((dark, x) => (dark === '1' ? `M${x + 4} ${y + 4}h1v1h-1z` : ''))).join(''));
  path.setAttribute('fill', '#000');
  svg.append(path);
  return svg;
}

const usePending = () => (state.waiting ? h('div', { class: 'row card between waiting' }, h('p', { class: 'grow' }, h('b', {}, `${count(state.waiting, 'new setting')} saved. `), `${state.name} uses ${state.waiting === 1 ? 'it' : 'them'} after a short new start.`), button('Use now', async (event) => { const { use } = await import('./settings.js'); await use(event.target.closest('.waiting')); }, 'btn go')) : '');

export async function show(page) {
  let now = await get('connections'), ended = false;
  const main = h('main', { class: 'main', id: 'main', tabIndex: -1 });
  page.append(main);

  async function set(name, value) {
    await post('settings', { changes: { [name]: value } });
    await refresh();
    now = await get('connections');
    draw();
  }
  const toggle = (id, words, about, on, work, off = false) => {
    const field = h('input', { type: 'checkbox', role: 'switch', class: 'switch', id, checked: on, disabled: off, 'aria-describedby': `${id}-about`, onchange: async () => { wrong.textContent = ''; try { await work(field.checked); document.getElementById(id)?.focus(); } catch (error) { field.checked = !field.checked; wrong.textContent = error.message; } } }), wrong = h('p', { class: 'warned', role: 'alert' });
    return h('div', { class: 'row between top' }, h('div', { class: 'stack tight grow-wide' }, h('label', { for: id }, h('b', {}, words)), h('p', { class: 'soft', id: `${id}-about` }, about), wrong), field);
  };

  const leaves = () => h('section', { class: 'card stack' }, h('h2', {}, 'What leaves this computer with your settings'),
    now.leaves.length ? h('div', { class: 'scroll', tabIndex: 0, role: 'region', 'aria-label': 'What leaves this computer' }, h('table', {}, h('thead', {}, h('tr', {}, ['What', 'To whom', 'Because of'].map((each) => h('th', { scope: 'col' }, each)))),
      h('tbody', {}, now.leaves.map((each) => h('tr', {}, h('td', {}, each.what.replace(/,$/, '')), h('td', {}, each.to), h('td', {}, h('a', { href: `#/settings/all/${each.setting}` }, own(each.because)))))))) : h('p', {}, `Your documents, your questions and the answers stay ${now.stays}.`),
    now.on_the_web && h('p', { class: 'soft' }, now.on_the_web),
    toggle('offline', 'Stay offline', 'Opens no connection to the internet at all. Servers in your own network go on working, and the models have to be on this computer already.', now.offline_next, (on) => set('OFFLINE', on)));

  function apps() {
    if (!now.by_hand) return h('p', { class: 'card' }, `Chat apps, assistants and phones are connected on the computer that ${state.name} runs on.`);
    const address = `http://localhost:${now.port}/v1`;
    return h('section', { class: 'card stack' }, h('h2', {}, 'Chat apps on this computer'), h('p', {}, 'In Open WebUI, SillyTavern, RisuAI or any app that takes an OpenAI address, paste this. Where it wants a key, any word will do.'), paste(address, 'the address for chat apps'),
      h('p', { class: 'soft' }, 'Each collection shows up there as a model that you can pick, and “all” searches them all. An app in a container counts as another computer.'));
  }

  function choose(one) {
    const boxes = state.collections.map((each) => h('input', { type: 'checkbox', value: each.name, checked: !one.only || one.only.includes(each.name) })), wrong = h('p', { class: 'warned', role: 'alert' });
    const all = h('input', { type: 'checkbox', checked: !one.only, onchange: () => { for (const box of boxes) { box.disabled = all.checked; if (all.checked) box.checked = true; } } });
    for (const box of boxes) box.disabled = all.checked;
    const made = dialog(`What ${one.title} may search`, [h('div', { class: 'shows' }, h('label', {}, all, h('b', {}, 'Everything, also what you add later')), boxes.map((box, n) => h('label', {}, box, state.collections[n].title))),
      h('p', { class: 'soft' }, 'This chooses what it is shown, and counts at once. It isn’t a lock: any program on this computer can ask for everything.'), wrong,
      h('div', { class: 'row' }, h('button', { type: 'button', class: 'btn go', onclick: async () => { try { now = await send('PUT', `connections/assistants/${one.key}`, { only: all.checked ? null : boxes.filter((box) => box.checked).map((box) => box.value) }); made.close(); draw(); say('Saved.'); } catch (error) { wrong.textContent = error.message; } } }, 'Save'), h('button', { type: 'button', class: 'btn', onclick: () => made.close() }, 'Cancel'))]);
  }

  function assistants() {
    if (!now.by_hand) return '';
    const { by_hand: hand } = now, titles = (names) => names.map((name) => state.collections.find((each) => each.name === name)?.title ?? name).join(', ');
    const link = (one, connected) => async () => { const news = await post(`connections/assistants/${one.key}`, { connected }); now = news; draw(news.said); say(connected ? 'Connected.' : 'Disconnected.'); };
    return h('section', { class: 'card stack' }, h('h2', {}, 'AI assistants'), h('p', {}, 'An assistant that speaks MCP can search your collections by itself, and quote them with their sources. It can only read. One that runs on the internet sends what it finds to its maker.'),
      now.assistants.length ? h('ul', { class: 'bare-list rule' }, now.assistants.map((one) => h('li', { class: 'row between' }, h('div', { class: 'grow-wide' }, h('h3', {}, one.title), h('p', { class: one.trouble ? 'warned' : 'soft' }, one.trouble || (one.connected ? `Can search ${one.only ? titles(one.only) : 'everything'}. ${one.last ? `Last asked ${when(one.last)}.` : 'Hasn’t asked anything yet.'}` : 'Found on this computer.'))),
        one.trouble ? '' : one.connected ? h('div', { class: 'row tight' }, one.moved && button('Bring up to date', link(one, true), 'btn', { 'aria-label': `Bring ${one.title} up to date` }), button('Change', () => choose(one), 'btn bare', { 'aria-label': `Change what ${one.title} may search` }), button('Disconnect', link(one, false), 'btn bare', { 'aria-label': `Disconnect ${one.title}` })) : button('Connect', link(one, true), 'btn go', { 'aria-label': `Connect ${one.title}` })))) : '',
      h('details', {}, h('summary', {}, now.assistants.length ? 'Any other assistant' : 'How to connect one'), h('div', { class: 'stack' },
        hand.commands.map((each) => h('div', { class: 'stack tight' }, h('h3', {}, `${each.title}, in a terminal`), paste(each.line, `the command for ${each.title}`))),
        h('div', { class: 'stack tight' }, h('h3', {}, 'One that asks for an address'), paste(hand.address, 'the address for assistants')),
        h('div', { class: 'stack tight' }, h('h3', {}, 'One that starts a program, in its settings'), paste(hand.program, 'the settings for assistants', true)))),
      h('p', { class: 'soft' }, `${state.name} has to be running when an assistant asks. `, h('a', { href: '#/settings' }, 'Start it when you sign in')));
  }

  function phones() {
    if (!now.by_hand) return '';
    const about = now.open === now.open_next ? (now.open ? `On. Every device in your network can reach ${state.name}, and needs its key.` : `Off. Only this computer can reach ${state.name}.`) : now.open_next ? 'On after the next start.' : 'Off after the next start.';
    const inside = h('div', { class: 'stack' });
    if (now.open) {
      get('connections/phones').then((told) => { if (!ended) device(inside, told); }).catch((error) => { inside.replaceChildren(h('p', { class: 'warned' }, error.message)); });
    }
    return h('section', { class: 'card stack' }, h('h2', {}, 'Phones and other computers'), toggle('network', 'Reach it from your home network', now.host_set_outside ? 'The variable RAVEN_HOST sets this, so it can’t be changed here.' : about, now.open_next, (on) => set('API_HOST', on ? '0.0.0.0' : '127.0.0.1'), now.host_set_outside), inside);
  }

  function device(inside, told) {
    const key = h('code', {}, `•••• ${told.key.slice(-4)}`), shown = button('Show', () => { const hidden = shown.textContent === 'Show'; key.textContent = hidden ? told.key : `•••• ${told.key.slice(-4)}`; shown.textContent = hidden ? 'Hide' : 'Show'; }, 'btn bare', { 'aria-label': 'Show or hide the key' });
    inside.replaceChildren(told.address ? h('div', { class: 'row wide top' }, told.code.length ? drawn(told.code, 'A code with the address and the key, for the camera of a phone') : '', h('div', { class: 'stack half' },
      h('p', {}, 'Point a phone’s camera at the code. It opens there, and keeps the key. The code holds the key too, so show it only to people who may see your documents.'),
      h('div', { class: 'stack tight' }, h('h3', {}, 'Or type the address'), paste(told.address, 'the address for other devices')),
      h('div', { class: 'stack tight' }, h('h3', {}, 'The key'), h('div', { class: 'row' }, key, shown, button('Copy', async () => { await copy(told.key); say('Copied.'); }, 'btn bare', { 'aria-label': 'Copy the key' }))),
      told.own_key ? h('p', { class: 'soft' }, 'You chose this key yourself, in the settings or as RAVEN_API_KEY.') : h('div', {}, button('Make a new key', () => {
        const made = dialog('Make a new key?', [h('p', {}, 'Every device and app outside this computer then has to be given the new one. Links to your documents that you passed on stop working.'), h('div', { class: 'row' }, button('Make it', async () => { device(inside, await post('connections/phones/key')); made.close(); say('There is a new key.'); }, 'btn go'), h('button', { type: 'button', class: 'btn', onclick: () => made.close() }, 'Keep the one there is'))]);
      }, 'btn bare')))) : h('p', { class: 'warned' }, 'This computer isn’t in a network at the moment.'),
    h('p', { class: 'soft' }, 'What goes through your network isn’t encrypted, so do this only at home or in another network that you trust. Windows may ask once whether to let it through: allow it for private networks.'));
  }

  function draw(said = '') {
    if (ended) return;
    main.replaceChildren(h('div', { class: 'stack' }, h('h1', { tabIndex: -1 }, `What ${state.name} is connected to`), h('p', { class: 'soft' }, 'Chat apps and AI assistants can ask your documents. The documents stay here, and only the passages that fit a question go to the app.')),
      ...[usePending(), said && h('p', { class: 'card', role: 'status' }, said), leaves(), apps(), assistants(), phones()].filter(Boolean));
    learn({});
  }
  draw();
  return () => { ended = true; };
}
