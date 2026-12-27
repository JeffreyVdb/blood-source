import * as t from '#texts/diff';
import {
  createEffect,
  createMemo,
  createSignal,
  For,
  Match,
  onSettled,
  Show,
  Switch,
} from 'solid-js';
import { sizes } from '../../design/sizes';
import { Icon } from '../../design/Icon';
import { LINE, widest } from '../../design/lines';
import { isPhone } from '../../design/media';
import { watchNear } from '../../design/near';
import { putGutter, putLines } from './paint';
import type { Place } from './place';
import { Away, Between, createHeights, createWalk, keyOf, type Heights, type Notes } from './notes';
import {
  blocks,
  cutAt,
  itemsOf,
  lineIn,
  lineInPair,
  notesAway,
  pairs,
  type Cut,
  type Gap,
  type Item,
  type Line,
  type NotePlace,
} from './rows';
import { STEP, type FileState } from './state';

type Marked = Pick<Place, 'side' | 'from' | 'to'>;
type Column = 'both' | 'old' | 'new';
type Row = Line | undefined;
type Part =
  | { kind: 'gap'; key: string; gap: Gap }
  | { kind: 'block'; key: string; rows: Row[] }
  | { kind: 'notes'; key: string; places: NotePlace[] };

interface Props {
  state: FileState;
  isSplit: boolean;
  label: string;
  /** The lines that the address names. */
  marked?: Marked;
  onPick: (lines: Marked) => void;
  notes?: Notes;
}

/**
 * The changed lines of a file, in one column or in two beside each other. All text of a block is
 * there at once, so searching in the page finds it. The colours come near the screen.
 */
export function Lines(props: Props) {
  const items = createMemo(() => itemsOf(props.state.file(), props.state.opened()));
  const places = createMemo(() => props.notes?.of(props.state.path) ?? []);
  const away = createMemo(() => notesAway(items(), places()));
  const heights = createHeights();
  const walk = createWalk(() => props, items);
  let boxes: HTMLElement[] = [];
  // Two columns are read as one: they move sideways together.
  const follow = (event: Event) => {
    const { scrollLeft } = event.currentTarget as HTMLElement;
    for (const box of boxes) if (box.scrollLeft !== scrollLeft) box.scrollLeft = scrollLeft;
  };
  const column = (which: Column) => (
    <Side
      {...props}
      items={items()}
      places={places()}
      heights={heights}
      onKeyDown={walk.onKeyDown}
      column={which}
      ref={(box) => (boxes = [...boxes.filter((other) => other.isConnected), box])}
      onScroll={follow}
    />
  );
  return (
    <>
      <Show when={away().length > 0}>
        <Away notes={props.notes!} path={props.state.path} places={away()} />
      </Show>
      <Show when={props.isSplit} fallback={<div class="diff-lines">{column('both')}</div>}>
        <div class="diff-lines split">
          {column('old')}
          {column('new')}
        </div>
      </Show>
      <Show when={props.notes}>
        <p class="sr" aria-live="polite">
          {walk.words()}
        </p>
      </Show>
    </>
  );
}

function Side(
  props: Props & {
    items: Item[];
    places: NotePlace[];
    heights: Heights;
    onKeyDown?: (event: KeyboardEvent & { currentTarget: HTMLElement }) => void;
    column: Column;
    ref: (box: HTMLElement) => void;
    onScroll: (event: Event) => void;
  },
) {
  const parts = createMemo<Part[]>(() =>
    props.items.flatMap((item, nth): Part[] => {
      if (item.kind === 'gap') return [{ ...item, key: `gap ${item.gap.new}` }];
      const cuts: Cut<Row>[] =
        props.column === 'both'
          ? cutAt(item.lines, lineIn, props.places)
          : cutAt(pairs(item.lines), lineInPair, props.places).map(({ rows, notes }) => ({
              rows: rows.map((pair) => (props.column === 'old' ? pair.left : pair.right)),
              notes,
            }));
      // What is typed between two blocks stays when lines come or a block is cut: parts have names.
      let at = 0;
      return cuts.flatMap(({ rows, notes }): Part[] => {
        const all: Part[] = blocks(rows).map((rows) => {
          const part = { kind: 'block' as const, key: `lines ${nth} ${at}`, rows };
          at += rows.length;
          return part;
        });
        if (notes.length > 0)
          all.push({ kind: 'notes', key: `notes ${keyOf(notes)}`, places: notes });
        return all;
      });
    }),
  );
  const digits = createMemo(() => {
    let most = 1;
    for (const part of parts())
      if (part.kind === 'block')
        for (const row of part.rows) if (row) most = Math.max(most, row.old, row.new);
    return String(most).length;
  });
  const columns = createMemo(() =>
    widest(
      parts().flatMap((part) => (part.kind === 'block' ? part.rows.map((r) => r?.text ?? '') : [])),
    ),
  );
  // On a phone there is room for one number: the new one, or the old one of a deleted line.
  const numbers = (): Column => (props.column === 'both' && isPhone() ? 'new' : props.column);
  const gutter = () => (numbers() === 'both' ? 2 * digits() + 1 : digits()) + 2;
  const beginAt = (lines: Marked) => props.notes?.begin?.(props.state.path, lines);
  const add = () => (props.notes?.begin ? beginAt : undefined);
  const label = () => {
    const path = props.label;
    if (props.column === 'both') return path;
    return props.column === 'old' ? t.pathBefore({ path }) : t.pathAfter({ path });
  };
  return (
    <div
      class="lines changed-lines"
      role="group"
      aria-label={label()}
      tabindex="0"
      onScroll={(event) => props.onScroll(event)}
      onKeyDown={(event) => props.onKeyDown?.(event)}
      ref={[props.ref, sizes(() => ({ digits: gutter(), columns: columns() }))]}
    >
      <For each={parts()} keyed={(part) => part.key}>
        {(part) => (
          <Switch>
            <Match when={asGap(part())}>
              {(gap) => <GapRow state={props.state} gap={gap()} column={props.column} />}
            </Match>
            <Match when={asRows(part())}>
              {(rows) => (
                <Block
                  rows={rows()}
                  column={props.column}
                  numbers={numbers()}
                  digits={digits()}
                  marked={props.marked}
                  onPick={props.onPick}
                  onAdd={add()}
                />
              )}
            </Match>
            <Match when={asPlaces(part())}>
              {(places) => (
                <Between
                  notes={props.notes!}
                  path={props.state.path}
                  places={places()}
                  column={props.column}
                  heights={props.heights}
                />
              )}
            </Match>
          </Switch>
        )}
      </For>
    </div>
  );
}

const asGap = (part: Part) => (part.kind === 'gap' ? part.gap : undefined);
const asRows = (part: Part) => (part.kind === 'block' ? part.rows : undefined);
const asPlaces = (part: Part) => (part.kind === 'notes' ? part.places : undefined);

function GapRow(props: { state: FileState; gap: Gap; column: Column }) {
  const open = (which: 'above' | 'below' | 'all') => void props.state.open(props.gap, which);
  return (
    <div class="gap">
      <div class="gap-in">
        <Show
          when={props.column !== 'new'}
          fallback={<span class="gap-section">{props.gap.section}</span>}
        >
          <Show when={props.gap.count > STEP && props.gap.above}>
            <button
              type="button"
              title={t.moreLines({ count: STEP })}
              onClick={() => open('above')}
            >
              <Icon name="unfold-down" />
              <span class="sr">{t.moreLinesBelow({ count: STEP })}</span>
            </button>
          </Show>
          <Show when={props.gap.count > STEP && props.gap.below}>
            <button
              type="button"
              title={t.linesBefore({ count: STEP })}
              onClick={() => open('below')}
            >
              <Icon name="unfold-up" />
              <span class="sr">{t.linesAbove({ count: STEP })}</span>
            </button>
          </Show>
          <button class="gap-all" type="button" onClick={() => open('all')}>
            <Show when={props.gap.count <= STEP}>
              <Icon name="unfold" />
            </Show>
            {t.unchangedLines({ count: props.gap.count })}
          </button>
          <Show when={props.column === 'both'}>
            <span class="gap-section">{props.gap.section}</span>
          </Show>
        </Show>
      </div>
    </div>
  );
}

const onSide = (row: Row, side: 'L' | 'R', column: Column) => {
  if (!row) return 0;
  if (side === 'L')
    return column === 'new' || (column === 'both' && row.sign !== '-') ? 0 : row.old;
  return column === 'old' || row.sign === '-' ? 0 : row.new;
};

/** Which side a row is about: a deleted line is only in the old file. */
const sideOfRow = (row: Line, column: Column): { side: 'L' | 'R'; line: number } =>
  column === 'old' || row.sign === '-'
    ? { side: 'L', line: row.old }
    : { side: 'R', line: row.new };

function Block(props: {
  rows: Row[];
  column: Column;
  numbers: Column;
  digits: number;
  marked?: Marked;
  onPick: (lines: Marked) => void;
  /** Somebody wants to say something about these lines. */
  onAdd?: (lines: Marked) => void;
}) {
  let block: HTMLElement | undefined;
  let gutter: HTMLElement | undefined;
  let text: HTMLElement | undefined;

  createEffect(
    () => ({ rows: props.rows, digits: props.digits, numbers: props.numbers }),
    ({ rows, digits, numbers }) => gutter && putGutter(gutter, rows, digits, numbers),
  );
  let inColour = false;
  createEffect(
    () => props.rows,
    (rows) => {
      if (text) putLines(text, rows, inColour);
    },
  );
  onSettled(() => {
    if (!block) return;
    const leave = watchNear(block, (near) => {
      if (!near || inColour || !text) return;
      inColour = true;
      if (props.rows.some((row) => row?.marks || row?.words)) putLines(text, props.rows, true);
      leave();
    });
    return leave;
  });

  const lit = createMemo(() => {
    const { side, from = 0, to = 0 } = props.marked ?? {};
    if (!side) return undefined;
    let [first, last] = [-1, -1];
    props.rows.forEach((row, at) => {
      const number = onSide(row, side, props.column);
      if (!number || number < from || number > to) return;
      if (first < 0) first = at;
      last = at;
    });
    return first < 0 ? undefined : { from: first, count: last - first + 1 };
  });

  const pick = (event: MouseEvent) => {
    const top = gutter?.getBoundingClientRect().top ?? 0;
    const row = props.rows[Math.floor((event.clientY - top) / LINE)];
    if (!row) return;
    event.preventDefault();
    const { side, line } = sideOfRow(row, props.column);
    const before = props.marked;
    if (event.shiftKey && before?.side === side && before.from)
      props.onPick({ side, from: Math.min(before.from, line), to: Math.max(before.from, line) });
    else props.onPick({ side, from: line, to: line });
  };

  // The button for a comment stands at the line under the pointer, or at those that were chosen: a
  // finger has no pointer. Without either there are the keys, and the button in the head of the file.
  const [over, setOver] = createSignal(-1);
  const hover = (event: PointerEvent) => {
    if (!props.onAdd || event.pointerType === 'touch') return;
    const top = block?.getBoundingClientRect().top ?? 0;
    setOver(Math.floor((event.clientY - top) / LINE));
  };
  const addable = () => {
    const now = lit();
    if (!props.onAdd) return undefined;
    const isIn = now && (over() < 0 || (over() >= now.from && over() < now.from + now.count));
    if (isIn) return { at: now.from + now.count - 1, lines: props.marked! };
    const row = props.rows[over()];
    if (!row) return undefined;
    const { side, line } = sideOfRow(row, props.column);
    return { at: over(), lines: { side, from: line, to: line } };
  };

  return (
    <div
      class="block"
      onPointerMove={hover}
      onPointerLeave={() => setOver(-1)}
      ref={[(element) => (block = element), sizes(() => ({ lines: props.rows.length }))]}
    >
      {/* That lines came or went is in the text too, as insertions and deletions. */}
      <div
        class="numbers"
        aria-hidden="true"
        ref={(element) => (gutter = element)}
        onClick={pick}
      />
      <pre ref={(element) => (text = element)} />
      <Show when={lit()}>
        {(lit) => (
          <div class="marked-lines" ref={sizes(() => ({ from: lit().from, count: lit().count }))} />
        )}
      </Show>
      <Show when={addable()}>
        {(add) => (
          <button
            class="line-add"
            type="button"
            tabindex="-1"
            aria-hidden="true"
            title={t.addComment}
            ref={sizes(() => ({ at: add().at }))}
            onClick={() => props.onAdd?.(add().lines)}
          >
            <Icon name="plus" />
          </button>
        )}
      </Show>
    </div>
  );
}
