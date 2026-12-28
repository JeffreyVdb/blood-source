import { expect, it } from 'vitest';
import { webAddress } from './Checks';

it('a check leads to an address of the web, or nowhere', () => {
  const here = window.location.origin;
  expect(webAddress(`${here}/ada/engine/actions/runs/1/jobs/0?a=b#L3`)).toBe(
    '/ada/engine/actions/runs/1/jobs/0?a=b#L3',
  );
  expect(webAddress('https://ci.example/1')).toBe('https://ci.example/1');
  expect(webAddress(`${here}//elsewhere.example/x`)).toBe(`${here}//elsewhere.example/x`);
  expect(webAddress('javascript:alert(1)')).toBeUndefined();
  expect(webAddress('data:text/html,x')).toBeUndefined();
  expect(webAddress('https://')).toBeUndefined();
});
