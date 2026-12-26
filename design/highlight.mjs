// Colours the Blood examples in ui/*.html with the language's own TextMate grammar (design/syntax/, MIT, by Anomaly).
//   npm install --no-save shiki && node design/highlight.mjs
// Marks in the pages say which lines go where: <!-- blood 8-18 --> ... <!-- /blood -->
import { readFileSync, writeFileSync } from "node:fs";
import { createHighlighter } from "shiki";

const at = (p) => new URL(p, import.meta.url);
const source = readFileSync(at("syntax/refs.blood"), "utf8").trimEnd();
const grammar = { ...JSON.parse(readFileSync(at("syntax/blood.tmLanguage.json"), "utf8")), name: "blood" };

// First match wins. The server is to map the grammar's scopes to the same classes.
const CLASSES = [["comment", "co"], ["string", "st"], ["constant.character", "st"], ["constant.numeric", "nu"], ["constant.language", "nu"], ["entity.name.function", "fn"],
  ["entity.name.type", "ty"], ["support.type", "ty"], ["variable.other.enummember", "ty"], ["annotation", "at"], ["entity.name.attribute", "at"], ["keyword.operator", ""], ["keyword", "kw"], ["storage", "kw"]];
const theme = { name: "classes", type: "light", colors: { "editor.foreground": "#000000", "editor.background": "#ffffff" }, settings: [] };
const shiki = await createHighlighter({ langs: [grammar], themes: [theme] });
const { tokens } = shiki.codeToTokens(source, { lang: "blood", theme: "classes", includeExplanation: true });
const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const kind = (scopes) => {
  for (const { scopeName } of [...scopes].reverse()) for (const [s, c] of CLASSES) if (scopeName.startsWith(s) || scopeName.includes(`.${s}.`)) return c;
  return "";
};
const lines = tokens.map((line) => {
  const run = [];
  for (const { content, scopes } of line.flatMap((t) => t.explanation ?? [])) {
    const c = kind(scopes), last = run.at(-1);
    if (last && last.c === c) last.s += content; else run.push({ c, s: content });
  }
  return run.map(({ c, s }) => (c ? `<i class="${c}">${esc(s)}</i>` : esc(s))).join("");
});
for (const name of ["index", "system"]) {
  const file = at(`../ui/${name}.html`), html = readFileSync(file, "utf8");
  writeFileSync(file, html.replace(/<!-- blood (\d+)-(\d+) -->[\s\S]*?<!-- \/blood -->/g, (_, a, b) =>
    `<!-- blood ${a}-${b} -->` + lines.slice(a - 1, b).map((l, i) => `<span class="n">${+a + i}</span>${l}`).join("\n") + "<!-- /blood -->"));
}
