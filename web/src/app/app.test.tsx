import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { open, problem, shows, shut, text } from './testing';

const ready = { version: '0.1.0', commit: '5d20b7e0c1a2b3', ready: true, schema: 1 };
const json =
  (body: unknown, status = 200) =>
  async () =>
    Response.json(body, { status });

/** Answers for the server's status. Who is signed in is another question, with answers of its own. */
const fetch = vi.fn<() => Promise<Response>>();
const session = vi.fn<() => Promise<Response>>();

const heading = () => document.querySelector('h1');
const link = (words: string) =>
  [...document.querySelectorAll('a')].find((a) => a.textContent?.trim() === words);

beforeEach(() => {
  fetch.mockReset();
  session.mockReset().mockImplementation(async () => problem(401, 'Sign in first.'));
  vi.stubGlobal('fetch', (path: string) => (path.endsWith('/session') ? session() : fetch()));
});
afterEach(shut);

it('shows that it is checking, then the version and state of the server', async () => {
  let respond: (response: Response) => void = () => {};
  fetch.mockReturnValue(new Promise((resolve) => (respond = resolve)));
  open('/');
  await shows('Checking');
  respond(Response.json(ready));
  await shows('Ready');
  expect(text()).toContain('0.1.0');
  expect(text()).toContain('5d20b7e0c1');
  expect(text()).not.toContain('Checking');
  expect(document.title).toBe('This server: Blood Source');
});

it('says when the build did not record its commit', async () => {
  fetch.mockImplementation(json({ ...ready, commit: '' }));
  open('/');
  await shows('Unknown');
});

it('says when the server is not ready', async () => {
  fetch.mockImplementation(json({ ...ready, ready: false }));
  open('/');
  await shows('The server is not ready.');
  expect(text()).toContain('0.1.0');
});

it('says so when the database does not answer at all', async () => {
  fetch.mockImplementation(json({ ...ready, ready: false, schema: null }));
  open('/');
  await shows('The server is not ready.');
  expect(text()).toContain('Unavailable');
});

it('says when the server does not answer, and checks again only on request', async () => {
  fetch.mockRejectedValueOnce(new TypeError('Failed to fetch'));
  open('/');
  await shows('The server is not responding.');
  expect(fetch).toHaveBeenCalledTimes(1);

  fetch.mockImplementation(json(ready));
  const button = document.querySelector<HTMLButtonElement>('main button');
  button?.focus();
  button?.click();
  await shows('Ready');
  expect(document.activeElement?.getAttribute('aria-label')).toBe('Status');
  expect(text()).not.toContain('not responding');
  expect(fetch).toHaveBeenCalledTimes(2);
});

it('leaves the focus where the person has moved it during a check', async () => {
  fetch.mockRejectedValueOnce(new TypeError('Failed to fetch'));
  open('/');
  await shows('The server is not responding.');

  let respond: (response: Response) => void = () => {};
  fetch.mockReturnValue(new Promise((resolve) => (respond = resolve)));
  const button = document.querySelector<HTMLButtonElement>('main button');
  button?.focus();
  button?.click();
  await shows('Checking');
  const elsewhere = document.querySelector('a');
  elsewhere?.focus();
  expect(document.activeElement).toBe(elsewhere);
  respond(Response.json(ready));
  await shows('Ready');
  // The focus would move only after the answer shows.
  await new Promise((resolve) => setTimeout(resolve));
  expect(document.activeElement).toBe(elsewhere);
});

it('moves the focus to the status when nothing has it', async () => {
  fetch.mockRejectedValueOnce(new TypeError('Failed to fetch'));
  open('/');
  await shows('The server is not responding.');
  fetch.mockImplementation(json(ready));
  // Some browsers don't focus a button that is clicked.
  document.querySelector<HTMLButtonElement>('main button')?.click();
  await shows('Ready');
  await vi.waitFor(() => expect(document.activeElement?.getAttribute('aria-label')).toBe('Status'));
});

it('shows the error of the server', async () => {
  fetch.mockImplementation(json({ message: 'Too busy' }, 503));
  open('/');
  await shows('HTTP 503: Too busy');
});

it('shows only the status when the error has no message', async () => {
  fetch.mockImplementation(json({}, 503));
  open('/');
  await shows('HTTP 503');
  expect(text()).not.toContain('503:');
});

it('answers any other address with a page of its own', async () => {
  open('/user/nowhere/at/all');
  await shows('Nothing here');
  expect(text()).toContain('/user/nowhere/at/all');
});

it('moves focus and title along with the page, but not on the first one', async () => {
  fetch.mockImplementation(json(ready));
  open('/user/nowhere/at/all');
  await shows('Nothing here');
  expect(document.activeElement).toBe(document.body);

  link('Blood Source')?.click();
  await shows('Ready');
  expect(window.location.pathname).toBe('/');
  expect(document.title).toBe('This server: Blood Source');
  expect(document.activeElement).toBe(heading());
  expect(heading()?.textContent).toBe('This server');
});

it('says who is signed in, on the page and in the bar', async () => {
  fetch.mockImplementation(json(ready));
  session.mockImplementation(json({ name: 'ada', full_name: 'Ada', is_admin: false }));
  open('/');
  await shows('Signed in as ada.');
  const menu = document.querySelector('header .account-button');
  expect(menu?.getAttribute('aria-label')).toBe('Account: ada');
  expect(link('Sign in')).toBeUndefined();
});

it('leads a stranger to the sign-in page and back', async () => {
  fetch.mockImplementation(async () => problem(404, 'There is nothing at this address.'));
  open('/ada/engine?tab=1');
  await shows('Nothing here');
  await vi.waitFor(() =>
    expect(link('Sign in')?.getAttribute('href')).toBe(
      '/user/login?redirect_to=%2Fada%2Fengine%3Ftab%3D1',
    ),
  );
});

it('says nothing about signing in when the server did not', async () => {
  fetch.mockImplementation(json(ready));
  session.mockRejectedValue(new TypeError('Failed to fetch'));
  open('/');
  await shows('Ready');
  expect(text()).not.toContain('igned in');
  expect(link('Sign in')).toBeUndefined();
});
