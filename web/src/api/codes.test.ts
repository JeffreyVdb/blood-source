import { readdirSync, readFileSync } from 'node:fs';
import { expect, it } from 'vitest';
import type { Values } from './client';
import { wordsFor } from './words';

const list = readFileSync('../server/src/errors/codes.txt', 'utf8');

it('knows only codes that the server has', () => {
  const known = new Set(['unreachable', 'bad-format', ...list.match(/^[a-z][a-z0-9-]*/gm)!]);
  const used = readdirSync('src', { recursive: true, encoding: 'utf8' })
    .filter((name) => /\.tsx?$/.test(name) && !name.includes('.test.'))
    .flatMap((name) => [...readFileSync(`src/${name}`, 'utf8').matchAll(/\.code === '([^']*)'/g)])
    .map(([, code]) => code!);
  expect(used.length).toBeGreaterThan(5);
  expect(used.filter((code) => !known.has(code))).toEqual([]);
});

// Codes that only programs get to see, because the interface never asks for such a thing. They have no
// text here: should one arrive all the same, the sentence of the server is shown.
const ONLY_PROGRAMS = new Set(
  `
  activity-always-shown agent-picture bad-archive bad-authorization bad-check-address bad-check-name
  bad-check-state bad-chunked-body bad-close-reason bad-date bad-direction bad-file-count bad-id
  bad-issue-sort bad-issue-state bad-issue-type bad-merge-style bad-operation bad-order
  bad-permission bad-reaction bad-ref-kind bad-rule-order bad-sort bad-update-style bad-verdict
  bad-webhook-content-type bad-webhook-method date-too-early email-always-hidden field-missing
  fields-contradict file-exists file-too-large form-is-no-file log-complete log-full log-gap new-branch-exists no-annotated-tag no-labels
  no-licence-templates no-linked-assets no-limited-token-here no-merge-patch no-mirrors no-organisation-email
  no-password-by-administrator no-preview no-project-workflows no-pronouns no-read-only-keys
  no-restricted-accounts no-sudo no-team-repositories no-team-reviewers no-git-hooks
  not-base64 not-pinned not-possible-yet not-there-yet nothing-changed nul-in-message nul-in-text
  object-format-undecided one-board other-object-format path-missing profile-always-public
  ref-changed-twice rule-not-enforced several-authorizations token-scope-missing too-large-picture too-many-checks
  webhook-event-unknown webhook-kind-unknown job-done bad-job-report no-ephemeral-runners runner-not-approved
  too-many-runs-from-jobs no-teams-here team-of-role team-right no-such-team
  `.match(/\S+/g),
);

it('has a text for each error that a person can see', async () => {
  const lines = [...list.matchAll(/^([a-z][a-z0-9-]*) (\{.*?\}) (.+)$/gm)];
  expect(lines.length).toBeGreaterThan(100);
  const without = new Set<string>();
  for (const [line, code, values] of lines) {
    const words = await wordsFor(code, JSON.parse(values!) as Values, '');
    if (!words) without.add(code!);
    expect(words, line).not.toMatch(/undefined|NaN|\[object/);
  }
  expect([...without].sort()).toEqual([...ONLY_PROGRAMS].sort());
});

it('counts, and keeps the words of the server for what it does not know', async () => {
  expect(await wordsFor('too-many-attempts', { seconds: 1 }, '')).toMatch(/ 1 second\./);
  expect(await wordsFor('too-many-attempts', { seconds: 7 }, '')).toMatch(/ 7 seconds\./);
  expect(await wordsFor('from-the-future', {}, 'As it was.')).toBe('As it was.');
  expect(await wordsFor(undefined, {}, 'Bad gateway')).toBe('Bad gateway');
});
