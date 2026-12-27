import { createSignal, flush } from 'solid-js';
import { getJson, inWords } from '../../api/client';
import { BASE } from '../../api/page';
import type { CommitRow, CommitsData } from '../../api/shapes-history';
import { Lanes } from './lanes';

/**
 * The commits of a page with all that were added below. They belong to the answer about the page:
 * as long as that is the same, somebody who comes back finds the list as long as it was.
 */
const known = new WeakMap<readonly CommitRow[], { loaded: Loaded; of: string }>();

export function loadedFor(page: CommitsData): Loaded {
  // The first commits can be the same while what follows them is not.
  const of = JSON.stringify([page.next, page.complete, page.graph, page.trunk, page.path]);
  const before = known.get(page.commits);
  if (before?.of === of) return before.loaded;
  const loaded = new Loaded(page);
  known.set(page.commits, { loaded, of });
  return loaded;
}

const signals = () => {
  const [count, setCount] = createSignal(0);
  const [busy, setBusy] = createSignal(false);
  const [wrong, setWrong] = createSignal('');
  const [changed, setChanged] = createSignal(false);
  const [cut, setCut] = createSignal(false);
  return { count, setCount, busy, setBusy, wrong, setWrong, changed, setChanged, cut, setCut };
};

export class Loaded {
  readonly rows: CommitRow[];
  readonly lanes: Lanes | undefined;
  private next: CommitsData['next'];
  private readonly of = signals();
  private readonly begun: number;
  private readonly isWhole: boolean;

  constructor(page: CommitsData) {
    this.rows = [...page.commits];
    this.begun = this.rows.length;
    this.next = page.next;
    this.isWhole = page.complete;
    if (page.graph && !page.path) {
      this.lanes = new Lanes(page.trunk);
      this.lanes.add(this.rows);
    }
  }

  /** How many there are. `rows` and `lanes` are up to date when it changes. */
  count = () => this.begun + this.of.count();
  busy = () => this.of.busy();
  wrong = () => this.of.wrong();
  /** The history was replaced on the server, and there is no more of this one. */
  changed = () => this.of.changed();

  /** There may be more than the server had time to find. */
  cut = () => !this.isWhole || this.of.cut();

  get more(): boolean {
    return this.next !== null;
  }

  /** Adds the next page of the list at `address`. */
  async load(address: string) {
    const { next } = this;
    if (!next || this.busy()) return;
    this.of.setBusy(true);
    this.of.setWrong('');
    flush();
    try {
      // In the same order, or commits would be missing. Nothing else shows meanwhile, so it may take long.
      const query = `at=${next.at}&skip=${next.skip}&order=${next.order}&patient=1`;
      const page = await getJson(`${BASE}/page${address}?${query}`, {
        read: (json) => json as CommitsData,
        timeout: 60_000,
      });
      if (page.changed) {
        this.of.setChanged(true);
      } else {
        this.rows.push(...page.commits);
        this.lanes?.add(page.commits);
        this.next = page.next;
        this.of.setCut(!page.complete);
        this.of.setCount(this.rows.length - this.begun);
      }
    } catch (error) {
      this.of.setWrong(inWords(error));
    }
    this.of.setBusy(false);
  }
}
