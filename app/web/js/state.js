// What every page wants to know: the collections, whether an answer can be written, and the work in line.

import { get } from './api.js';

export const state = { name: document.title, engine: '', collections: [], jobs: [], kinds: [], leaves: [], stays: 'on this computer', ready: true, here: true, remembers: true, version: '', run: '', starting: false };
const listeners = new Set();
let timer = 0;

export const listen = (work) => { listeners.add(work); return () => listeners.delete(work); };
const tell = () => listeners.forEach((work) => work(state));

export async function refresh(about) {
  Object.assign(state, await get('state', about));
  tell();
  watch();
  return state;
}

export const learn = (more) => { Object.assign(state, more); tell(); };

const FINISHED = ['done', 'stopped', 'failed'];
export const atWork = () => state.jobs.filter((job) => !FINISHED.includes(job.state));
export const isAbout = (job) => ['facts', 'tune'].includes(job.kind); // work on a collection that has a page of its own
export const isOver = (job) => FINISHED.includes(job.state);

/** Look at the work once a second while there is some. */
export function watch() {
  clearTimeout(timer);
  if (!atWork().length) return;
  timer = setTimeout(async () => {
    const before = atWork().map((job) => job.id);
    try {
      const { jobs } = await get('jobs');
      const over = jobs.some((job) => before.includes(job.id) && isOver(job));
      const searchable = jobs.some((job) => job.searchable && !state.jobs.find((each) => each.id === job.id)?.searchable);
      learn({ jobs });
      if (over || searchable) { await refresh(); return; }
    } catch { /* it is tried again */ }
    watch();
  }, 1000);
}

/** Words of the engine, with the name that this product goes by. */
export const own = (words) => (state.engine ? words.replaceAll(state.engine, state.name) : words);

export const collection = (name) => state.collections.find((each) => each.name === name);
export const titleOf = (name) => (name === 'all' ? 'All collections' : collection(name)?.title ?? 'A removed collection');
