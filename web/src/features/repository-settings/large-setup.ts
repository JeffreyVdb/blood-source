import * as t from '#texts/large-files';
import { change } from '../../api/page';
import type { Repo } from '../../api/shapes';
import type { FileKind } from '../../api/shapes-settings';
import { repoAddress } from '../../app/addresses';
import { ours } from '../discussion/api';

/** The kinds of files that the server knows, in its order. */
export const KINDS: { name: FileKind; words: string }[] = [
  { name: 'images', words: t.images },
  { name: 'design', words: t.design },
  { name: 'video', words: t.video },
  { name: 'audio', words: t.audio },
  { name: 'documents', words: t.documents },
  { name: 'archives', words: t.archives },
];

export interface SetUp {
  commit: string;
  branch: string;
  merge_request: number | null;
  /** What clones go on leaving out, although everything was asked for. */
  kept: string | null;
}

type Named = Pick<Repo, 'owner' | 'name'>;

export const largeApi = (repo: Named) => `${ours(repo)}/large-files`;

/** Makes the commit that puts these files into Git LFS. Everything of the repository can change. */
export const setUpLargeFiles = (
  repo: Named,
  wish: { kinds: string[]; patterns: string[]; leave_out: boolean; propose: boolean },
) =>
  change('POST', `${largeApi(repo)}/setup`, wish, {
    forget: [repoAddress(repo)],
    read: (json) => json as SetUp,
  });
