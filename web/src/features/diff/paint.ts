import { CLASSES } from '../../design/lines';
import { piecesOf, type Line } from './rows';

/** Puts the lines of a block into the page. Everything is text, and stays text. */

/** The numbers and signs at the left. They are not selected with the text. */
export function gutterText(
  line: Line | undefined,
  digits: number,
  side: 'both' | 'old' | 'new',
): string {
  const number = (at = 0) => (at ? String(at) : '').padStart(digits);
  if (!line) return '';
  if (side === 'both') return `${number(line.old)} ${number(line.new)} ${line.sign}`;
  return `${number(side === 'old' ? line.old || line.new : line.new || line.old)} ${line.sign}`;
}

const TAGS = { '+': 'ins', '-': 'del' } as const;

/** Lines with the same sign lie together in one element, which gives them their ground. */
function inRuns(
  into: HTMLElement,
  lines: readonly (Line | undefined)[],
  put: (into: Node, line: Line) => void,
) {
  const all = document.createDocumentFragment();
  let run: { sign: string; to: Node } | undefined;
  for (const line of lines) {
    const sign = line ? line.sign : 'void';
    if (run?.sign !== sign) {
      const element =
        sign === ' '
          ? all
          : all.appendChild(document.createElement(TAGS[sign as '+' | '-'] ?? 'span'));
      if (sign === 'void') (element as HTMLElement).className = 'void';
      run = { sign, to: element };
    }
    if (line) put(run.to, line);
    run.to.appendChild(document.createTextNode('\n'));
  }
  all.normalize();
  into.replaceChildren(all);
}

export function putGutter(
  into: HTMLElement,
  lines: readonly (Line | undefined)[],
  digits: number,
  side: 'both' | 'old' | 'new',
) {
  inRuns(into, lines, (to, line) =>
    to.appendChild(document.createTextNode(gutterText(line, digits, side))),
  );
}

export function putLines(
  into: HTMLElement,
  lines: readonly (Line | undefined)[],
  inColour: boolean,
) {
  inRuns(into, lines, (to, line) => {
    if (inColour) {
      for (const { text, kind, isChanged } of piecesOf(line.text, line.marks, line.words)) {
        const name = CLASSES[kind] ?? '';
        if (!isChanged && !name) {
          to.appendChild(document.createTextNode(text));
          continue;
        }
        const part = document.createElement(isChanged ? 'mark' : 'i');
        if (name) part.className = name;
        part.textContent = text;
        to.appendChild(part);
      }
    } else to.appendChild(document.createTextNode(line.text));
    // Drawn by the style sheet: it is not in the file, so nobody copies it.
    if (line.isUnended || line.isCut) {
      const end = document.createElement('span');
      end.className = 'line-end';
      end.dataset.words = line.isCut
        ? 'the rest of the line is not shown'
        : 'no line feed at the end';
      to.appendChild(end);
    }
  });
}
