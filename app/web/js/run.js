// A question on its way to an answer. It goes on while you look at another page, until it is done or you stop it.

import { follow } from './api.js';
import { say } from './dom.js';

const running = new Set();
export const runOf = (conversation) => [...running].find((run) => conversation && run.conversation === conversation);

export class Run {
  constructor(question, { collection, conversation = '', before = [], again = 0 }) {
    this.conversation = conversation;
    this.collection = collection;
    this.turn = { number: 0, question, answer: '', state: 'writing', doing: 'reading', looked: [], sources: [], citations: [], began: Date.now() };
    this.about = { question, collection, conversation, again, before: before.filter((each) => each.answer?.trim()).map(({ question: asked, answer }) => ({ question: asked, answer })) };
    this.listeners = new Set();
    this.leaving = new AbortController();
    running.add(this);
    this.over = this.go();
  }

  listen(work) { this.listeners.add(work); return () => this.listeners.delete(work); }
  tell(what) { this.listeners.forEach((work) => work(what, this)); }

  stop() {
    if (this.turn.state !== 'writing') return;
    this.turn.state = 'stopped';
    this.turn.seconds = (Date.now() - this.turn.began) / 1000;
    this.leaving.abort();
    this.tell('over');
    say('Stopped. What was written stays.');
  }

  async go() {
    const { turn } = this;
    try {
      for await (const news of follow('ask', this.about, this.leaving.signal)) {
        if (turn.state !== 'writing') break;
        if (news.kind === 'begun') { Object.assign(this, { conversation: news.conversation, kept: news.kept }); turn.number = news.number; dispatchEvent(new Event('asked')); } else if (news.kind === 'found') turn.sources = news.about;
        else if (news.kind === 'searching') { turn.looked.push(...news.about); turn.doing = 'searching'; } else if (news.kind === 'words') { turn.answer += news.about; turn.doing = 'writing'; } else if (news.kind === 'over') { Object.assign(turn, news.about); break; } else turn.doing = news.kind;
        this.tell(news.kind);
      }
      if (turn.state === 'writing') throw Object.assign(new Error('The answer broke off.'), { code: 'broke_off' });
    } catch (error) {
      if (turn.state === 'writing') Object.assign(turn, { state: 'failed', problem: { message: error.message, code: error.code || '' } });
    } finally { running.delete(this); }
    dispatchEvent(new Event('asked'));
    if (turn.state !== 'stopped') this.tell('over');
    if (turn.state === 'whole') say(turn.nothing ? 'Your documents don’t say.' : 'The answer is ready.');
    if (turn.state === 'failed') say(turn.problem?.message ?? 'There is no answer.');
  }
}
