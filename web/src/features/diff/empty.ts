import * as t from '#texts/diff';
import type { Diff } from '../../api/shapes-history';

/** What a page says when a comparison has no file to show. `nothing` is for one that is really empty. */
export function whyEmpty(diff: Diff, nothing: string): string {
  if (diff.too_large) return t.tooMuch;
  return diff.left_out ? t.leftOut({ count: diff.left_out }) : nothing;
}
