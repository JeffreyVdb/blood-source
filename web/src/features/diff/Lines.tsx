import * as t from '#texts/diff';
import { createEffect, createMemo, For, onSettled, Show } from 'solid-js';
import { sizes } from '../../design/sizes';
import { Icon } from '../../design/Icon';
import { LINE, widest } from '../../design/lines';
import { isPhone } from '../../design/media';
import { watchNear } from '../../design/near';
import { putGutter, putLines } from './paint';
import type { Place } from './place';
import { blocks, itemsOf, pairs, type Gap, type Item, type Line } from './rows';
import { STEP, type FileState } from './state';

type Marked = Pick<Place, 'side' | 'from' | 'to'>;
type Column = 'both' | 'old' | 'new';
type Row = Line | undefined;
type Part = { kind: 'gap'; gap: Gap } | { kind: 'block'; rows: Row[] };

interface Props {
  state: FileState;
  isSplit: boolean;
  label: string;
  /** The lines that the address names. */
  marked?: Marked;
  onPick: (lines: Marked) => void;
}

/**
 * The changed lines of a file, in one column or in two beside each other. All text of a block is
 * there at once, so searching in the page finds it. The colours come near the screen.
 */
export function Lines(props: Props) {
  const items = createMemo(() => itemsOf(props.state.file(), props.state.opened()));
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
      column={which}
      ref={(box) => (boxes = [...boxes.filter((other) => other.isConnected), box])}
      onScroll={follow}
    />
  );
  return (
    <Show when={props.isSplit} fallback={<div class="diff-lines">{column('both')}</div>}>
      <div class="diff-lines split">
        {column('old')}
        {column('new')}
      </div>
    </Show>
  );
}

function Side(
  props: Props & {
    items: Item[];
    column: Column;
    ref: (box: HTMLElement) => void;
    onScroll: (event: Event) => void;
  },
) {
  const parts = createMemo<Part[]>(() =>
    props.items.flatMap((item): Part[] => {
      if (item.kind === 'gap') return [item];
      const rows: Row[] =
        props.column === 'both'
          ? item.lines
          : pairs(item.lines).map((pair) => (props.column === 'old' ? pair.left : pair.right));
      return blocks(rows).map((rows) => ({ kind: 'block', rows }));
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
      ref={[props.ref, sizes(() => ({ digits: gutter(), columns: columns() }))]}
    >
      <For each={parts()}>
        {(part) =>
          part.kind === 'gap' ? (
            <GapRow state={props.state} gap={part.gap} column={props.column} />
          ) : (
            <Block
              rows={part.rows}
              column={props.column}
              numbers={numbers()}
              digits={digits()}
              marked={props.marked}
              onPick={props.onPick}
            />
          )
        }
      </For>
    </div>
  );
}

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

function Block(props: {
  rows: Row[];
  column: Column;
  numbers: Column;
  digits: number;
  marked?: Marked;
  onPick: (lines: Marked) => void;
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
    const side = props.column === 'old' || row.sign === '-' ? 'L' : 'R';
    const line = side === 'L' ? row.old : row.new;
    const before = props.marked;
    if (event.shiftKey && before?.side === side && before.from)
      props.onPick({ side, from: Math.min(before.from, line), to: Math.max(before.from, line) });
    else props.onPick({ side, from: line, to: line });
  };

  return (
    <div
      class="block"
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
    </div>
  );
}
