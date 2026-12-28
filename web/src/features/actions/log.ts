import { createSignal } from 'solid-js';
import { ApiError } from '../../api/client';
import { withoutColours } from './ansi';
import { END_OF_GROUP, GROUP, type Lines, type Mark } from './rows';

/** One line of a log. They count from 0 over the whole job. */
export interface LogLine {
  number: number;
  /** In milliseconds since 1970. */
  time: number;
  step: number;
  text: string;
}

export interface Answer {
  lines: LogLine[];
  /** Where to go on. */
  next: number;
  is_complete: boolean;
  /** So long to wait before asking again: the server had no place for one more who waits. */
  again_ms: number;
}

export type Ask = (query: Record<string, string | number>, signal?: AbortSignal) => Promise<Answer>;

/** What following the log is at: `lost` is without a connection, `gone` a log that was deleted. */
export type Following = 'off' | 'live' | 'lost' | 'over' | 'gone';

const CHUNK = 500;
/** So many lines stay in memory: 40,000. The rest is asked for again. */
const MOST_CHUNKS = 80;
/** So many beginnings and ends of groups are looked for, in so many requests for each of the two. The rest is not folded. */
export const MOST_MARKS = 5000;
export const MOST_LOOKS = 20;
const WAIT_S = 25;
const LONGEST_MS = 15_000;
/** Of a server that answers at once with nothing. */
const LEAST_MS = 1000;

/**
 * A log of any length. It keeps the lines that somebody looked at, asks for those that come into sight,
 * and follows the end while the job runs. One request at a time waits for new lines, and none does while
 * nobody can see the page.
 */
export class Log {
  /** How many lines there are. */
  readonly total: () => number;
  /** Changes when lines came in. */
  readonly version: () => number;
  /** Where groups begin and end, in order. */
  readonly marks: () => readonly Mark[];
  /** From this line on groups are not known, because there are too many before it. */
  readonly groupsEnd: () => number | undefined;
  readonly following: () => Following;
  /** Lines that somebody looks at could not be loaded. */
  readonly trouble: () => ApiError | undefined;
  private readonly setTotal: (n: number) => void;
  private readonly touch: () => void;
  private readonly setMarks: (change: (marks: readonly Mark[]) => readonly Mark[]) => void;
  private readonly setGroupsEnd: (line: number) => void;
  private readonly setFollowing: (now: Following) => void;
  private readonly setTrouble: (error: ApiError | undefined) => void;

  private readonly chunks = new Map<number, (LogLine | undefined)[]>();
  /** Which lines somebody waits for, for each piece that is being asked for. */
  private readonly flights = new Map<number, Lines>();
  /** Lines that the server cannot read, in order and without overlaps. */
  private damaged: Lines[] = [];
  private readonly firsts = new Map<number, number>();
  private readonly over = new AbortController();
  /** The number of lines without the signal, which tells its readers later. */
  private known: number;
  /** As `groupsEnd`, without the signal. */
  private groupsCut?: number;
  /** All marks by their line, in order. */
  private allMarks: readonly Mark[] = [];
  private wake?: () => void;
  /** Ends the request that waits for new lines. */
  private present = new AbortController();

  constructor(
    private readonly ask: Ask,
    lines: number,
    private readonly pace = { hidden: () => document.hidden, sleep: pause },
  ) {
    this.known = lines;
    const [total, setTotal] = createSignal(lines);
    const [version, setVersion] = createSignal(0);
    const [marks, setMarks] = createSignal<readonly Mark[]>([]);
    const [groupsEnd, setGroupsEnd] = createSignal<number>();
    const [following, setFollowing] = createSignal<Following>('off');
    const [trouble, setTrouble] = createSignal<ApiError>();
    this.total = total;
    this.version = version;
    this.marks = marks;
    this.groupsEnd = groupsEnd;
    this.following = following;
    this.trouble = trouble;
    this.setTotal = (n) => setTotal(n);
    this.touch = () => setVersion((n) => n + 1);
    this.setMarks = (change) => setMarks(change);
    this.setGroupsEnd = (line) => setGroupsEnd(line);
    this.setFollowing = (now) => setFollowing(now);
    this.setTrouble = (error) => setTrouble(() => error);
  }

  line(number: number): LogLine | undefined {
    return this.chunks.get(Math.floor(number / CHUNK))?.[number % CHUNK];
  }

  /** The damaged lines around this one, if it is one of them. */
  damageAt(number: number): Lines | undefined {
    return this.damaged.find(({ from, to }) => number >= from && number < to);
  }

  /** The first line that came in for a step while this page was open. */
  firstOf(step: number): number | undefined {
    return this.firsts.get(step);
  }

  /** Asks for the lines that somebody is about to see. */
  need({ from, to }: Lines): void {
    const end = Math.min(to, this.known);
    for (let chunk = Math.floor(from / CHUNK); chunk * CHUNK < end; chunk += 1) {
      const [first, last] = [Math.max(from, chunk * CHUNK), Math.min(end, (chunk + 1) * CHUNK)];
      if (this.missing(first, last) !== undefined) void this.load(chunk, { from: first, to: last });
    }
  }

  /** The first of these lines of which nothing is known. */
  private missing(from: number, to: number): number | undefined {
    for (let number = from; number < to; number += 1) {
      if (this.line(number)) continue;
      const damage = this.damageAt(number);
      if (!damage) return number;
      number = damage.to - 1;
    }
    return undefined;
  }

  /** Loads a piece. An answer can have less than was asked for, so it goes on until everything that somebody waits for is there. */
  private async load(chunk: number, lines: Lines) {
    const flight = this.flights.get(chunk);
    if (flight) {
      flight.from = Math.min(flight.from, lines.from);
      flight.to = Math.max(flight.to, lines.to);
      return;
    }
    const wanted = { ...lines };
    this.flights.set(chunk, wanted);
    const end = (chunk + 1) * CHUNK;
    try {
      let from = this.chunks.has(chunk) ? this.missing(wanted.from, wanted.to) : chunk * CHUNK;
      while (from !== undefined) {
        const answer = await this.ask({ from, limit: end - from }, this.over.signal);
        const next = Math.min(end, Math.max(answer.next, (answer.lines.at(-1)?.number ?? -1) + 1));
        this.keep(answer.lines);
        // Without progress the server has nothing more, whatever the page says.
        this.noteGaps(from, next > from ? next : wanted.to, answer.lines);
        this.setTrouble(undefined);
        this.touch();
        from = this.missing(wanted.from, wanted.to);
      }
    } catch (error) {
      this.failed(error);
    } finally {
      this.flights.delete(chunk);
    }
  }

  /** Lines have numbers without gaps. What is missing between `from` and `to` is damaged. */
  private noteGaps(from: number, to: number, lines: readonly LogLine[]) {
    let next = from;
    for (const { number } of lines) {
      if (number > next) this.noteDamage({ from: next, to: number });
      next = Math.max(next, number + 1);
    }
    if (to > next) this.noteDamage({ from: next, to });
  }

  private noteDamage(lines: Lines) {
    let { from, to } = lines;
    const apart = this.damaged.filter((one) => {
      if (one.to < from || one.from > to) return true;
      from = Math.min(from, one.from);
      to = Math.max(to, one.to);
      return false;
    });
    this.damaged = [...apart, { from, to }].sort((a, b) => a.from - b.from);
  }

  private keep(lines: readonly LogLine[]) {
    for (const line of lines) {
      const chunk = Math.floor(line.number / CHUNK);
      const all = this.chunks.get(chunk) ?? [];
      all[line.number % CHUNK] = line;
      // What was used last stands last.
      this.chunks.delete(chunk);
      this.chunks.set(chunk, all);
    }
    for (const chunk of this.chunks.keys()) {
      if (this.chunks.size <= MOST_CHUNKS) break;
      this.chunks.delete(chunk);
    }
  }

  /** Finds the groups in what is there already. Those of new lines are seen as they come. */
  async findGroups(): Promise<void> {
    const marks: Mark[] = [];
    /** Where the search for one of the two marks ended too early. */
    const look = async (words: string) => {
      let left = MOST_MARKS;
      return this.lookThrough(
        { q: words },
        this.known,
        this.over.signal,
        (line) => {
          const mark = markOf(line);
          if (mark && left === 0) return false;
          if (mark) marks.push(mark);
          if (mark) left -= 1;
          return true;
        },
        MOST_LOOKS,
      );
    };
    try {
      const ends = await Promise.all([look(GROUP), look(END_OF_GROUP)]);
      this.addMarks(marks, Math.min(...ends.map((end) => end ?? Infinity)));
    } catch (error) {
      this.failed(error);
    }
  }

  /** Keeps marks in order and each once: one can come in as a new line while the log is searched. `end` is where they are not known any more. */
  private addMarks(marks: readonly Mark[], end = Infinity) {
    if (marks.length === 0 && end === Infinity) return;
    let all: readonly Mark[] = this.allMarks;
    const last = all.at(-1)?.number ?? -1;
    if (marks.every(({ number }, at) => number > (marks[at - 1]?.number ?? last)))
      all = [...all, ...marks];
    else {
      const byLine = new Map([...all, ...marks].map((mark) => [mark.number, mark]));
      all = [...byLine.values()].sort((a, b) => a.number - b.number);
    }
    // Two of each group, from the search and from new lines together.
    const cut = Math.min(end, this.groupsCut ?? Infinity, all[2 * MOST_MARKS]?.number ?? Infinity);
    if (cut < Infinity) {
      all = all.filter(({ number }) => number < cut);
      this.groupsCut = cut;
      this.setGroupsEnd(cut);
    }
    this.allMarks = all;
    this.setMarks(() => all);
  }

  /** Lines with these words, in any case. At most `most`, and `more` says that there are others. */
  async search(words: string, most: number, signal: AbortSignal) {
    const found: number[] = [];
    let more = false;
    await this.lookThrough({ q: words, qi: 'true' }, this.known, signal, ({ number }) => {
      if (found.length < most) found.push(number);
      else more = true;
      return !more;
    });
    return { found, more };
  }

  /** Gives every line before `to` that has the words, until `take` has enough. Answers the line where it ended before that, if it did. */
  private async lookThrough(
    words: { q: string; qi?: 'true' },
    to: number,
    signal: AbortSignal,
    take: (line: LogLine) => boolean,
    most = Infinity,
  ): Promise<number | undefined> {
    let next = 0;
    for (let looks = 0; next < to; looks += 1) {
      if (looks >= most) return next;
      const answer = await this.ask({ from: next, ...words }, signal);
      for (const line of answer.lines) if (!take(line)) return line.number;
      if (answer.is_complete || answer.next <= next) return undefined;
      next = answer.next;
    }
    return undefined;
  }

  /** Waits for new lines until the job is over. */
  async follow(): Promise<void> {
    let tries = 0;
    this.setFollowing('live');
    while (!this.over.signal.aborted) {
      if (this.pace.hidden()) {
        await this.rest(LONGEST_MS);
        continue;
      }
      const began = Date.now();
      this.present = new AbortController();
      const signal = AbortSignal.any([this.over.signal, this.present.signal]);
      try {
        const query = { from: this.known, limit: 1000, wait: WAIT_S };
        const answer = await this.ask(query, signal);
        if (this.over.signal.aborted) return;
        tries = 0;
        this.take(answer);
        if (answer.is_complete) return this.setFollowing('over');
        this.setFollowing('live');
        const isEmpty = answer.lines.length === 0 && Date.now() - began < LEAST_MS;
        const wait = answer.again_ms || (isEmpty ? LEAST_MS : 0);
        if (wait) await this.rest(wait);
      } catch (error) {
        if (this.over.signal.aborted) return;
        if (this.present.signal.aborted) {
          this.setFollowing('lost');
          await this.rest(LONGEST_MS);
          continue;
        }
        if (!(error instanceof ApiError)) throw error;
        if (error.status === 410) return this.setFollowing('gone');
        // It may not be seen any more, or is gone altogether. The page says so.
        if ([401, 403, 404].includes(error.status)) return this.setFollowing('off');
        this.setFollowing('lost');
        await this.rest(Math.min(LONGEST_MS, LEAST_MS * 2 ** tries));
        tries += 1;
      }
    }
  }

  private take({ lines, next }: Answer) {
    if (lines.length === 0 && next <= this.known) return;
    this.keep(lines);
    this.noteGaps(this.known, next, lines);
    const marks: Mark[] = [];
    for (const line of lines) {
      const mark = markOf(line);
      if (mark) marks.push(mark);
      if (!this.firsts.has(line.step)) this.firsts.set(line.step, line.number);
    }
    // Behind the end of the known groups this is over at once.
    if (marks.length > 0 && this.groupsCut === undefined) this.addMarks(marks);
    this.known = Math.max(this.known, next);
    this.setTotal(this.known);
    this.touch();
  }

  /** Sleeps, but not longer than until somebody looks at the page or the network is back. */
  private rest(ms: number): Promise<void> {
    return new Promise((resolve) => {
      this.wake = resolve;
      void this.pace.sleep(ms).then(resolve);
    });
  }

  /** The network is gone. A request that waits would notice it only much later. */
  cut() {
    this.present.abort();
  }

  hurry() {
    this.wake?.();
  }

  private failed(error: unknown) {
    if (this.over.signal.aborted) return;
    if (!(error instanceof ApiError)) throw error;
    if (error.status === 410) this.setFollowing('gone');
    else this.setTrouble(error);
  }

  stop() {
    this.over.abort();
    this.wake?.();
  }
}

const pause = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

function markOf({ text, number, step }: LogLine): Mark | undefined {
  const plain = withoutColours(text);
  if (plain.startsWith(GROUP)) return { number, step, isEnd: false };
  return plain.startsWith(END_OF_GROUP) ? { number, step, isEnd: true } : undefined;
}
