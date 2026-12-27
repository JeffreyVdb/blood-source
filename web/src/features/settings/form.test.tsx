import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { forgetAllAtOnce } from '../../api/page';
import { control, field, open, problem, serve, shows, shut } from '../../app/testing';
import { hasUnsaved } from './form';

const HERE = '/user/settings';
const PAGE = 'GET /api/blood-source/v1/page';
let profile = { full_name: 'Ada', description: '', website: '', location: '' };
let answer: (response: Response) => void = () => {};
const underway = () => new Promise<Response>((resolve) => (answer = resolve));
const done = () => new Response(null, { status: 204 });

// jsdom has no windows above the page.
HTMLDialogElement.prototype.showModal ??= () => {};
HTMLDialogElement.prototype.close ??= () => {};

beforeEach(() => {
  forgetAllAtOnce();
  profile = { full_name: 'Ada', description: '', website: '', location: '' };
  serve({
    [`${PAGE}${HERE}`]: () =>
      Response.json({ page: 'account-settings', section: 'profile', name: 'ada', ...profile }),
    [`${PAGE}${HERE}/emails`]: () =>
      Response.json({
        page: 'account-settings',
        section: 'emails',
        name: 'ada',
        emails: [],
        most: 10,
        admin: false,
        provider: null,
      }),
    'POST /api/blood-source/v1/accounts/ada/rename': underway,
    'PATCH /api/v1/user/settings': underway,
    'POST /api/v1/user/emails': underway,
  });
});
afterEach(shut);

function type(label: string, words: string) {
  const input = field(label);
  input.focus();
  input.value = words;
  input.dispatchEvent(new Event('input', { bubbles: true }));
}
const send = (label: string) => field(label).form?.requestSubmit();
const says = (words: string) =>
  vi.waitFor(() => expect(document.body.textContent).toContain(words));

it('keeps what was typed while it saved, and still has it to save', async () => {
  open(HERE);
  await shows('Full name');
  type('Full name', 'Ada L.');
  send('Full name');
  type('Full name', 'Ada Lovelace');
  profile.full_name = 'Ada L.';
  answer(done());
  await says('Your profile is saved.');
  expect(field('Full name').value).toBe('Ada Lovelace');
  expect(hasUnsaved()).toBe(true);
  type('Full name', 'Ada L.');
  expect(hasUnsaved()).toBe(false);
});

it('empties a form for one more only if nobody typed on', async () => {
  open(`${HERE}/emails`);
  await shows('Email address');
  type('Email address', 'a@example.org');
  send('Email address');
  type('Email address', 'b@example.org');
  answer(done());
  await says('The address is added.');
  expect(field('Email address').value).toBe('b@example.org');
  expect(hasUnsaved()).toBe(true);

  send('Email address');
  answer(done());
  await vi.waitFor(() => expect(field('Email address').value).toBe(''));
  expect(hasUnsaved()).toBe(false);
});

it('asks before somebody leaves while it saves, and keeps the text when that fails', async () => {
  open(HERE);
  await shows('Full name');
  type('Full name', 'Ada L.');
  send('Full name');
  expect(hasUnsaved()).toBe(true);
  control('SSH keys').click();
  await says('Leave without saving?');
  answer(problem(503, 'Too busy'));
  await shows('Too busy');
  expect(window.location.pathname).toBe(HERE);
  expect(field('Full name').value).toBe('Ada L.');
});

it('lets nobody type on in a form whose page is left when it worked', async () => {
  open(HERE);
  await shows('Account name');
  type('Account name', 'ada-l');
  send('Account name');
  expect(field('Account name').form?.hasAttribute('inert')).toBe(true);
  answer(problem(503, 'Too busy'));
  await shows('Too busy');
  expect(field('Account name').form?.hasAttribute('inert')).toBe(false);
  expect(document.activeElement).toBe(field('Account name'));
  expect(hasUnsaved()).toBe(true);
});
