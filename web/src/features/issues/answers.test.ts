import { expect, it } from 'vitest';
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

it('finds the first answer that is missing', () => {
  const fields = [
    field('name', 'input'),
    field('text', 'textarea', { required: true }),
    field('kind', 'dropdown', { required: true }),
    field('rules', 'checkboxes', { options: [option('one'), option('two', true)] }),
  ];
  const at = (...entries: [string, string][]) => mistakeIn(fields, form(...entries))?.at;
  expect(at(['name', ''], ['text', ' '])).toBe('field-text');
  expect(at(['text', 'x'], ['kind', ''])).toBe('field-kind');
  expect(at(['text', 'x'], ['kind', 'a'], ['rules', 'one'])).toBe('field-rules');
  expect(at(['text', 'x'], ['kind', 'a'], ['rules', 'two'])).toBeUndefined();
});

it('looks at numbers and patterns only when there is an answer', () => {
  const number = [field('n', 'input', { number: true })];
  expect(mistakeIn(number, form(['n', '-1.5e3']))).toBeUndefined();
  expect(mistakeIn(number, form(['n', 'many']))?.at).toBe('field-n');
  expect(mistakeIn(number, form(['n', '']))).toBeUndefined();
  const pattern = [field('v', 'input', { regex: '^v\\d+$' })];
  expect(mistakeIn(pattern, form(['v', 'v12']))).toBeUndefined();
  expect(mistakeIn(pattern, form(['v', '12']))?.text).toContain('^v\\d+$');
  expect(mistakeIn([field('v', 'input', { regex: '(?<' })], form(['v', 'x']))).toBeUndefined();
});
