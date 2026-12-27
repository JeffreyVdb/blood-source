import type { Asked } from './patterns';

/** Answers with the number of the first answer that does not fit, or -1. */
self.onmessage = ({ data }: MessageEvent<Asked[]>) => {
  self.postMessage(data.findIndex(({ regex, answer }) => !fits(regex, answer)));
};

/** A pattern that this browser cannot read stops nobody. */
function fits(regex: string, text: string): boolean {
  try {
    return new RegExp(regex).test(text);
  } catch {
    return true;
  }
}
