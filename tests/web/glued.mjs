// Finds sentences that are made of pieces, in a page with the texts of `scripts/pack-i18n --made-up`.
// Each of those stands in brackets, with tildes before the last one: "[Ŝîĝñ îñ ~~~]". What fills a slot
// has none of its own.

/**
 * To be run in the page. Says what is wrong with its texts, in words:
 *
 * - a text inside another one, and one that has lost its end or its beginning, wherever it stands;
 * - two texts beside each other in one line, of which the first is no whole sentence. What stands in a
 *   box of its own, such as a label, a button or a fact, is not in one line with its neighbour.
 */
export function findGlued() {
  // Files and what people wrote have brackets of their own.
  const FOREIGN =
    "pre, code, bdi, textarea, script, style, .rendered, [dir=auto]";
  // Times and sizes come whole from elsewhere and fill a value, as in "Made <just now>".
  const SIZE = /\[[\d.,]+ (?:ƀýţéš?|[ĶṀĜŢ]Ɓ) ~+\]/g;
  const CONTROL = "button, select, .button, .label, .sr";
  const found = new Set();
  const near = (text, at) =>
    text.slice(Math.max(0, at - 40), at + 40).replace(/\s+/g, " ");

  const whole = (text) => {
    let isOpen = false;
    text = text.replace(SIZE, "\u25a1");
    for (const { 0: mark, index } of text.matchAll(/\[|~\]/g)) {
      const isBegin = mark === "[";
      if (isBegin === isOpen)
        found.add(
          `${isBegin ? "a text in a text, or without its end" : "a text without its beginning"}: ${near(text, index)}`,
        );
      isOpen = isBegin;
    }
    if (isOpen) found.add(`a text without its end: ${near(text, text.length)}`);
  };
  const beside = (line) => {
    for (const { 0: words, 1: last, index } of line.matchAll(
      /(\S)\s*~+\][\s,;]*\[/g,
    ))
      if (!/[.!?…:]/.test(last))
        found.add(`two texts in one line: ${near(line, index + words.length)}`);
  };

  let all = "";
  let line = "";
  const end = () => {
    beside(line);
    line = "";
  };
  const read = (element) => {
    for (const node of element.childNodes) {
      if (node.nodeType === Node.TEXT_NODE) {
        all += node.data;
        line += node.data;
      } else if (node.nodeType === Node.ELEMENT_NODE) {
        if (node.matches(`${FOREIGN}, time`)) {
          line += "\u25a1";
          continue;
        }
        const { display } = getComputedStyle(node);
        const isInLine = display === "inline" && !node.matches(CONTROL);
        if (!isInLine || node.localName === "br") end();
        read(node);
        if (!isInLine) end();
      }
    }
  };
  read(document.body);
  end();
  whole(all);

  whole(document.title);
  for (const element of document.querySelectorAll("*"))
    for (const name of ["aria-label", "title", "placeholder", "alt"]) {
      const words = element.getAttribute(name) ?? "";
      whole(words);
      for (const row of words.split("\n")) beside(row);
    }
  return [...found];
}
