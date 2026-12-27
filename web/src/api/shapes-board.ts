import type { OfRepo } from './shapes';

/** The board of a repository: docs/WEB.md and docs/ISSUES-AND-MERGE-REQUESTS.md say what it promises. */

export interface LabelLine {
  name: string;
  /** Six hexadecimal digits. */
  color: string;
}

/** An issue or merge request as a card shows it. */
export interface Card {
  number: number;
  title: string;
  kind: 'issue' | 'merge';
  state: 'open' | 'closed' | 'merged';
  /** Why an issue is closed. */
  reason: 'done' | 'not-planned' | 'duplicate' | null;
  draft: boolean;
  comments: number;
  labels: LabelLine[];
  /** Names of accounts. */
  assignees: string[];
  milestone: string | null;
  /** The end of a day in UTC. */
  due: string | null;
  updated: string;
}

export interface Column {
  /** Below 0 as long as nobody has changed the board. The server knows those numbers afterwards, too. */
  id: number;
  name: string;
  /** Six hexadecimal digits, or nothing. */
  color: string;
  /** Moving the card of an issue here closes the issue. At most one column is this. */
  done: boolean;
  limit: number | null;
  /** All cards, not only those in this answer. */
  count: number;
}

export interface FilledColumn extends Column {
  /** The first ones. */
  cards: Card[];
  more: boolean;
  /** Another text as soon as a card came or went, or its issue changed. Only for comparing. */
  version: string;
}

/** `/{owner}/{repo}/board` */
export interface BoardData extends OfRepo {
  page: 'board';
  columns: FilledColumn[];
  /** Open issues without a card. */
  unplaced: number;
  stored: boolean;
  /** For showing buttons. The server decides about each change again. */
  editable: boolean;
}
