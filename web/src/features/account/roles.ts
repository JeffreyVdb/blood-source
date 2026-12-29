import * as list from '#texts/list';
import * as t from '#texts/members';
import type { Role } from '../../api/shapes-people';

/** What each role in an organisation may do, for where one chooses. */
export const ROLES: { value: Role; words: string; hint: string }[] = [
  { value: 'member', words: list.member, hint: t.memberHint },
  { value: 'reader', words: list.reader, hint: t.readerHint },
  { value: 'writer', words: list.writer, hint: t.writerHint },
  { value: 'owner', words: list.owner, hint: t.ownerHint },
];
