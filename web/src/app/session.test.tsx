import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { forgetAccount } from '../api/client';
import { change, forgetAllAtOnce } from '../api/page';
import { loadAnew } from './leave';
import { field, open, problem, serve, shows, shut, text } from './testing';

vi.mock('./leave', () => ({ leaveTo: vi.fn(), loadAnew: vi.fn() }));

const FOR_WHOM = 'Blood-Source-Account';
const PAGE = 'GET /api/blood-source/v1/page/repo/create';
const page = {
  page: 'new-repository',
  owner: 'ada',
  owners: [{ name: 'ada', agent: false, organisation: false }],
};
/** Who the browser is signed in as, for each answer. */
let who = { id: '1', name: 'ada' };
const asWhom = (body: object) => Response.json(body, { headers: { [FOR_WHOM]: who.id } });
let sent: Headers[] = [];

beforeEach(() => {
  forgetAccount();
  forgetAllAtOnce();
  vi.mocked(loadAnew).mockReset();
  who = { id: '1', name: 'ada' };
  sent = [];
  const fetch = serve({
    'GET /api/blood-source/v1/session': () =>
      who.name
        ? asWhom({ name: who.name, full_name: '', is_admin: false })
        : Response.json({ message: '' }, { status: 401, headers: { [FOR_WHOM]: who.id } }),
    'GET /api/blood-source/v1/sign-in': () =>
      Response.json({ password: true, providers: [], provider: null }),
    [PAGE]: () => asWhom(page),
    'POST /api/v1/user/repos': () => problem(412, 'Somebody else', 'other-account'),
  });
  vi.stubGlobal('fetch', (path: string, init: RequestInit = {}) => {
    if (init.method) sent.push(new Headers(init.headers));
    return fetch(path, init);
  });
});
afterEach(shut);

const comeBack = () => window.dispatchEvent(new Event('focus'));
const account = () => document.querySelector('.account-button')?.getAttribute('aria-label');

it('loads anew when another tab signed in as somebody else', async () => {
  open('/repo/create');
  await vi.waitFor(() => expect(account()).toBe('Account: ada'));
  await shows('Create repository');
  comeBack();
  await new Promise((done) => setTimeout(done, 20));
  expect(loadAnew).not.toHaveBeenCalled();

  who = { id: '2', name: 'bo' };
  comeBack();
  await vi.waitFor(() => expect(loadAnew).toHaveBeenCalled());
  // Until then nothing of the other one gets into the page.
  expect(account()).toBe('Account: ada');
});

it('hears of it with the answer to a page too', async () => {
  open('/repo/create');
  await shows('Create repository');
  who = { id: '0', name: '' };
  await change('POST', '/x', {}, { forget: [''] }).catch(() => undefined);
  const { forget } = await import('../api/page');
  await forget();
  expect(loadAnew).toHaveBeenCalled();
});

it('keeps what was typed, says why, and sends it only for whom it was meant', async () => {
  open('/repo/create');
  await vi.waitFor(() => expect(account()).toBe('Account: ada'));
  await shows('Create repository');
  field('Name').value = 'pump';
  who = { id: '2', name: 'bo' };
  comeBack();
  await shows('This browser is now signed in as another account.');
  expect(loadAnew).not.toHaveBeenCalled();
  expect(field('Name').value).toBe('pump');

  document.querySelector('form')?.requestSubmit();
  await vi.waitFor(() => expect(text().match(/signed in as another account/g)).toHaveLength(2));
  expect(sent.map((headers) => headers.get(FOR_WHOM))).toEqual(['1']);
  expect(field('Name').value).toBe('pump');
});

it('keeps what was only chosen too', async () => {
  open('/repo/create');
  await vi.waitFor(() => expect(account()).toBe('Account: ada'));
  await shows('Create repository');
  const other = document.querySelector<HTMLInputElement>('form [type=radio]:not(:checked)');
  other?.click();
  who = { id: '2', name: 'bo' };
  comeBack();
  await shows('This browser is now signed in as another account.');
  expect(loadAnew).not.toHaveBeenCalled();
});

it('loads a page anew that nobody could say it on', async () => {
  who = { id: '0', name: '' };
  open('/user/login');
  await vi.waitFor(() => expect(document.querySelector('form')).toBeTruthy());
  document.querySelector<HTMLInputElement>('form input')!.value = 'ada';
  who = { id: '2', name: 'bo' };
  comeBack();
  await vi.waitFor(() => expect(loadAnew).toHaveBeenCalled());
});
