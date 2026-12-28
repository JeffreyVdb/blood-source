import { createEffect, createMemo, createSignal, For, onSettled, Show } from 'solid-js';
import * as t from '#texts/actions-log';

import { clockTime } from '../../app/language';
import { Icon } from '../../design/Icon';
import { LINE, type Range } from '../../design/lines';
import { inText, Name } from '../../design/Name';
import type { Log } from './log';
import type { Shown } from './LogView';
import { paint, type Kind, type Painted } from './paint';
import { StateMark } from './parts';
import { rowsOf, type Group, type Lines } from './rows';
import { lookOf, tookInWords, type Look } from './words';

/** So many rows above and below the window are there too, for those who scroll fast. */
const BEYOND = 30;

const KINDS: Partial<Record<Kind, string>> = {
  error: t.error,
  warning: t.warning,
  notice: t.notice,
};

/** One step: its name, and below it those of its lines that are in sight. */
export function StepLog(props: {
  shown: Shown;
  log: Log;
  now: number;
  isOpen: boolean;
  onTurn: (open: boolean) => void;
  groups: Group[];
  isGroupOpen: (group: Group) => boolean;
  onGroup: (head: number, open: boolean) => void;
  hasTimes: boolean;
  /** What somebody searches for, and the line that they are at. */
  words: string;
  hit: number | undefined;
  marked: Range | undefined;
  onChoose: (line: number, more: boolean) => void;
}) {
  const step = () => props.shown.step;
  const lines = () => props.shown.lines;
  const look = (): Look => {
    const { state, result } = step();
    return lookOf({ state: state === 'done' ? 'done' : state, result });
  };
  return (
    <div class="act-step">
      <h3>
        <button
          type="button"
          disabled={!lines()}
          aria-expanded={lines() ? (props.isOpen ? 'true' : 'false') : undefined}
          onClick={() => props.onTurn(!props.isOpen)}
        >
          <span class={['act-fold', { open: props.isOpen, none: !lines() }]}>
            <Icon name="down" />
          </span>
          <StateMark look={look()} hidden />
          <span class="act-step-name">
            <Name of={step().name} />
          </span>
          <span class="num muted act-step-time">{tookInWords(step(), props.now)}</span>
        </button>
      </h3>
      <Show when={props.isOpen && lines()}>
        <Rows {...props} />
      </Show>
    </div>
  );
}

function Rows(props: Parameters<typeof StepLog>[0]) {
  let box!: HTMLDivElement;
  let all!: HTMLDivElement;
  let some!: HTMLDivElement;
  const lines = createMemo(() => props.shown.lines ?? { from: 0, to: 0 });
  const rows = createMemo(() => rowsOf(lines(), props.groups, props.isGroupOpen));
  const heads = createMemo(() => new Map(props.groups.map((group) => [group.head, group])));
  const [range, setRange] = createSignal({ first: 0, last: 0 });

  /** Which rows are near the window. */
  const look = () => {
    const top = box.getBoundingClientRect().top;
    const first = Math.max(0, Math.floor(-top / LINE) - BEYOND);
    const last = Math.min(rows().length, Math.ceil((window.innerHeight - top) / LINE) + BEYOND);
    setRange((now) =>
      now.first === first && now.last === last ? now : { first, last: Math.max(first, last) },
    );
  };
  onSettled(() => {
    look();
    window.addEventListener('scroll', look, { passive: true });
    window.addEventListener('resize', look);
    // Something above it can get another height, such as a step that is folded.
    const watch =
      typeof ResizeObserver === 'undefined' ? undefined : new ResizeObserver(() => look());
    watch?.observe(document.body);
    return () => {
      window.removeEventListener('scroll', look);
      window.removeEventListener('resize', look);
      watch?.disconnect();
    };
  });
  createEffect(
    () => rows().length,
    (length) => {
      all.style.setProperty('height', `${length * LINE}px`);
      look();
    },
  );
  createEffect(
    () => range().first,
    (first) => some.style.setProperty('transform', `translateY(${first * LINE}px)`),
  );
  createEffect(
    () => {
      const { first, last } = range();
      const now = rows();
      return last > first && first < now.length
        ? { from: now.lineAt(first), to: now.lineAt(Math.min(last, now.length) - 1) + 1 }
        : undefined;
    },
    (wanted) => {
      // Between them can be a long group that is folded. Nobody sees its lines.
      if (!wanted) return;
      const now = rows();
      let from = wanted.from;
      let before = from;
      for (let row = (now.rowOf(from) ?? 0) + 1; row < range().last && row < now.length; row += 1) {
        const line = now.lineAt(row);
        if (line !== before + 1) {
          props.log.need({ from, to: before + 1 });
          from = line;
        }
        before = line;
      }
      props.log.need({ from, to: before + 1 });
    },
  );

  const shown = createMemo(() => {
    const now = rows();
    const { first, last } = range();
    const out: number[] = [];
    for (let row = first; row < Math.min(last, now.length); row += 1) out.push(now.lineAt(row));
    return out;
  });
  const digits = () => String(lines().to).length;
  createEffect(digits, (digits) => box.style.setProperty('--digits', String(digits)));

  /** A third of the window stays above it. */
  const goTo = (event: Event) => {
    const row = rows().rowOf((event as CustomEvent<number>).detail);
    if (row === undefined) return;
    all.style.setProperty('height', `${rows().length * LINE}px`);
    const top = box.getBoundingClientRect().top + window.scrollY + row * LINE;
    window.scrollTo({ top: top - window.innerHeight / 3 });
    look();
  };

  return (
    <div
      class="act-lines"
      ref={(element) => {
        box = element;
        element.addEventListener('go-to-line', goTo);
      }}
      data-step={props.shown.step.number}
      role="region"
      tabindex="0"
      aria-label={t.linesOf({ step: inText(props.shown.step.name) })}
    >
      <div class="act-all" ref={(element) => (all = element)}>
        <div class="act-some" ref={(element) => (some = element)}>
          <For each={shown()}>
            {(line) => (
              <Row
                line={line}
                group={heads().get(line)}
                isOpen={heads().has(line) && props.isGroupOpen(heads().get(line)!)}
                onGroup={props.onGroup}
                log={props.log}
                hasTimes={props.hasTimes}
                words={props.words}
                isHit={props.hit === line}
                isMarked={
                  props.marked !== undefined &&
                  line + 1 >= props.marked.from &&
                  line + 1 <= props.marked.to
                }
                onChoose={props.onChoose}
              />
            )}
          </For>
        </div>
      </div>
    </div>
  );
}

function Row(props: {
  line: number;
  group: Group | undefined;
  isOpen: boolean;
  onGroup: (head: number, open: boolean) => void;
  log: Log;
  hasTimes: boolean;
  words: string;
  isHit: boolean;
  isMarked: boolean;
  onChoose: (line: number, more: boolean) => void;
}) {
  const one = createMemo(() => {
    props.log.version();
    return props.log.line(props.line);
  });
  const painted = createMemo((): Painted | undefined => {
    const now = one();
    return now && paint(now.text, props.words);
  });
  const damage = createMemo(() => {
    props.log.version();
    return props.log.damageAt(props.line);
  });
  const shown = () => props.line + 1;
  const text = () => (
    <Show when={damage()} fallback={<Text of={painted()} />}>
      {(lines) => <span class="act-text muted">{damageInWords(lines())}</span>}
    </Show>
  );
  return (
    <div
      class={[
        'act-line',
        painted() && `act-is-${painted()!.kind}`,
        { marked: props.isMarked, 'act-hit': props.isHit },
      ]}
    >
      <a
        class="act-n num"
        href={`#L${shown()}`}
        // The router would say of each that one is there.
        aria-current={props.isMarked ? 'true' : 'false'}
        aria-label={t.line({ number: shown() })}
        onClick={(event) => {
          if (event.ctrlKey || event.metaKey || event.button > 0) return;
          event.preventDefault();
          props.onChoose(shown(), event.shiftKey);
        }}
      >
        {shown()}
      </a>
      <Show when={props.hasTimes}>
        <span class="act-time num muted">{one() && clockTime(one()!.time)}</span>
      </Show>
      <Show when={props.group} fallback={text()}>
        {(group) => (
          <button
            class="act-group"
            type="button"
            aria-expanded={props.isOpen ? 'true' : 'false'}
            onClick={() => props.onGroup(props.line, !props.isOpen)}
          >
            <span class={['act-fold', { open: props.isOpen }]}>
              <Icon name="down" />
            </span>
            {text()}
            <span class="muted">
              {t.lines({ count: group().end - group().head - (group().closed ? 2 : 1) })}
            </span>
          </button>
        )}
      </Show>
    </div>
  );
}

/** As the text of the log says it. The numbers are those beside the lines, from 1 on. */
const damageInWords = ({ from, to }: Lines) =>
  to === from + 1 ? t.damagedLine({ number: to }) : t.damagedLines({ from: from + 1, to });

function Text(props: { of: Painted | undefined }) {
  return (
    <span class="act-text">
      <Show when={props.of && KINDS[props.of.kind]}>
        {(word) => <strong class="act-kind">{word()}</strong>}
      </Show>
      <For each={props.of?.parts ?? []}>
        {(part) => (
          <Show
            when={part.isHit}
            fallback={
              <Show when={part.looks.length > 0} fallback={part.text}>
                <span class={part.looks.map((look) => `ansi-${look}`)}>{part.text}</span>
              </Show>
            }
          >
            <mark>{part.text}</mark>
          </Show>
        )}
      </For>
    </span>
  );
}
