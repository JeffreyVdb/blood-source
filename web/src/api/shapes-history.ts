import type { Check, CheckState } from './shapes-merges';
import type { Code, CommitLine, OfRepo, Point, PointKind, Someone } from './shapes';

/** The answers about commits, comparisons, branches and tags. docs/WEB.md has the promise. */

export interface RefName {
  kind: 'branch' | 'tag';
  name: string;
}

/** A commit in a list. */
export interface CommitRow extends CommitLine {
  /** Only where there is a graph. */
  parents?: string[];
  /** The branches and tags that point to it. */
  refs?: RefName[];
  /** In the history of a file: what it was called then. */
  path?: string;
  link?: string;
  /** Only if it is certain who signed it. */
  signed?: Signed;
}

/** Whose signature is on a commit, or why nobody can say. */
export interface Signed {
  state: 'account' | 'server' | 'wrong' | 'unknown-key' | 'other-address' | 'unchecked';
  /** For `account`. */
  account?: string;
}

/** Where the default branch is in a list of commits: its first commit there. */
export interface Trunk {
  name: string;
  entry: string;
  /** False if the branch has gone on, and those commits are not in the list. */
  is_tip: boolean;
}

export interface CommitsData extends OfRepo {
  page: 'commits';
  /** Null for all branches. */
  point: Point | null;
  path: string;
  /** Only for a path that is not UTF-8: how its address is written. */
  link?: string;
  /** What the path is, or empty if it is gone at the end of the history. */
  kind: 'file' | 'dir' | '';
  commits: CommitRow[];
  /** The next page has `?at=&skip=&order=` with these. Another order would leave commits out. */
  next: { at: string; skip: number; order: 'graph' | 'date' } | null;
  /** The order is good for a graph: no parent comes before its child. */
  graph: boolean;
  trunk: Trunk | null;
  /** False if there was no time for all of it. With `?patient=1` there is. */
  complete: boolean;
  /** The list that `at` stands for is gone. Begin again. */
  changed: boolean;
  branches: number;
}

export interface Signer extends Someone {
  email: string;
}

export interface Trailer {
  key: string;
  value: string;
  person?: Signer;
}

/** A stretch of a text, and where it leads if it is an issue in another tracker. */
export interface Piece {
  text: string;
  href?: string;
}

export interface CommitText {
  id: string;
  subject: string;
  body: string;
  /** Both in pieces, if some of them lead to another tracker. */
  subject_parts?: Piece[];
  body_parts?: Piece[];
  /** The message is longer than what is shown. */
  cut: boolean;
  trailers: Trailer[];
  author: Signer;
  authored_at: string;
  committer: Signer;
  committed_at: string;
  parents: { id: string; subject: string }[];
  /** The kind of signature. */
  signature: '' | 'OpenPGP' | 'SSH' | 'X.509' | 'unknown';
  /** What it is worth. Not there without a signature. */
  signed?: Signed;
}

export interface Names {
  names: string[];
  more: boolean;
}

export interface CommitData extends OfRepo {
  page: 'commit';
  point: Point;
  commit: CommitText;
  /** Null when finding them took too long for the page. */
  branches: Names | null;
  tags: Names | null;
  ignores_space: boolean;
  /** Null when finding it took too long for the page. */
  diff: Diff | null;
  /** What machines said about it. `state` is empty without any. */
  checks: { state: CheckState | ''; items: Check[] };
}

export interface Diff {
  base: string | null;
  head: string;
  /** Of all files, not only of those in `files`. */
  total: number;
  additions: number;
  deletions: number;
  files: FileChange[];
  /** How many files are missing because their paths are too long. They are not in `total`. */
  left_out?: number;
  /** It changes too much to be compared, so the rest is empty. */
  too_large?: boolean;
}

export type FileKind = 'dir' | 'file' | 'program' | 'link' | 'submodule';

export interface Side {
  path: string;
  link?: string;
  kind: FileKind;
  id: string;
  /** In bytes, for a binary file and for one in Git LFS: there it is that of the real file. */
  size?: number;
  /** Git has only a pointer of Git LFS here. */
  lfs?: boolean;
}

export interface FileChange {
  kind: 'added' | 'deleted' | 'modified' | 'renamed' | 'retyped';
  old?: Side;
  new?: Side;
  /** In percent, for a renamed file. */
  similarity?: number;
  binary: boolean;
  additions: number;
  deletions: number;
  /** `here`: `hunks` is all. `large` and `later` have to be asked for. `cut` is never shown whole. */
  state: 'here' | 'large' | 'later' | 'cut';
  hunks: Hunk[];
  /** How many lines the new file has, or the old one if it was deleted. */
  lines?: number;
}

export interface Hunk {
  /** The numbers of its first line in the old and new file. */
  old: number;
  new: number;
  section: string;
  /** ` `, `+` or `-` for each line. */
  signs: string;
  lines: string[];
  /** As in `Code`. Empty if no line has any. */
  marks: number[][];
  /** Start and length of the changed words in each line. Empty if no line has any. */
  words: number[][];
  /** Which lines end their file without a line feed, counted from 0. */
  unended?: number[];
  /** Which lines are longer than what is shown. */
  cut?: number[];
}

/** Unchanged lines from between the hunks. */
export interface FileLines {
  from: number;
  total: number;
  code: Code;
}

export interface CompareSide {
  /** As it is in the address. */
  text: string;
  /** Null if the repository has nothing by this name. */
  point: Point | null;
}

export interface CompareData extends OfRepo {
  page: 'compare';
  base: CompareSide;
  head: CompareSide;
  /** With two dots: the ends themselves, not since where they parted. */
  direct: boolean;
  merge_base: string | null;
  ahead: number;
  behind: number;
  commits: CommitRow[];
  more: boolean;
  /** False if there was no time to find `commits`. */
  complete: boolean;
  ignores_space: boolean;
  /** Null when finding it took too long, and when there is nothing to compare. */
  diff: Diff | null;
}

export interface Apart {
  ahead: number;
  behind: number;
}

export interface BranchLine {
  name: string;
  commit: CommitLine;
  /** From the default branch. Null for that itself, and when there was no time to count. */
  apart: Apart | null;
}

export interface DeletedBranch {
  name: string;
  commit: CommitLine;
  deleted_at: string;
}

export interface BranchesData extends OfRepo {
  page: 'branches';
  q: string;
  number: number;
  size: number;
  total: number;
  items: BranchLine[];
  /** Those of the last 30 days that fit `q`, for whoever may bring them back. `?deleted=` is their page. */
  deleted: DeletedBranch[];
  deleted_number: number;
  deleted_more: boolean;
}

export interface TagLine {
  name: string;
  /** Null if the tag is not of a commit. */
  commit: CommitLine | null;
  /** What an annotated tag says. */
  note: {
    message: string;
    cut: boolean;
    signature: string;
    tagger: Someone | null;
    tagged_at: string | null;
  } | null;
  /** The release on it, if there is one that whoever asks may see. */
  release: { name: string; draft: boolean; prerelease: boolean } | null;
}

export interface TagsData extends OfRepo {
  page: 'tags';
  q: string;
  number: number;
  size: number;
  total: number;
  items: TagLine[];
}

export type Place = { kind: PointKind; name: string };
