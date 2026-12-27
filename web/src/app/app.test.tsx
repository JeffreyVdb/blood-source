import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { forgetAllAtOnce } from '../api/page';
import { open, problem, shows, shut, text } from './testing';

const json =
  (body: unknown, status = 200) =>
  async () =>
    Response.json(body, { status });

/** Answers for the start page. Who is signed in is another question, with answers of its own. */
const fetch = vi.fn<() => Promise<Response>>();
const session = vi.fn<() => Promise<Response>>();

const heading = () => document.querySelector('h1');
const link = (words: string) =>
  [...document.querySelectorAll('a')].find((a) => a.textContent?.trim() === words);

beforeEach(() => {
  forgetAllAtOnce();
  fetch.mockReset();
  session.mockReset().mockImplementation(async () => problem(401, 'Sign in first.'));
  vi.stubGlobal('fetch', (path: string) => (path.endsWith('/session') ? session() : fetch()));
});
afterEach(shut);

const list = { items: [], total: 0, page: 1, more: false };
const front = { page: 'front', host: 'git.example.org', repositories: [], total: 0 };
const start = {
  page: 'start',
  q: '',
  repositories: list,
  organisations: [],
  more_organisations: false,
  pushes: [],
  server: null,
};

it('tells a stranger whose server this is', async () => {
  fetch.mockImplementation(json(front));
  open('/');
  await shows('Public repositories');
  expect(heading()?.textContent).toBe('git.example.org');
  expect(document.title).toBe('git.example.org: Blood Source');
  expect(text()).toContain('There are none.');
});

it('shows an administrator which version runs, and that it is not ready', async () => {
  const server = { version: '0.1.0', commit: '5d20b7e0c1a2b3', ready: false, schema: null };
  fetch.mockImplementation(json({ ...start, server }));
  open('/');
  await shows('The server is not ready.');
  expect(text()).toContain('0.1.0');
  expect(text()).toContain('5d20b7e0c1');
  expect(text()).toContain('database version unknown');
});

it('says when the server does not answer', async () => {
  fetch.mockRejectedValue(new TypeError('Failed to fetch'));
  open('/');
  await shows('The server is not responding.');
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
  fetch.mockImplementation(json(start));
  open('/user/nowhere/at/all');
  await shows('Nothing here');
  expect(document.activeElement).toBe(document.body);

  link('Blood Source')?.click();
  await shows('No repositories yet');
  expect(window.location.pathname).toBe('/');
  expect(document.title).toBe('Your repositories: Blood Source');
  expect(document.activeElement).toBe(heading());
  expect(heading()?.textContent).toBe('Your repositories');
});

it('says who is signed in, on the page and in the bar', async () => {
  fetch.mockImplementation(json(start));
  session.mockImplementation(json({ name: 'ada', full_name: 'Ada', is_admin: false }));
  open('/');
  await shows('No repositories yet');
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
  fetch.mockImplementation(json(start));
  session.mockRejectedValue(new TypeError('Failed to fetch'));
  open('/');
  await shows('No repositories yet');
  expect(text()).not.toContain('igned in');
  expect(link('Sign in')).toBeUndefined();
});
