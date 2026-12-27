/** What decides where a letter is in a field for text. */
const SAME = [
  'direction',
  'font-family',
  'font-size',
  'font-weight',
  'letter-spacing',
  'line-height',
  'padding-block-start',
  'padding-inline-end',
  'padding-inline-start',
  'tab-size',
  'text-align',
  'word-spacing',
];

/**
 * Where the letter at `place` is, from the upper left corner of a field. Browsers don't say it for
 * a `<textarea>`, so the text is laid out once more, out of sight.
 */
export function caretAt(field: HTMLTextAreaElement, place: number) {
  const style = getComputedStyle(field);
  const copy = document.createElement('div');
  for (const name of SAME) copy.style.setProperty(name, style.getPropertyValue(name));
  copy.style.setProperty('position', 'absolute');
  copy.style.setProperty('visibility', 'hidden');
  copy.style.setProperty('inset', '0 auto auto 0');
  copy.style.setProperty('width', `${field.clientWidth}px`);
  copy.style.setProperty('white-space', 'pre-wrap');
  copy.style.setProperty('overflow-wrap', 'break-word');
  copy.textContent = field.value.slice(0, place);
  const mark = copy.appendChild(document.createElement('span'));
  mark.textContent = '\u200b';
  document.body.append(copy);
  const { offsetLeft: left, offsetTop: top, offsetHeight: height } = mark;
  copy.remove();
  return { left, top: top - field.scrollTop, height };
}
