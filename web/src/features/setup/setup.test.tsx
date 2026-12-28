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

const SETUP = '/api/blood-source/v1/setup';
const CODE = '7KQ2-M9XA-0000-1111-2222-3333';
const PASSWORD = 'correct horse battery';

/** A server without accounts, and what it answers to whoever sends the form. */
function server(answer: () => Response = () => problem(500, 'Not in this test.')) {
  const sent = vi.fn();
  const fetch = serve({
    [`GET ${SETUP}`]: () => Response.json({ open: true }),
    [`POST ${SETUP}`]: (body) => {
      sent(body);
      return answer();
    },
  });
  return { sent, fetch };
}
const create = (name: string, password: string) => {
  field('Account name').value = name;
  field('Password').value = password;
  control('Create administrator').click();
};
const help = () => document.querySelector('details') as HTMLDetailsElement;

beforeEach(() => vi.mocked(leaveTo).mockReset());
afterEach(shut);

it('creates the administrator with the code of the link', async () => {
  const { sent, fetch } = server(() =>
    Response.json({ name: 'ada', return_to: '/' }, { status: 201 }),
  );
  open(`/setup#${CODE}`);
  await shows('Create administrator');
  expect(field('Setup code').value).toBe(CODE);
  expect(help().open).toBe(false);
  expect(field('Password').autocomplete).toBe('new-password');
  create('ada', PASSWORD);
  await waitFor(() => expect(leaveTo).toHaveBeenCalledWith('/'));
  expect(sent).toHaveBeenCalledWith({ code: CODE, name: 'ada', password: PASSWORD });
  // The code is a secret, and addresses end up in logs.
  for (const [path] of fetch.mock.calls) expect(path).not.toContain(CODE);
});

it('says where the code is, and takes a whole link for it', async () => {
  const { sent } = server();
  open('/setup');
  await shows('journalctl -u blood-source');
  expect(help().open).toBe(true);
  create('ada', PASSWORD);
  await shows('Enter the code from the server log.');
  expect(document.activeElement).toBe(field('Setup code'));
  field('Setup code').value = ` http://127.0.0.1:3000/setup#${CODE} `;
  create('ada', PASSWORD);
  await waitFor(() => expect(sent).toHaveBeenCalled());
  expect(sent.mock.calls[0]?.[0]).toMatchObject({ code: CODE });
});

it.each([
  ['Setup code', 403, 'bad-setup-code'],
  ['Setup code', 429, 'too-many-attempts'],
  ['Account name', 422, 'name-reserved'],
])('puts an error at the field %s: %i', async (label, status, code) => {
  server(() => problem(status, 'It is wrong.', code));
  open(`/setup#${CODE}`);
  await shows('Create administrator');
  create('ada', PASSWORD);
  await waitFor(() => expect(field(label).getAttribute('aria-invalid')).toBe('true'));
  expect(document.activeElement).toBe(field(label));
});

it('finds a short password before it is sent', async () => {
  const { sent } = server();
  open(`/setup#${CODE}`);
  await shows('Create administrator');
  create('ada', 'too short');
  await shows('Use at least 12 characters.');
  expect(document.activeElement).toBe(field('Password'));
  expect(sent).not.toHaveBeenCalled();
});

it('leads to signing in when there is an account', async () => {
  serve({ [`GET ${SETUP}`]: () => Response.json({ open: false }) });
  open('/setup');
  await shows('This server is already set up.');
  expect(control('Sign in').getAttribute('href')).toBe('/user/login');
  expect(document.querySelector('form')).toBeNull();
});

it('also when somebody else was faster', async () => {
  server(() => problem(403, 'This server is already set up.', 'setup-closed'));
  open(`/setup#${CODE}`);
  await shows('Create administrator');
  create('ada', PASSWORD);
  await waitFor(() => expect(document.querySelector('form')).toBeNull());
  expect(text()).toContain('This server is already set up.');
});
