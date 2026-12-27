export interface Part {
  text: string;
  /** Where it leads, if it is an address. */
  href?: string;
}

/** Only these, and never what a browser would run. */
const ADDRESS = /\bhttps?:\/\/[^\s<>"'`]+/gi;
/** What usually belongs to the sentence and not to the address before it. */
const AFTER = /[.,;:!?)\]}*_]+$/;

/** Finds the addresses in a text. All parts together are the text again. */
export function linked(text: string): Part[] {
  const parts: Part[] = [];
  let done = 0;
  for (const found of text.matchAll(ADDRESS)) {
    let address = found[0];
    const end = AFTER.exec(address)?.[0] ?? '';
    // A bracket that was opened in the address is a part of it: …/Blood_(disambiguation)
    const opens = address.includes('(') && end.startsWith(')');
    address = address.slice(0, address.length - end.length + (opens ? 1 : 0));
    if (!URL.canParse(address)) continue;
    if (found.index > done) parts.push({ text: text.slice(done, found.index) });
    parts.push({ text: address, href: address });
    done = found.index + address.length;
  }
  if (done < text.length) parts.push({ text: text.slice(done) });
  return parts;
}
