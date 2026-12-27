import type { JSX } from '@solidjs/web';
import { createSignal, For, onSettled } from 'solid-js';
import * as t from '#texts/diff';
import { sizes } from '../../design/sizes';
import type { Place } from './place';
import type { Item, Line, NotePlace } from './rows';
import { linesOf, step } from './walk';

type Marked = Pick<Place, 'side' | 'from' | 'to'>;

/**
 * What a review puts into a diff: comments between the lines, and a way to add one. The diff knows
 * where the lines are, and whoever gives this knows what stands there. Files are named by `path`.
 */
export interface Notes {
  /** After which lines of a file something stands. */
  of: (path: string) => NotePlace[];
  /** `isAway` if that line is not on the screen: then what stands there has to show it itself. */
  show: (path: string, at: () => NotePlace, isAway: boolean) => JSX.Element;
  /** In the head of a file. */
  tools?: (path: string) => JSX.Element;
  /** Somebody wants to say something about these lines. Without it, nobody can. */
  begin?: (path: string, lines: Marked) => void;
}

export const keyOf = (places: readonly NotePlace[]) =>
  places.map(({ side, line }) => side + line).join(' ');

/** Above the lines of a file: what belongs to lines that are not on the screen. */
export function Away(props: { notes: Notes; path: string; places: NotePlace[] }) {
  return (
    <div class="diff-notes away">
      <For each={props.places} keyed={(place) => keyOf([place])}>
        {(place) => <>{props.notes.show(props.path, () => place(), true)}</>}
      </For>
    </div>
  );
}

/** How high both columns are at a place, so that the lines below stay beside each other. */
export type Heights = (
  key: string,
  column: 'old' | 'new',
) => ReturnType<typeof createSignal<number>>;
export function createHeights(): Heights {
  const known = new Map<string, ReturnType<typeof createSignal<number>>>();
  return (key, column) => {
    const name = `${column} ${key}`;
    if (!known.has(name)) known.set(name, createSignal(0));
    return known.get(name)!;
  };
}

/** Between two lines. In two columns, each has what belongs to its side, and room for the other's. */
export function Between(props: {
  notes: Notes;
  path: string;
  places: NotePlace[];
  column: 'both' | 'old' | 'new';
  heights: Heights;
}) {
  let inside: HTMLElement | undefined;
  const key = () => keyOf(props.places);
  const mine = () =>
    props.places.filter(
      ({ side }) => props.column === 'both' || (side === 'L') === (props.column === 'old'),
    );
  onSettled(() => {
    const { column } = props;
    if (!inside || column === 'both') return;
    const [, set] = props.heights(key(), column);
    const watcher = new ResizeObserver(([entry]) => entry && set(entry.target.clientHeight));
    watcher.observe(inside);
    return () => watcher.disconnect();
  });
  const beside = () =>
    props.column === 'both'
      ? 0
      : (props.heights(key(), props.column === 'old' ? 'new' : 'old')[0]() ?? 0);
  return (
    <div class="diff-notes" ref={sizes(() => ({ beside: beside() }))}>
      <div class="diff-notes-in" ref={(element) => (inside = element)}>
        <For each={mine()} keyed={(place) => keyOf([place])}>
          {(place) => <>{props.notes.show(props.path, () => place(), false)}</>}
        </For>
      </div>
    </div>
  );
}

/**
 * The arrow keys choose a line when the lines have the focus, Shift takes more of them, and Enter or
 * `c` begins a comment. What is chosen is in the address, as after a click, and is read out.
 */
export function createWalk(
  props: () => {
    state: { path: string };
    marked?: Marked;
    onPick: (lines: Marked) => void;
    notes?: Notes;
  },
  items: () => Item[],
) {
  const [words, setWords] = createSignal('');
  let end: number | undefined;
  const onKeyDown = (event: KeyboardEvent & { currentTarget: HTMLElement }) => {
    const { state, marked, onPick, notes } = props();
    if (event.target !== event.currentTarget || !notes?.begin) return;
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    const by = event.key === 'ArrowDown' ? 1 : event.key === 'ArrowUp' ? -1 : undefined;
    if (by) {
      const next = step(linesOf(items()), marked, end, by, event.shiftKey);
      event.preventDefault();
      if (!next) return;
      end = next.end;
      setWords(sayLine(next.line, next.lines));
      onPick(next.lines);
    } else if ((event.key === 'Enter' || event.key === 'c') && marked?.side) {
      event.preventDefault();
      event.stopPropagation();
      notes.begin(state.path, marked);
    }
  };
  return { words, onKeyDown };
}

function sayLine(line: Line, { from = 0, to = 0 }: Marked): string {
  const values = { line: String(line.sign === '-' ? line.old : line.new), text: line.text.trim() };
  const words =
    line.sign === '+'
      ? t.lineAdded(values)
      : line.sign === '-'
        ? t.lineDeleted(values)
        : t.lineSame(values);
  return from === to ? words : `${words} ${t.linesChosen({ from: String(from), to: String(to) })}`;
}
