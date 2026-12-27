import { afterEach, expect, it, vi } from 'vitest';
import { dropDraft, readDraft, writeDraft } from './drafts';

afterEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
});
const draft = (text: string, at = Date.now()) => ({ fields: { body: [text] }, at });

it('keeps a text for one account and one place', () => {
  writeDraft('ada', '7/issues/1', draft('Hello'));
  expect(readDraft('ada', '7/issues/1')?.fields).toEqual({ body: ['Hello'] });
  expect(readDraft('bo', '7/issues/1')).toBeUndefined();
  expect(readDraft('ada', '7/issues/2')).toBeUndefined();
  dropDraft('ada', '7/issues/1');
  expect(readDraft('ada', '7/issues/1')).toBeUndefined();
});

it('does not stumble over what is not a draft', () => {
  for (const text of ['{', 'null', '{"at":1,"fields":{"body":"x"}}', '[]']) {
    localStorage.setItem('blood-source.draft:ada:x', text);
    expect(readDraft('ada', 'x')).toBeUndefined();
  }
});

it('forgets the oldest ones, and nothing else', () => {
  localStorage.setItem('something-else', '1');
  for (let n = 0; n < 70; n += 1) writeDraft('ada', `p${n}`, draft('x', Date.now() - 1000 + n));
  expect(readDraft('ada', 'p0')).toBeUndefined();
  expect(readDraft('ada', 'p69')).toBeDefined();
  expect(localStorage.length).toBe(61);
});

it('makes room for the newest when the browser has none left', () => {
  for (let n = 0; n < 8; n += 1) writeDraft('ada', `p${n}`, draft('x', Date.now() - 1000 + n));
  const set = Storage.prototype.setItem;
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(function (this: Storage, key, value) {
    if (this.length >= 5) throw new DOMException('full', 'QuotaExceededError');
    set.call(this, key, value);
  });
  writeDraft('ada', 'new', draft('the one that counts'));
  expect(readDraft('ada', 'new')?.fields.body).toEqual(['the one that counts']);
  expect(readDraft('ada', 'p7')).toBeDefined();
});
