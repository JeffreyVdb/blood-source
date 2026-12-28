import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { forgetAllAtOnce } from '../../api/page';
import type { WaysInData } from '../../api/shapes-settings';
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

// The browser tests have no identity provider. tests/signin/run.py has one, without a browser.

const { leaveTo } = vi.hoisted(() => ({ leaveTo: vi.fn(() => new Promise<never>(() => {})) }));
vi.mock('../../app/leave', () => ({ leaveTo }));

const PAGE = '/user/settings/sign-in';
const IDENTITIES = '/api/blood-source/v1/identities';
const ways = (more: Partial<WaysInData>): WaysInData => ({
  page: 'account-settings',
  section: 'sign-in',
  password: true,
  provider: 'Sign in with Example',
  identities: [],
  sessions: [],
  ...more,
});
const connected = {
  issuer: 'https://id.example',
  subject: 'x-1',
  connected_at: '2026-12-01T10:00:00Z',
  last_used_at: null,
};
const page = (data: WaysInData) => ({
  'GET /api/blood-source/v1/session': () =>
    Response.json({ name: 'dot', full_name: '', is_admin: false }),
  [`GET /api/blood-source/v1/page${PAGE}`]: () => Response.json(data),
});

beforeEach(forgetAllAtOnce);
afterEach(() => {
  shut();
  leaveTo.mockClear();
});

test('connecting asks for the password, says when it is wrong, and goes to the provider', async () => {
  const sent: unknown[] = [];
  serve({
    ...page(ways({})),
    [`POST ${IDENTITIES}`]: (body) => {
      sent.push(body);
      return sent.length === 1
        ? problem(401, 'The name or the password is wrong.', 'wrong-password')
        : Response.json({ address: 'https://id.example/authorize?state=1' });
    },
  });
  open(PAGE);
  await shows('Connect: Sign in with Example');
  control('Connect: Sign in with Example').click();
  await shows('Enter your password.');
  expect(sent).toEqual([]);
  field('Your password').value = 'secret words';
  control('Connect: Sign in with Example').click();
  await shows('This is not your password.');
  control('Connect: Sign in with Example').click();
  await waitFor(() => expect(leaveTo).toHaveBeenCalledWith('https://id.example/authorize?state=1'));
  expect(sent[1]).toEqual({ password: 'secret words' });
});

test('without a password, an old session leads to signing in again', async () => {
  serve({
    ...page(ways({ password: false })),
    [`POST ${IDENTITIES}`]: () =>
      problem(
        403,
        'You signed in a while ago. Sign in again, then you can do this.',
        'sign-in-again',
      ),
  });
  open(PAGE);
  await shows('Connect: Sign in with Example');
  expect(text()).not.toContain('Your password');
  control('Connect: Sign in with Example').click();
  await shows('You signed in a while ago.');
  expect(control('Go to the sign-in page').getAttribute('href')).toBe(
    '/user/login?redirect_to=%2Fuser%2Fsettings%2Fsign-in',
  );
});

test('the only way in cannot be disconnected, another one can', async () => {
  serve(page(ways({ password: false, identities: [connected] })));
  open(PAGE);
  await shows('This is your only way to sign in');
  expect(text()).not.toContain('Disconnect');
  shut();
  forgetAllAtOnce();

  serve(page(ways({ identities: [connected] })));
  open(PAGE);
  await shows('Disconnect');
  control('Disconnect');
});

test('says why connecting did not work', async () => {
  serve({
    ...page(ways({})),
    [`GET /api/blood-source/v1/page${PAGE}?error=identity-taken`]: () => Response.json(ways({})),
  });
  open(`${PAGE}?error=identity-taken`);
  await shows('This identity belongs to another account here');
});
