import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { leaveTo } from '../../app/leave';
import {
  control,
  field,
  open,
  problem,
  serve,
  shows,
  shut,
  text,
  waitFor,
} from '../../app/testing';

vi.mock('../../app/leave', () => ({ leaveTo: vi.fn() }));

const API = '/api/blood-source/v1';
const provider = { name: 'Pocket ID', address: '/user/oauth2/oidc' };
const invitation = { email: null, is_admin: false, expires_at: '2027-01-03T10:00:00Z' };

/** The server with an invitation, and what it was sent. */
function server(options: { invitation?: object; provider?: object | null; more?: object } = {}) {
  return serve({
    [`GET ${API}/sign-in`]: () =>
      Response.json({ provider: options.provider ?? null, password: false }),
    [`POST ${API}/invitation`]: () => Response.json({ ...invitation, ...options.invitation }),
    ...options.more,
  });
}
const create = (name: string, password: string) => {
  field('Account name').value = name;
  field('Password').value = password;
  control('Create account').click();
};

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(new Date('2026-12-28T12:00:00Z'));
  vi.mocked(leaveTo).mockReset();
});
afterEach(() => {
  vi.useRealTimers();
  shut();
});

it('creates an account with a password', async () => {
  const sent = vi.fn();
  const fetch = server({
    more: {
      [`POST ${API}/invitation/accept`]: (body: unknown) => {
        sent(body);
        return Response.json({ name: 'ada', return_to: '/' }, { status: 201 });
      },
    },
  });
  open('/invite#s3cret');
  await shows('This invitation creates your account on this server.');
  expect(text()).toContain('2027');
  expect(field('Password').autocomplete).toBe('new-password');
  create('ada', 'correct horse battery');
  await waitFor(() => expect(leaveTo).toHaveBeenCalledWith('/'));
  expect(sent).toHaveBeenCalledWith({
    code: 's3cret',
    name: 'ada',
    password: 'correct horse battery',
  });
  // The code is a secret, and addresses end up in logs.
  for (const [path] of fetch.mock.calls) expect(path).not.toContain('s3cret');
});

it('says what is wrong with the name and the password', async () => {
  server({
    more: { [`POST ${API}/invitation/accept`]: () => problem(409, 'This name is taken.') },
  });
  open('/invite#s3cret');
  await shows('Create account');
  create('ada', 'too short');
  await shows('Use at least 12 characters.');
  expect(document.activeElement).toBe(field('Password'));
  create('ada', 'é'.repeat(600));
  await shows('This password is too long.');
  create('ada', 'correct horse battery');
  await shows('This name is taken.');
  expect(document.activeElement).toBe(field('Account name'));
});

it('goes to the provider without the code in an address', async () => {
  const sent = vi.fn();
  server({
    provider,
    more: {
      [`POST ${API}/sign-in`]: (body: unknown) => {
        sent(body);
        return Response.json({ address: 'https://id.example.com/authorize?x' });
      },
    },
  });
  open('/invite#s3cret');
  await shows('Or choose a password');
  control('Pocket ID').click();
  await waitFor(() => expect(leaveTo).toHaveBeenCalledWith('https://id.example.com/authorize?x'));
  expect(sent).toHaveBeenCalledWith({ invitation: 's3cret' });
});

it('offers only the provider when the invitation is for an address', async () => {
  server({ provider, invitation: { email: 'ada@example.com', is_admin: true } });
  open('/invite#s3cret');
  await shows('It is for ada@example.com.');
  expect(text()).toContain('as an administrator');
  expect(document.querySelector('form')).toBeNull();
  control('Pocket ID');
});

it('says so when such an invitation cannot be accepted here', async () => {
  server({ invitation: { email: 'ada@example.com' } });
  open('/invite#s3cret');
  await shows('this server has none');
});

it('says when the invitation is not valid', async () => {
  server({
    more: {
      [`POST ${API}/invitation`]: () =>
        problem(403, 'This invitation is not valid.', 'bad-invitation'),
    },
  });
  open('/invite');
  await shows('This invitation is not valid.');
  expect(document.querySelector('form')).toBeNull();
});

it('does not offer a second account to somebody who is signed in', async () => {
  server({
    more: {
      [`GET ${API}/session`]: () => Response.json({ name: 'ada', full_name: '', is_admin: false }),
    },
  });
  open('/invite#s3cret');
  await shows('You are signed in as ada.');
  expect(document.querySelector('form')).toBeNull();
});
