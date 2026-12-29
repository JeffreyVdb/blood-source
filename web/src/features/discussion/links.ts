/** Another issue or merge request, as somebody names it: `IssueMeta` of the API. */
export interface Named {
  index: number;
  owner?: string;
  repo?: string;
}

/**
 * Reads `12`, `#12`, `owner/name#12`, or the address of an issue or merge request on this server.
 * Behind a number there may be words, because the browser puts the title there.
 */
export function readNamed(text: string, origin: string): Named | undefined {
  const typed = text.trim();
  const short = /^(?:([\w.-]+)\/([\w.-]+))?#?(\d{1,15})(?:\s.*)?$/.exec(typed);
  if (short && (!short[1] || typed.includes('#'))) return made(short[3]!, short[1], short[2]);
  try {
    const url = new URL(typed);
    const parts = /^\/([\w.-]+)\/([\w.-]+)\/(?:issues|pulls)\/(\d{1,15})(?:\/.*)?$/.exec(
      url.pathname,
    );
    return url.origin === origin && parts ? made(parts[3]!, parts[1], parts[2]) : undefined;
  } catch {
    return undefined;
  }
}

const made = (index: string, owner?: string, repo?: string): Named | undefined =>
  Number(index) > 0
    ? { index: Number(index), ...(owner && repo ? { owner, repo } : {}) }
    : undefined;
