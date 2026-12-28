import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import source from '../../../../server/src/web/signin.blood?raw';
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
import { REASONS } from './reasons';

vi.mock('../../app/leave', () => ({ leaveTo: vi.fn() }));

const API = '/api/blood-source/v1';
const provider = { name: 'Pocket ID', address: '/user/oauth2/oidc' };
const offers =
  (offer: object): (() => Response) =>
  () =>
    Response.json(offer);
const person = () => Response.json({ name: 'ada', full_name: '', is_admin: false });
const note = (input: HTMLElement) =>
  document.getElementById(input.getAttribute('aria-describedby') ?? '')?.textContent;

beforeEach(() => vi.mocked(leaveTo).mockReset());
afterEach(shut);

it('has a sentence for every code that the server sends', () => {
  const part = source.slice(source.indexOf('priv fn stop_for'), source.indexOf('priv struct Away'));
  const sent = [
    ...[...part.matchAll(/=> .*?"([a-z-]+)"/g)].map((m) => m[1]),
    ...[...source.matchAll(/stop\(if .*? \{ "([a-z-]+)" \}/g)].map((m) => m[1]),
  ].filter((code) => code !== 'failed');
  expect(new Set(sent)).toEqual(new Set(Object.keys(REASONS)));
});

it('signs in with a password and goes where the server says', async () => {
  const sent = vi.fn();
  serve({
    [`GET ${API}/sign-in`]: offers({ provider: null, password: true }),
    [`POST ${API}/session`]: (body) => {
      sent(body);
      return Response.json({ name: 'ada', return_to: '/ada/engine' });
    },
  });
  open('/user/login?redirect_to=%2Fada%2Fengine');
  await shows('Account name');
  expect(document.title).toBe('Sign in: Blood Source');
  expect(field('Account name').autocomplete).toBe('username');
  expect(field('Password').autocomplete).toBe('current-password');

  field('Account name').value = ' ada ';
  field('Password').value = ' secret ';
  document.querySelector<HTMLButtonElement>('form button')?.click();
  await waitFor(() => expect(leaveTo).toHaveBeenCalledWith('/ada/engine'));
  // Blanks around a name are a slip. In a password they may belong to it.
  expect(sent).toHaveBeenCalledWith({
    name: 'ada',
    password: ' secret ',
    return_to: '/ada/engine',
  });
});

it('shows what is wrong at the field, reads it out, and moves there', async () => {
  serve({
    [`GET ${API}/sign-in`]: offers({ provider: null, password: true }),
    [`POST ${API}/session`]: () =>
      problem(401, 'The name or the password is wrong.', 'wrong-password'),
  });
  open('/user/login');
  await shows('Account name');
  const submit = () => document.querySelector<HTMLButtonElement>('form button')?.click();

  submit();
  await shows('Enter the name of your account.');
  expect(document.activeElement).toBe(field('Account name'));
  expect(field('Account name').getAttribute('aria-invalid')).toBe('true');

  field('Account name').value = 'ada';
  field('Password').value = 'guess';
  submit();
  await shows('The name or the password is wrong.');
  const password = field('Password');
  expect(document.activeElement).toBe(password);
  expect(note(password)).toBe('The name or the password is wrong.');
  expect(password.value).toBe('guess');
  expect(document.querySelector('#password-note')?.getAttribute('role')).toBe('alert');
  expect(document.querySelector('form button')?.getAttribute('aria-busy')).toBe('false');
  expect(leaveTo).not.toHaveBeenCalled();
});

it('shows an error that belongs to no field above the form', async () => {
  serve({
    [`GET ${API}/sign-in`]: offers({ provider: null, password: true }),
    [`POST ${API}/session`]: () =>
      problem(429, 'Too many failed attempts. Try again in 8 seconds.'),
  });
  open('/user/login');
  await shows('Account name');
  field('Account name').value = 'ada';
  field('Password').value = 'guess';
  document.querySelector<HTMLButtonElement>('form button')?.click();
  await shows('Try again in 8 seconds.');
  expect(document.querySelector('form [role=alert]')?.textContent).toContain('Too many');
});

it('lets people look at the password', async () => {
  serve({ [`GET ${API}/sign-in`]: offers({ provider: null, password: true }) });
  open('/user/login');
  await shows('Show password');
  expect(field('Password').type).toBe('password');
  field('Show password').click();
  await waitFor(() => expect(field('Password').type).toBe('text'));
});

it('offers the provider, and says why it did not work', async () => {
  serve({ [`GET ${API}/sign-in`]: offers({ provider, password: false }) });
  open('/user/login?error=needs-invitation&redirect_to=%2Fx%3Fa%3D1%26b');
  await shows('There is no account for you here yet.');
  expect(control('Pocket ID').getAttribute('href')).toBe(
    '/user/oauth2/oidc?redirect_to=%2Fx%3Fa%3D1%26b',
  );
  expect(document.querySelector('form')).toBeNull();
});

it('never shows words from the address', async () => {
  serve({ [`GET ${API}/sign-in`]: offers({ provider, password: false }) });
  open('/user/login?error=Call%20this%20number');
  await shows('The sign-in did not work.');
  expect(text()).not.toContain('number');
});

it('says what the administrator has to do when nothing is offered', async () => {
  serve({ [`GET ${API}/sign-in`]: offers({ provider: null, password: false }) });
  open('/user/login');
  await shows('Nobody can sign in to this server yet.');
  expect(text()).toContain('blood-source admin person create');
});

it('says so when somebody is signed in already, and signs out', async () => {
  const out = vi.fn(() => new Response(null, { status: 204 }));
  serve({
    [`GET ${API}/session`]: person,
    [`GET ${API}/sign-in`]: offers({ provider, password: true }),
    [`DELETE ${API}/session`]: out,
  });
  open('/user/login');
  await shows('You are signed in as ada.');
  document.querySelector<HTMLButtonElement>('main button')?.click();
  await waitFor(() => expect(leaveTo).toHaveBeenCalledWith('/user/login'));
  expect(out).toHaveBeenCalledTimes(1);
});

it('says so when signing out did not work', async () => {
  serve({
    [`GET ${API}/session`]: person,
    [`GET ${API}/sign-in`]: offers({ provider, password: true }),
    [`DELETE ${API}/session`]: () => problem(503, 'Busy'),
  });
  open('/user/login');
  await shows('You are signed in as ada.');
  document.querySelector<HTMLButtonElement>('main button')?.click();
  await shows('You are still signed in');
  expect(leaveTo).not.toHaveBeenCalled();
});

it('tries again when the server did not answer', async () => {
  let up = false;
  serve({
    [`GET ${API}/sign-in`]: () =>
      up ? Response.json({ provider, password: false }) : problem(503, 'Busy'),
  });
  open('/user/login');
  await shows('HTTP 503: Busy');
  up = true;
  control('Try again').click();
  await shows('Pocket ID');
});
