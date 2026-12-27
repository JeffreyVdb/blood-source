import { remember, remembered } from '../../app/actions';

/**
 * What somebody wrote and has not sent. It is kept in this browser, for their account alone, until
 * it is sent or thrown away. `place` names what it was written for, with the id of the repository,
 * which stays when that gets another name.
 */
export interface Draft {
  /** By the name of the field. Of several boxes with one name, all that are ticked. */
  fields: Record<string, string[]>;
  /** Which version of the text on the server it began with. */
  version?: number;
  /** When it was written, in milliseconds. */
  at: number;
}

const BEFORE = 'blood-source.draft:';
const MOST = 60;
const LONGEST_MS = 90 * 24 * 60 * 60 * 1000;

const keyOf = (account: string, place: string) => `${BEFORE}${account}:${place}`;

export function readDraft(account: string, place: string): Draft | undefined {
  return parse(remembered(keyOf(account, place)));
}

export function writeDraft(account: string, place: string, draft: Draft) {
  const key = keyOf(account, place);
  if (remembered(key) === null) tidy(MOST - 1);
  const text = JSON.stringify(draft);
  remember(key, text);
  // There is no room. Older ones make some, because this one is being written now.
  for (let most = MOST / 2; most >= 1 && remembered(key) !== text; most = Math.floor(most / 2)) {
    tidy(most);
    remember(key, text);
  }
}

export const dropDraft = (account: string, place: string) => remember(keyOf(account, place), null);

/** Leaves the newest ones. */
function tidy(most: number) {
  let all: { key: string; at: number }[];
  try {
    all = Object.keys(localStorage)
      .filter((key) => key.startsWith(BEFORE))
      .map((key) => ({ key, at: parse(localStorage.getItem(key))?.at ?? 0 }))
      .sort((a, b) => b.at - a.at);
  } catch {
    return;
  }
  const oldest = Date.now() - LONGEST_MS;
  all.forEach(({ key, at }, place) => {
    if (place >= most || at < oldest) remember(key, null);
  });
}

function parse(text: string | null): Draft | undefined {
  try {
    const draft = JSON.parse(text ?? '') as Draft;
    if (typeof draft.at !== 'number' || typeof draft.fields !== 'object') return undefined;
    return Object.values(draft.fields).every(Array.isArray) ? draft : undefined;
  } catch {
    return undefined;
  }
}

/** The ends of the names of all drafts whose place begins with `below`. */
export function draftsBelow(account: string, below: string): string[] {
  const start = keyOf(account, below);
  try {
    return Object.keys(localStorage)
      .filter((key) => key.startsWith(start))
      .map((key) => key.slice(start.length));
  } catch {
    return [];
  }
}
