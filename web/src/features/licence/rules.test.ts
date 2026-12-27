import { expect, it } from 'vitest';
import about from '../../../../server/src/licences/about.blood?raw';
import licences from '../../../../server/src/licences/licences.blood?raw';
import { RULES, VERSIONS } from './rules';

/** The codes that `pub fn {type}.code` of the server can answer. */
function codesOf(source: string, type: string): string[] {
  const [, rest = ''] = source.split(`pub fn ${type}.code(`);
  const [body = ''] = rest.split('\n}');
  return [...body.matchAll(/=> "([^"]+)"/g)].map(([, code]) => code ?? '').sort();
}

it('has words for every rule that the server knows, and for no other', () => {
  expect(codesOf(about, 'Permission')).toEqual(Object.keys(RULES.may).sort());
  expect(codesOf(about, 'Condition')).toEqual(Object.keys(RULES.must).sort());
  expect(codesOf(about, 'Limit')).toEqual(Object.keys(RULES.not).sort());
  expect(codesOf(licences, 'Said')).toEqual(Object.keys(VERSIONS).sort());
  expect(Object.keys(RULES.must).length).toBeGreaterThan(10);
});
