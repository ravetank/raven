// Talks with the engine. On another computer or phone it sends the key, which is asked for once.

const PLACE = 'proofcrow-key';

export class Problem extends Error {
  constructor(message, code = '', status = 0) { super(message); this.code = code; this.status = status; }
}

let wanted = null; // asks the person for the key. Set by app.js

export const onKeyWanted = (ask) => { wanted = ask; };
export const keepKey = (key) => localStorage.setItem(PLACE, key);

export async function reach(path, about = {}) {
  const headers = new Headers(about.headers);
  const key = localStorage.getItem(PLACE);
  if (key) headers.set('Authorization', `Bearer ${key}`);
  let body = about.body;
  if (body !== undefined && !(body instanceof Blob)) { headers.set('Content-Type', 'application/json'); body = JSON.stringify(body); }
  let reply;
  try { reply = await fetch(path.startsWith('/') ? path : `/app/api/${path}`, { ...about, headers, body, cache: 'no-store' }); } catch (error) {
    if (error.name === 'AbortError') throw error;
    throw new Problem('The program behind this page doesn’t answer. It may have been stopped.', 'away');
  }
  if (reply.ok) return reply;
  const said = await reply.json().catch(() => null);
  const problem = new Problem(said?.error?.message || `The program behind this page answered with an error (${reply.status}).`, said?.error?.code || '', reply.status);
  if (reply.status === 401 && wanted && !about.silent) { await wanted(Boolean(key)); return reach(path, about); }
  throw problem;
}

export const get = async (path, about) => (await reach(path, about)).json();
export const send = async (method, path, body, about) => (await reach(path, { method, body, ...about })).json();
export const post = (path, body = {}, about) => send('POST', path, body, about);

/** Follow an answer: each line that arrives is a piece of news. */
export async function* follow(path, body, signal) {
  const reply = await reach(path, { method: 'POST', body, signal });
  const reader = reply.body.pipeThrough(new TextDecoderStream()).getReader();
  let rest = '';
  for (;;) {
    let piece;
    try { piece = await reader.read(); } catch (error) {
      if (error.name === 'AbortError' || signal?.aborted) return;
      throw new Problem('The answer broke off, because the program behind this page stopped.', 'away');
    }
    if (piece.done) return;
    const lines = (rest + piece.value).split('\n');
    rest = lines.pop();
    for (const line of lines) { const news = line && JSON.parse(line); if (news?.kind) yield news; }
  }
}
