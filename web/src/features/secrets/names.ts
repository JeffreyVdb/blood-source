import * as t from '#texts/secrets';

/** The server knows more names that are taken. This finds what people type by mistake, without asking it. */
export function wrongName(name: string): string | undefined {
  if (!name) return t.enterName;
  if (!/^[A-Za-z_][A-Za-z0-9_]*$/.test(name)) return t.badName;
  if (/^(GITHUB|GITEA|FORGEJO|BLOOD)_/i.test(name)) return t.takenName;
  return undefined;
}

/** The runner hides no value in logs that is shorter: it would hide half of the log. */
const HIDDEN_FROM = 3;

export const isShort = (value: string) =>
  new TextEncoder().encode(value.trim()).length < HIDDEN_FROM;
