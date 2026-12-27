/** An answer, and the pattern from a file of the repository that it should fit. */
export type Asked = { regex: string; answer: string };

/** How long all patterns of a form may take together, with the start of the worker. */
const LONGEST_MS = 2000;

const start = () =>
  new Worker(new URL('./patterns.worker.ts', import.meta.url), { type: 'module' });

/**
 * The number of the first answer that does not fit, or -1. Anybody can write the pattern, and some take
 * for ever. So it runs beside the page, and is ended when it takes too long. Then it stops nobody.
 */
export function firstMisfit(asked: Asked[], startWorker: () => Worker = start): Promise<number> {
  if (asked.length === 0) return Promise.resolve(-1);
  return new Promise((resolve) => {
    let worker: Worker | undefined;
    const end = (found: number) => {
      clearTimeout(timer);
      worker?.terminate();
      resolve(found);
    };
    const timer = setTimeout(() => end(-1), LONGEST_MS);
    try {
      worker = startWorker();
      worker.onmessage = ({ data }: MessageEvent<number>) => end(data);
      worker.onerror = () => end(-1);
      worker.postMessage(asked);
    } catch {
      end(-1);
    }
  });
}
