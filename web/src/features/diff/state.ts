import { createSignal } from 'solid-js';
import { getJson, inWords } from '../../api/client';
import { BASE } from '../../api/page';
import type { Repo } from '../../api/shapes';
import type { Diff, FileChange, FileLines } from '../../api/shapes-history';
import { repoAddress } from '../../app/addresses';
import { pathOf, sideOf } from './place';
import type { Gap, Opened } from './rows';

/**
 * What somebody has loaded and opened in a diff. It belongs to the answer of the server: whoever
 * comes back to the page finds it as it was.
 */
const known = new WeakMap<Diff, DiffState>();

export function stateOf(repo: Repo, diff: Diff, ignoresSpace: boolean): DiffState {
  const state = known.get(diff) ?? new DiffState(repo, diff, ignoresSpace);
  known.set(diff, state);
  return state;
}

const LONG_MS = 60_000;
/** So many unchanged lines come at a time. */
export const STEP = 20;

const signals = <T>(first: T) => {
  const [value, setValue] = createSignal<{ now: T }>({ now: first });
  const [busy, setBusy] = createSignal(false);
  const [wrong, setWrong] = createSignal('');
  return { value, setValue, busy, setBusy, wrong, setWrong };
};

export class DiffState {
  readonly base: string;
  private readonly query: string;
  private readonly of;

  constructor(repo: Repo, diff: Diff, ignoresSpace: boolean) {
    this.base = `${BASE}/repos${repoAddress(repo)}`;
    this.query = `head=${diff.head}${diff.base ? `&base=${diff.base}` : ''}${ignoresSpace ? '&w=1' : ''}`;
    this.of = signals(diff.files.map((file) => new FileState(this.base, this.query, file)));
  }

  files = (): FileState[] => this.of.value().now;
  busy = () => this.of.busy();
  wrong = () => this.of.wrong();

  /** Asks for the files after those that are there. */
  async more() {
    if (this.busy()) return;
    this.of.setBusy(true);
    this.of.setWrong('');
    const before = this.files();
    try {
      const next = await getJson(`${this.base}/diff?${this.query}&from=${before.length}`, {
        read: (json) => json as Diff,
        timeout: LONG_MS,
      });
      const files = next.files.map((file) => new FileState(this.base, this.query, file));
      this.of.setValue({ now: [...before, ...files] });
    } catch (error) {
      this.of.setWrong(inWords(error));
    }
    this.of.setBusy(false);
  }
}

export class FileState {
  readonly path: string;
  private readonly of;
  private readonly lines = signals<Opened>(new Map());
  private readonly shut = signals(false);

  constructor(
    private readonly base: string,
    private readonly query: string,
    private readonly first: FileChange,
  ) {
    this.path = pathOf(first);
    this.of = signals(first);
  }

  /** The file with as much of its lines as is known. */
  file = (): FileChange => this.of.value().now;
  opened = (): Opened => this.lines.value().now;
  busy = () => this.of.busy() || this.lines.busy();
  wrong = () => this.of.wrong() || this.lines.wrong();

  isFolded = () => this.shut.value().now;
  fold = (folded: boolean) => this.shut.setValue({ now: folded });

  /** Asks for the lines of a file that was too large, or too late, for the first answer. */
  async load() {
    if (this.of.busy()) return;
    this.of.setBusy(true);
    this.of.setWrong('');
    const { old, new: now } = this.first;
    const path = (side: { path: string; link?: string }) =>
      side.link ?? encodeURIComponent(side.path);
    const names = [
      `path=${path(now ?? old ?? { path: '' })}`,
      ...(old && now && old.path !== now.path ? [`old=${path(old)}`] : []),
    ];
    try {
      const file = await getJson(`${this.base}/diff-file?${this.query}&${names.join('&')}`, {
        read: (json) => json as FileChange,
        timeout: LONG_MS,
      });
      this.of.setValue({ now: file });
    } catch (error) {
      this.of.setWrong(inWords(error));
    }
    this.of.setBusy(false);
  }

  /** Opens lines of a gap: the ones that go on from above, the ones before those below, or all. */
  async open(gap: Gap, which: 'above' | 'below' | 'all') {
    if (this.lines.busy()) return;
    const last = gap.new + gap.count - 1;
    const from = which === 'below' ? Math.max(gap.new, last - STEP + 1) : gap.new;
    const to = which === 'above' ? Math.min(last, gap.new + STEP - 1) : last;
    const side = sideOf(this.file());
    if (!side) return;
    this.lines.setBusy(true);
    this.lines.setWrong('');
    const path = side.link ?? encodeURIComponent(side.path);
    try {
      const { code } = await getJson(
        `${this.base}/file-lines?blob=${side.id}&path=${path}&from=${from}&to=${to}`,
        { read: (json) => json as FileLines, timeout: LONG_MS },
      );
      const opened = new Map(this.opened());
      code.lines.forEach((text, at) => {
        const marks = code.marks[at];
        opened.set(from + at, marks?.length ? { text, marks } : { text });
      });
      this.lines.setValue({ now: opened });
    } catch (error) {
      this.lines.setWrong(inWords(error));
    }
    this.lines.setBusy(false);
  }
}
