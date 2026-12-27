/** Somebody's work in Blood Source, as scripts/pack-notices writes it down. */
export interface Notice {
  name: string;
  licence: string;
  /** Plain words and full texts, in their order. */
  parts: { text: string; full: boolean }[];
}

/**
 * Reads THIRD-PARTY-NOTICES.md. Texts of licences are between fences and can have anything in them,
 * also lines that look like a heading.
 */
export function readNotices(file: string): Notice[] {
  const found: Notice[] = [];
  let fence = '';
  let lines: string[] = [];
  const end = (full: boolean) => {
    const text = lines.join('\n');
    if (text.trim()) found.at(-1)?.parts.push({ text: full ? text : text.trim(), full });
    lines = [];
  };
  for (const line of file.split('\n')) {
    const heading = fence ? null : /^## (.+) \(([^()]+)\)$/.exec(line);
    if (heading) {
      end(false);
      found.push({ name: heading[1] ?? '', licence: heading[2] ?? '', parts: [] });
    } else if (fence ? line === fence : line.startsWith('```')) {
      end(fence !== '');
      fence = fence ? '' : (/^`+/.exec(line)?.[0] ?? '');
    } else {
      lines.push(line);
    }
  }
  end(false);
  return found;
}
