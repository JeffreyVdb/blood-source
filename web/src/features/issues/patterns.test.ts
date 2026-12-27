import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { firstMisfit } from './patterns';

const asked = [{ regex: 'a', answer: 'a' }];
const worker = (postMessage: (this: Worker) => void) => {
  const made = { postMessage, terminate: vi.fn() } as unknown as Worker;
  return Object.assign(made, { postMessage: postMessage.bind(made) });
};

beforeEach(() => void vi.useFakeTimers());
afterEach(() => void vi.useRealTimers());

it('takes the answer of the worker and ends it', async () => {
  const made = worker(function () {
    this.onmessage!({ data: 0 } as MessageEvent);
  });
  expect(await firstMisfit(asked, () => made)).toBe(0);
  expect(made.terminate).toHaveBeenCalledOnce();
});

it('ends a pattern that takes for ever, and lets the answer pass', async () => {
  const made = worker(() => {});
  const found = firstMisfit(asked, () => made);
  await vi.advanceTimersByTimeAsync(5000);
  expect(await found).toBe(-1);
  expect(made.terminate).toHaveBeenCalledOnce();
});

it('starts nothing without a pattern, and stops nobody without workers', async () => {
  const start = vi.fn(() => {
    throw new Error('none');
  });
  expect(await firstMisfit([], start)).toBe(-1);
  expect(start).not.toHaveBeenCalled();
  expect(await firstMisfit(asked, start)).toBe(-1);
});
