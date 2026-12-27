import { expect, test } from 'vitest';
import { elsewhere } from './elsewhere';

test('addresses of Forgejo lead to the page that has the same', () => {
  expect(elsewhere('/ada/engine/milestone/3')).toBe('/ada/engine/issues?milestone=3');
  expect(elsewhere('/ada/engine/issues/new/choose', '?title=x')).toBe(
    '/ada/engine/issues/new?title=x',
  );
  expect(elsewhere('/ada/engine/milestone/x')).toBeUndefined();
  expect(elsewhere('/ada/engine/nothing')).toBeUndefined();
});
