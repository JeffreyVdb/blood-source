import * as t from '#texts/new-organisation';

/** What it means whether an organisation is public. */
export const VISIBILITIES = [
  { value: 'private', words: t.asPrivate, hint: t.privateHint },
  { value: 'public', words: t.asPublic, hint: t.publicHint },
];
