/** What the server says about webhooks, in the same shape wherever they are. docs/WEB.md has it. */

export interface Hook {
  id: number;
  kind: string;
  name: string;
  url: string;
  method: string;
  content_type: string;
  /** What is secret is never shown again, only that it is there. */
  has_secret: boolean;
  has_authorization: boolean;
  events: string[];
  branch_filter: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  /** Of the last delivery that is over. */
  last_state: 'done' | 'failed' | null;
  last_at: string | null;
  /** Who answers for it: the server sends only as long as they may administer the place. */
  maker: string | null;
  /** `maker` if the server switched it off because of them. */
  off_because: string | null;
  /** Of a chat or another service: its chat, room or package, and what else it has to know. */
  target: string;
  thread: string;
  login: string;
  manifest: string;
  visibility: string;
  with_secrets: boolean;
}

export type DeliveryState = 'waiting' | 'done' | 'failed';

/** What a line of the log and the page of a delivery both say. */
export interface DeliveryFacts {
  uuid: string;
  event: string;
  state: DeliveryState;
  attempts: number;
  created_at: string;
  tried_at: string | null;
  /** When it is tried again. */
  next_at: string | null;
  took_ms: number | null;
  /** Why the last try did not work, in the words of the server. Empty if it did. */
  problem: string;
}

export interface DeliveryLine extends DeliveryFacts {
  repeats: boolean;
  /** Of the last answer, if there was one. */
  status: number | null;
}

export interface Delivery extends DeliveryFacts {
  /** The uuid of the one that this repeats. */
  repeats: string | null;
  finished_at: string | null;
  request: { url: string; http_method: string; headers: Record<string, string>; body: string };
  /** Everything in it is what another server wrote. If `is_hidden`, the request had something secret in it, and only the
   * status and the size of the body are kept. */
  response: {
    status: number;
    headers: Record<string, string>;
    body: string;
    size: number;
    is_hidden: boolean;
  } | null;
}

/** The section says which of these are there: the rest is `null`. */
export interface HooksView {
  most: number;
  list: Hook[] | null;
  hook: Hook | null;
  deliveries: DeliveryLine[] | null;
  total: number;
  at: number;
  size: number;
  delivery: Delivery | null;
}

/** Whose settings the page is about, as far as webhooks care. */
export type HooksData = { hooks: HooksView } & (
  | { page: 'settings'; repo: { owner: string; name: string; archived: boolean } }
  | { page: 'organisation-settings'; account: { name: string } }
  | { page: 'account-settings' }
  | { page: 'admin' }
);
