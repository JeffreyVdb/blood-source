import { useLocation, useNavigate } from '@solidjs/router';
import { createEffect, createMemo, createSignal, For, Show } from 'solid-js';
import type { Code as CodeData } from '../api/shapes';
import { useActions } from '../app/actions';
import { CopyButton } from './CopyButton';
import { Dialog } from './Dialog';
import { SendButton, TextField } from './Field';
import { createForm } from '../app/form';
import {
  blocksOf,
  paintLine,
  readRange,
  widest,
  writeRange,
  type Block,
  type Range,
} from './lines';

/** The height of a line in CSS pixels, as in ui/blood.css. */
export const LINE = 22;
/** Colours are there before a block comes onto the screen, also when somebody scrolls fast. */
const NEAR = '1500px 0px';
/** Lines above the one that a link points to. */
const ABOVE = 5;

/**
 * A file, with line numbers. All of its text is in the document from the start, in blocks of 100
 * lines, so searching in the page and selecting work for all of it. A block gets its colours when
 * it comes near the screen, and one that is far away costs no layout.
 *
 * `#L10` and `#L10-L20` in the address mark lines. A click on a number makes such an address,
 * with Shift up to that number. `l` asks for a line, for those without a mouse.
 */
export function Code(props: {
  code: CodeData;
  /** What it is, for a screen reader: the path of the file. */
  label: string;
}) {
  const location = useLocation();
  const navigate = useNavigate();
  let box: HTMLElement | undefined;
  const blocks = createMemo(() => blocksOf(props.code));
  const count = () => props.code.lines.length;
  const marked = createMemo(() => {
    const range = readRange(location.hash);
    return range && range.from <= count()
      ? { from: range.from, to: Math.min(range.to, count()) }
      : undefined;
  });
  const [asking, setAsking] = createSignal(false);

  const mark = (range: Range) =>
    navigate(location.pathname + location.search + writeRange(range), {
      replace: true,
      scroll: false,
    });

  // Goes to the marked lines when the page opens and when the address changes, unless they are
  // on the screen already, as after a click on a number.
  createEffect(marked, (range) => {
    // After the blocks have got their sizes.
    const frame = requestAnimationFrame(() => box && range && goTo(box, range));
    return () => cancelAnimationFrame(frame);
  });

  useActions(() => [
    {
      words: 'Go to line',
      group: 'This file',
      icon: 'arrow',
      keys: 'l',
      run: () => setAsking(true),
    },
  ]);

  const pick = (event: MouseEvent) => {
    const line = lineAt(event);
    if (!line || line > count()) return;
    event.preventDefault();
    const before = marked();
    mark(
      event.shiftKey && before
        ? { from: Math.min(before.from, line), to: Math.max(before.from, line) }
        : { from: line, to: line },
    );
  };

  return (
    <div class="lines-box">
      <div
        class="lines"
        role="region"
        aria-label={props.label}
        tabindex="0"
        ref={[
          (element) => (box = element),
          sizes(() => ({ columns: widest(props.code.lines), digits: String(count()).length })),
        ]}
      >
        <Show when={marked()}>
          {(range) => (
            <div
              class="marked-lines"
              ref={sizes(() => ({ from: range().from - 1, count: range().to - range().from + 1 }))}
            />
          )}
        </Show>
        <For each={blocks()}>{(block) => <Lines block={block} onPick={pick} />}</For>
      </div>
      <Show when={marked()}>
        {(range) => (
          <div class="marked-tools sheet float">
            <span class="num">
              {range().from === range().to
                ? `Line ${range().from}`
                : `Lines ${range().from} to ${range().to}`}
            </span>
            <CopyButton
              label="Copy the text of these lines"
              text={props.code.lines.slice(range().from - 1, range().to).join('\n')}
            />
          </div>
        )}
      </Show>
      <Show when={asking()}>
        <AskForLine
          count={count()}
          onClose={() => setAsking(false)}
          onPick={(range) => {
            setAsking(false);
            mark(range);
          }}
        />
      </Show>
    </div>
  );
}

function Lines(props: { block: Block; onPick: (event: MouseEvent) => void }) {
  const last = () => props.block.first + props.block.lines.length - 1;
  const numbers = () => {
    let text = '';
    for (let line = props.block.first; line <= last(); line += 1) text += `${line}\n`;
    return text;
  };
  return (
    <div class="block" ref={sizes(() => ({ lines: props.block.lines.length }))}>
      {/* Not links: 50,000 of them would be slow, and each a stop for the Tab key. */}
      <div
        class="numbers"
        aria-hidden="true"
        data-first={props.block.first}
        onClick={(event) => props.onPick(event)}
      >
        {numbers()}
      </div>
      <pre ref={painted(() => props.block)} />
    </div>
  );
}

/** Which line somebody clicked on. The numbers of a block are one text, to keep the page small. */
function lineAt(event: MouseEvent): number | undefined {
  const numbers = event.currentTarget as HTMLElement;
  const below = event.clientY - numbers.getBoundingClientRect().top;
  const first = Number(numbers.dataset.first);
  return below < 0 ? undefined : first + Math.floor(below / LINE);
}

/** The styles that depend on the file. Set by script they are fine for the content policy. */
export function sizes(values: () => Record<string, number>) {
  let element: HTMLElement | undefined;
  createEffect(values, (now) => {
    for (const [name, value] of Object.entries(now))
      element?.style.setProperty(`--${name}`, String(value));
  });
  return (it: HTMLElement) => void (element = it);
}

/** The text of a block: at once without colours, and with them when it comes near the screen. */
function painted(block: () => Block) {
  let element: HTMLElement | undefined;
  createEffect(block, (now) => {
    if (!element) return;
    const pre = element;
    pre.textContent = `${now.lines.join('\n')}\n`;
    if (!now.marks.some((marks) => marks.length > 0)) return;
    paintNear(pre, now);
    return () => observer?.unobserve(pre);
  });
  return (it: HTMLElement) => void (element = it);
}

/** One observer for all blocks: it colours each once, when that comes near the screen. */
const waiting = new WeakMap<Element, Block>();
let observer: IntersectionObserver | undefined;

function paintNear(element: HTMLElement, block: Block) {
  if (typeof IntersectionObserver === 'undefined') return paint(element, block);
  observer ??= new IntersectionObserver(
    (seen) => {
      for (const { isIntersecting, target } of seen) {
        const block = isIntersecting && waiting.get(target);
        if (!block) continue;
        waiting.delete(target);
        observer?.unobserve(target);
        paint(target as HTMLElement, block);
      }
    },
    { rootMargin: NEAR },
  );
  waiting.set(element, block);
  observer.observe(element);
}

function paint(element: HTMLElement, block: Block) {
  // Replacing text would drop the selection of somebody who is just marking it. Then later.
  const selection = document.getSelection();
  if (selection && !selection.isCollapsed && selection.containsNode(element, true)) {
    setTimeout(() => element.isConnected && paintNear(element, block), 2000);
    return;
  }
  const all = document.createDocumentFragment();
  block.lines.forEach((line, at) => {
    paintLine(all, line, block.marks[at]);
    all.appendChild(document.createTextNode('\n'));
  });
  element.replaceChildren(all);
}

function goTo(box: HTMLElement, range: Range) {
  const top = box.getBoundingClientRect().top + (range.from - 1) * LINE;
  const bottom = top + (range.to - range.from + 1) * LINE;
  if (top >= ABOVE * LINE && Math.min(bottom, top + LINE) <= window.innerHeight - LINE) return;
  window.scrollTo({ top: window.scrollY + top - ABOVE * LINE });
}

function AskForLine(props: { count: number; onPick: (range: Range) => void; onClose: () => void }) {
  const { busy, at, submit } = createForm<'line'>({
    send: async ({ line }) => {
      const range = readRange(`L${line.replace(/\s/g, '')}`);
      if (range && range.from <= props.count) props.onPick(range);
    },
    check: ({ line }) => {
      const range = readRange(`L${line.replace(/\s/g, '')}`);
      if (!range) return { at: 'line', text: 'Type a number such as 10, or lines such as 10-20.' };
      if (range.from > props.count)
        return { at: 'line', text: `This file has ${props.count} lines.` };
      return undefined;
    },
  });
  return (
    <Dialog title="Go to line" onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit} novalidate>
        <TextField
          name="line"
          label="Line"
          hint={`From 1 to ${props.count}. For several lines, type 10-20.`}
          error={at('line')}
        />
        <SendButton busy={busy()}>Go</SendButton>
      </form>
    </Dialog>
  );
}
