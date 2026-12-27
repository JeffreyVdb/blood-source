import { onSettled } from 'solid-js';
import * as t from '#texts/one-merge';
import type { Talk } from '../../api/shapes-merges';
import { sizes } from '../../design/sizes';
import { putGutter, putLines } from '../diff/paint';
import { linesOfHunk } from './hunk';
import '../diff/diff.css';

/** The lines that a conversation is about, as they were when it began. */
export function Hunk(props: { talk: Talk }) {
  let gutter: HTMLElement | undefined;
  let text: HTMLElement | undefined;
  const lines = () => {
    const { hunk, side, first, last } = props.talk;
    return linesOfHunk(hunk, side, first, last);
  };
  const digits = () =>
    String(Math.max(1, ...lines().flatMap((line) => [line.old, line.new]))).length;
  onSettled(() => {
    if (gutter) putGutter(gutter, lines(), digits(), 'both');
    if (text) putLines(text, lines(), false);
  });
  return (
    <div class="diff-lines hunk">
      <div
        class="lines changed-lines"
        role="group"
        tabindex="0"
        aria-label={t.linesThen}
        ref={sizes(() => ({
          digits: 2 * digits() + 3,
          columns: Math.max(...lines().map((line) => line.text.length)),
        }))}
      >
        <div class="block" ref={sizes(() => ({ lines: lines().length }))}>
          <div class="numbers" aria-hidden="true" ref={(element) => (gutter = element)} />
          <pre ref={(element) => (text = element)} />
        </div>
      </div>
    </div>
  );
}
