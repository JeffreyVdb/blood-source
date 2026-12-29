import type { Code, CommitLine, DirData, HomeData, OfRepo, Point } from './shapes';

/** The answers about files, licences and who wrote what: docs/WEB.md. */

/** Git LFS keeps the file elsewhere. The repository has only this. */
export interface Pointer {
  sha256: string;
  size: number;
}

/** An image of the repository in Markdown, as far as the server had time to look at it. */
export interface Image {
  src: string;
  width?: number;
  height?: number;
  /** Only if the server does not have the file of Git LFS that it stands for. */
  pointer?: Pointer;
  /** Blob hash for cache-busted public image URLs. */
  version?: string;
}

export interface Readme {
  name: string;
  /** Its path as an address has it, percent signs included. */
  link: string;
  /** Null when it is too large or not text. */
  html: string | null;
  images: Image[];
}

/** What the first page says about licences: names of SPDX, and files with other words. */
export interface LicenceNames {
  known: string[];
  custom: { path: string; link: string }[];
}

export type HomeAnswer = HomeData & {
  readme: Readme | null;
  licences: LicenceNames;
  /** The latest one. */
  release: { tag: string; name: string; at: string } | null;
};
export type DirAnswer = DirData & { link?: string; readme: Readme | null };

export interface Picture {
  format: string;
  width: number | null;
  height: number | null;
}

/** Where a symbolic link leads. `link` is only there when something of the repository is there. */
export interface Target {
  text: string;
  link: string | null;
  kind: string;
  outside: boolean;
}

export interface FileFacts {
  kind: 'file' | 'program' | 'link' | 'submodule';
  mode: string;
  id: string;
  size: number;
  what: 'text' | 'empty' | 'picture' | 'binary' | 'large' | 'pointer' | 'link' | 'submodule';
  language: string;
  encoding: string;
  crlf: boolean;
  lines: number;
  /** The last line has no line break behind it. */
  open_end: boolean;
  picture: Picture | null;
  target: Target | null;
  /** For a file in Git LFS. If the server does not have the file, `what` is `pointer` and `code` the text of it. */
  pointer: Pointer | null;
  address: string | null;
  code?: Code;
}

/** One file at one place in the history. */
export interface AtFile extends OfRepo {
  point: Point;
  path: string;
  /** Only when the path is not UTF-8. */
  link?: string;
  file: FileFacts;
}

export interface FileAnswer extends AtFile {
  page: 'file';
  /** Null when finding it took too long for the page. */
  last: CommitLine | null;
  /** Markdown as it looks. */
  html?: string;
  images?: Image[];
}

/** Neighbouring lines that came with the same commit. */
export interface BlameRange {
  first: number;
  lines: number;
  /** Which of `commits`. */
  commit: number;
  /** The first of these lines in the file as that commit left it. */
  original: number;
  /** The same file before that commit, under the name it had. */
  before?: { commit: string; link: string };
}

export interface BlameAnswer extends AtFile {
  page: 'blame';
  /** Null while the server is still working on it. */
  blame: { complete: boolean; ranges: BlameRange[]; commits: CommitLine[] } | null;
}

export interface Licence {
  id: string;
  name: string;
  osi: boolean;
  fsf: boolean;
  about: string;
  /** Whether later versions count too, as a code. Empty where that is no question. */
  versions: string;
  /** Codes. The words are in features/licence/rules.ts. */
  permitted: string[];
  required: string[];
  excluded: string[];
}

export interface LicenceAnswer extends OfRepo {
  page: 'licence';
  point: Point | null;
  licences: Licence[];
  files: {
    path: string;
    link: string;
    reading: 'known' | 'custom' | 'empty';
    licences: string[];
    text: string;
    complete: boolean;
  }[];
}
