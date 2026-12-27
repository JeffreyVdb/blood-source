import { expect, it, vi } from 'vitest';
import type { TemplateField } from '../../api/shapes-issues';
import { mistakeIn, valuesOf } from './answers';

const field = (id: string, kind: TemplateField['kind'], more: Partial<TemplateField> = {}) =>
  ({ id, kind, label: id, options: [], required: false, regex: null, ...more }) as TemplateField;
const option = (label: string, required = false) => ({ label, html: label, required });
const form = (...entries: [string, string][]) => {
  const data = new FormData();
  for (const [id, value] of entries) data.append(`field-${id}`, value);
  return data;
};

it('gives the server every answer by its id', () => {
  const fields = [
    field('about', 'markdown'),
    field('name', 'input'),
    field('kind', 'dropdown'),
    field('rules', 'checkboxes'),
  ];
  const data = form(['name', ''], ['kind', ''], ['rules', 'one'], ['rules', 'two']);
  expect(valuesOf(fields, data)).toEqual([
    { id: 'name', values: [''] },
    { id: 'kind', values: [] },
    { id: 'rules', values: ['one', 'two'] },
  ]);
});

it('finds the first answer that is missing', async () => {
  const fields = [
    field('name', 'input'),
    field('text', 'textarea', { required: true }),
    field('kind', 'dropdown', { required: true }),
    field('rules', 'checkboxes', { options: [option('one'), option('two', true)] }),
  ];
  const at = async (...entries: [string, string][]) =>
    (await mistakeIn(fields, form(...entries)))?.at;
  expect(await at(['name', ''], ['text', ' '])).toBe('field-text');
  expect(await at(['text', 'x'], ['kind', ''])).toBe('field-kind');
  expect(await at(['text', 'x'], ['kind', 'a'], ['rules', 'one'])).toBe('field-rules');
  expect(await at(['text', 'x'], ['kind', 'a'], ['rules', 'two'])).toBeUndefined();
});

it('looks at numbers only when there is an answer', async () => {
  const number = [field('n', 'input', { number: true })];
  expect(await mistakeIn(number, form(['n', '-1.5e3']))).toBeUndefined();
  expect((await mistakeIn(number, form(['n', 'many'])))?.at).toBe('field-n');
  expect(await mistakeIn(number, form(['n', '']))).toBeUndefined();
});

it('asks about the patterns before the first other mistake', async () => {
  const fields = [
    field('v', 'input', { regex: '^v\\d+$' }),
    field('w', 'input', { regex: 'w' }),
    field('n', 'input', { number: true }),
    field('z', 'input', { regex: 'z' }),
  ];
  const data = form(['v', 'v12'], ['w', ''], ['n', 'many'], ['z', 'x']);
  const asked = vi.fn(() => Promise.resolve(-1));
  expect((await mistakeIn(fields, data, asked))?.at).toBe('field-n');
  expect(asked.mock.calls[0]).toMatchObject([[{ regex: '^v\\d+$', answer: 'v12' }]]);
  const wrong = await mistakeIn(fields, data, () => Promise.resolve(0));
  expect(wrong?.at).toBe('field-v');
  expect(wrong?.text).toContain('^v\\d+$');
});
