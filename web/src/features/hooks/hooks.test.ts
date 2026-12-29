import { readFileSync } from 'node:fs';
import { expect, it } from 'vitest';
import { ApiError } from '../../api/client';
import type { Hook } from '../../api/shapes-hooks';
import { bodyOf, headerLines, losesHeader, readable, wrongAt } from './body';
import {
  choiceOf,
  eventInWords,
  EVENTS,
  EVERYTHING,
  isIncluded,
  wantedInWords,
  withBelow,
  withoutIncluded,
} from './events';
import { KINDS } from './kinds';
import { deliveryAddress, nameOf, placeOf } from './place';

const server = readFileSync('../server/src/hooks/events.blood', 'utf8');
const kinds = EVENTS.flatMap(({ events }) => events);
const all = kinds.flatMap(withBelow);
const names = all.map(({ name }) => name);

it('offers every event that the server knows, once', () => {
  const types = /TYPES: \[str; \d+\] = \[(.*?)\n\]/s.exec(server)?.[1] ?? '';
  const known = [...types.matchAll(/"(\w+)"/g)].map((found) => found[1]);
  expect(known.length).toBeGreaterThan(20);
  expect([...names].sort()).toEqual([...known].sort());
});

it('offers every service that the server knows, and sends only what it has', () => {
  const services = readFileSync('../server/src/hooks/services.blood', 'utf8');
  const lists = [...services.matchAll(/priv const (?:CHATS|FETCHERS): .*? = \[(.*?)\]/g)];
  const known = lists.flatMap(([, list = '']) => [...list.matchAll(/"(\w+)"/g)].map((m) => m[1]));
  expect(known).toHaveLength(10);
  expect(KINDS.filter((kind) => !kind.isProgram).map(({ value }) => value)).toEqual(known);
  const values = { 'hook-target': ' -5 ', 'hook-thread': '7', 'hook-method': 'GET' };
  const telegram = bodyOf({ ...values, 'hook-kind': 'telegram' }, ['push']);
  expect(telegram).toMatchObject({ kind: 'telegram', target: '-5', thread: '7' });
  expect(telegram).not.toHaveProperty('method');
  expect(bodyOf({ ...values, 'hook-kind': 'slack' }, ['push'])).not.toHaveProperty('target');
  const at = (what: string) =>
    wrongAt(new ApiError('status', 'No.', 422, { code: 'bad-webhook-part', values: { what } }))?.at;
  expect([at('room'), at('token'), at('format')]).toEqual([
    'hook-target',
    'hook-secret',
    undefined,
  ]);
});

it('knows what comes along with an event, as the server does', () => {
  const groups = /fn group_of.*?\n}/s.exec(server)?.[0] ?? '';
  const inGroup = (group: string) => {
    const [, events = ''] = new RegExp(`^ +(".*") => "${group}",$`, 'm').exec(groups) ?? [];
    return [...events.matchAll(/"(\w+)"/g)].map((found) => found[1] ?? '');
  };
  const reviews = ['approved', 'rejected', 'comment'].map((name) => `pull_request_review_${name}`);
  const along: Record<string, string[]> = {
    issues: ['issues_only', 'issue_comment', ...inGroup('issues')],
    pull_request: [
      ...['pull_request_only', 'pull_request_comment', 'pull_request_review'],
      ...reviews,
      ...inGroup('pull_request'),
    ],
    pull_request_review: reviews,
  };
  expect(along.issues?.length).toBe(5);
  for (const event of all)
    expect([
      event.name,
      withBelow(event)
        .slice(1)
        .map(({ name }) => name)
        .sort(),
    ]).toEqual([event.name, (along[event.name] ?? []).sort()]);
});

it('says what a webhook asked for', () => {
  expect(choiceOf(['push'])).toBe('push');
  expect(choiceOf([...EVERYTHING, 'issue_label'])).toBe('all');
  expect(choiceOf(['push', 'fork'])).toBe('some');
  expect(isIncluded(['issues'], 'issue_label')).toBe(true);
  expect(isIncluded(['issue_label'], 'issues')).toBe(false);
  expect(isIncluded(['issues'], 'issues')).toBe(false);
  expect(isIncluded(['pull_request'], 'pull_request_review_approved')).toBe(true);
  expect(withoutIncluded(['issues', 'issue_label', 'push', 'from_later'])).toEqual([
    'issues',
    'push',
    'from_later',
  ]);
  expect(eventInWords('from_later')).toBe('from_later');
  expect(wantedInWords(['push', 'fork'])).toContain('Pushes');
  expect(wantedInWords(EVERYTHING)).not.toContain('Pushes');
});

it('sends what is secret only when somebody typed it or takes it away', () => {
  const values = { 'hook-url': ' https://ci.example.org/ ', 'hook-active': 'on' };
  const plain = bodyOf(values, ['push']);
  expect(plain).toMatchObject({
    url: 'https://ci.example.org/',
    branch_filter: '*',
    is_active: true,
    events: ['push'],
  });
  expect(plain).not.toHaveProperty('secret');
  expect(plain).not.toHaveProperty('authorization');
  expect(bodyOf({ ...values, 'hook-secret': ' a ' }, [])).toHaveProperty('secret', ' a ');
  expect(bodyOf({ ...values, 'hook-secret-drop': 'on' }, [])).toHaveProperty('secret', '');
  const both = { ...values, 'hook-authorization': 'Bearer b', 'hook-authorization-drop': 'on' };
  expect(bodyOf(both, [])).toHaveProperty('authorization', 'Bearer b');
  expect(bodyOf({}, [])).toHaveProperty('is_active', false);
});

const hook = { url: 'https://ci.example.org/', has_authorization: true } as Hook;

it('warns when a new address would lose the header', () => {
  expect(losesHeader(hook, { 'hook-url': 'https://ci.example.org/' })).toBe(false);
  expect(losesHeader(hook, { 'hook-url': 'https://other.example.org/' })).toBe(true);
  const again = { 'hook-url': 'https://other.example.org/', 'hook-authorization': 'x' };
  expect(losesHeader(hook, again)).toBe(false);
  expect(losesHeader({ ...hook, has_authorization: false }, { 'hook-url': 'x' })).toBe(false);
  expect(losesHeader(undefined, { 'hook-url': 'x' })).toBe(false);
});

it('puts an error at its field', () => {
  const refused = (code: string) => new ApiError('status', 'No.', 422, { code });
  expect(wrongAt(refused('webhook-internal'))).toEqual({ at: 'hook-url', text: 'No.' });
  expect(wrongAt(refused('bad-webhook-filter'))?.at).toBe('hook-branches');
  expect(wrongAt(refused('too-many'))).toBeUndefined();
});

it('shows bodies and headers as text', () => {
  expect(readable('{"a":[1]}')).toBe('{\n  "a": [\n    1\n  ]\n}');
  expect(readable('<b>not JSON')).toBe('<b>not JSON');
  expect(headerLines({ Server: '<i>', 'X-A': 'b' })).toBe('Server: <i>\nX-A: b');
});

it('finds its addresses in all four places', () => {
  const hooks = {} as never;
  const repo = { owner: 'ada', name: 'c#', archived: true };
  const place = placeOf({ page: 'settings', repo, hooks });
  expect(place).toMatchObject({
    here: '/ada/c%23/settings/hooks',
    api: '/api/blood-source/v1/repos/ada/c%23/hooks',
    isArchived: true,
  });
  expect(deliveryAddress(place, { id: 3 }, 'a/b')).toBe(
    '/ada/c%23/settings/hooks/3/deliveries/a%2Fb',
  );
  expect(placeOf({ page: 'organisation-settings', account: { name: 'acme' }, hooks }).api).toBe(
    '/api/blood-source/v1/organisations/acme/hooks',
  );
  expect(placeOf({ page: 'account-settings', hooks }).here).toBe('/user/settings/hooks');
  expect(placeOf({ page: 'admin', hooks }).api).toBe('/api/blood-source/v1/admin/hooks');
  expect(nameOf({ name: '', url: 'https://ci.example.org:8443/a?b=c' })).toBe(
    'ci.example.org:8443',
  );
  expect(nameOf({ name: 'Builds', url: 'x' })).toBe('Builds');
});
