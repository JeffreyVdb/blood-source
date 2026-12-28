import * as t from '#texts/settings';
import { sizeInWords } from '../../app/size';
import { dateInWords } from '../../app/language';
import type { ApiError } from '../../api/client';
import type { Wrong } from '../../app/form';

/** For `explain`: what the server refuses because of what somebody typed belongs to that field. */
export const belongsTo =
  <Field extends string>(field: Field) =>
  (error: ApiError): Wrong<Field> | undefined =>
    [400, 409, 422].includes(error.status) ? { at: field, text: error.message } : undefined;

/** The server measures a repository when it tidies it up, so after a push there may be no size yet. */
export const measuredInWords = (bytes: number) => (bytes > 0 ? sizeInWords(bytes) : t.notMeasured);

/** '3 March 2026', in the clock of the browser. */
export const dayInWords = (at: string) => dateInWords(Date.parse(at));

/** What a browser calls itself, in words that people know. */
export function browserInWords(agent: string): string {
  const browser = /\b(?:Edg|EdgA|EdgiOS)\//.test(agent)
    ? 'Edge'
    : /\b(?:OPR|Opera)\//.test(agent)
      ? 'Opera'
      : /\b(?:Firefox|FxiOS)\//.test(agent)
        ? 'Firefox'
        : /\b(?:Chrome|CriOS|Chromium)\//.test(agent)
          ? 'Chrome'
          : /\bVersion\/.*Safari\//.test(agent)
            ? 'Safari'
            : undefined;
  const system = /\b(?:iPhone|iPad)\b/.test(agent)
    ? 'iOS'
    : /\bAndroid\b/.test(agent)
      ? 'Android'
      : /\bWindows\b/.test(agent)
        ? 'Windows'
        : /\bMac OS X\b/.test(agent)
          ? 'macOS'
          : /\bLinux\b/.test(agent)
            ? 'Linux'
            : undefined;
  if (!browser) return agent.trim() ? agent : t.unknownProgram;
  return system ? t.browserOn({ browser, system }) : browser;
}

/** A mistake that is easy to make, and bad: the half that must stay secret. */
const PRIVATE = /-----BEGIN [A-Z ]*PRIVATE KEY-----|^PuTTY-User-Key-File/;

/** What is wrong with a public key that somebody pasted, before it is sent. `none` if there is nothing. */
export function badPublicKey(typed: string, none: string): string | undefined {
  const text = typed.trim();
  if (!text) return none;
  if (PRIVATE.test(text)) return t.privateKey;
  return text.includes('\n') ? t.pasteOneKey : undefined;
}
