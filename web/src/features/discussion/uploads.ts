import { createSignal, onCleanup } from 'solid-js';
import { ApiError, inWords, sendFile } from '../../api/client';
import type { Repo } from '../../api/shapes';
import { ours } from './api';

/** A file on its way to the server, or one that did not get there. */
export interface Upload {
  id: number;
  file: File;
  sent: number;
  /** Why it is not there. */
  wrong?: string;
}

export interface Uploaded {
  uuid: string;
  name: string;
  isPicture: boolean;
}

const read = (json: unknown): Uploaded => {
  const { uuid, name, format } = json as { uuid: string; name: string; format?: string | null };
  if (!uuid || !name) throw new TypeError('no attachment');
  return { uuid, name, isPicture: Boolean(format) };
};

/**
 * Uploads files one after the other, so that they come into a text in the order in which somebody
 * chose them. `onDone` hears of each that is there. What failed stays in `all` until it is tried
 * again or left out.
 */
export function createUploads(options: {
  repo: () => Repo;
  /** Where a file goes, if it is not for a text of the repository. */
  path?: (file: File) => string;
  onDone: (one: Upload, file: Uploaded) => void;
}) {
  const [all, setAll] = createSignal<readonly Upload[]>([]);
  let count = 0;
  const waiting: Upload[] = [];
  let now: { id: number; stop: AbortController } | undefined;
  let isGone = false;

  const drop = (id: number) => setAll((all) => all.filter((one) => one.id !== id));
  const change = (id: number, to: Partial<Upload>) =>
    setAll((all) => all.map((one) => (one.id === id ? { ...one, ...to } : one)));

  const next = async (): Promise<void> => {
    const one = now || isGone ? undefined : waiting.shift();
    if (!one) return;
    const stop = new AbortController();
    now = { id: one.id, stop };
    try {
      const path =
        options.path?.(one.file) ??
        `${ours(options.repo())}/attachments?name=${encodeURIComponent(one.file.name)}`;
      const done = await sendFile(path, one.file, {
        read,
        signal: stop.signal,
        onSent: (sent) => change(one.id, { sent: Math.min(sent, one.file.size) }),
      });
      if (!stop.signal.aborted) {
        drop(one.id);
        options.onDone(one, done);
      }
    } catch (error) {
      if (!stop.signal.aborted)
        change(one.id, { wrong: error instanceof ApiError ? inWords(error) : String(error) });
    }
    now = undefined;
    return next();
  };
  onCleanup(() => {
    isGone = true;
    now?.stop.abort();
  });

  return {
    all,
    isBusy: () => all().some((one) => one.wrong === undefined),
    add: (files: Iterable<File>): Upload[] => {
      const added = [...files].map((file) => ({ id: (count += 1), file, sent: 0 }));
      setAll((all) => [...all, ...added]);
      waiting.push(...added);
      void next();
      return added;
    },
    again: (one: Upload) => {
      change(one.id, { sent: 0, wrong: undefined });
      waiting.push(one);
      void next();
    },
    leave: (one: Upload) => {
      drop(one.id);
      const place = waiting.findIndex(({ id }) => id === one.id);
      if (place >= 0) waiting.splice(place, 1);
      if (now?.id === one.id) now.stop.abort();
    },
  };
}
