import { sizeInWords } from '../app/size';
import type { Values } from './client';

/**
 * The sentence for a code of the server, from the part `errors` of the texts, or `otherwise`: for a code
 * that this page does not know, and when the texts cannot be loaded. A code whose value is itself a word,
 * such as `too-many {"what":"agents"}`, has a text for each word.
 */
export async function wordsFor(
  code: string | undefined,
  values: Values,
  otherwise: string,
): Promise<string> {
  if (!code) return otherwise;
  try {
    const texts: Record<string, unknown> = await import('#texts/errors');
    const words = Object.values(values).filter((value) => typeof value === 'string');
    const found = [nameOf(code), ...words.map((word) => nameOf(`${code}-${word}`))]
      .filter((name) => Object.hasOwn(texts, name))
      .map((name) => texts[name])[0];
    if (typeof found === 'function')
      return (found as (values: Values) => string)({
        count: values.seconds ?? 0,
        // Some texts say the limit as a size.
        size: typeof values.most === 'number' ? sizeInWords(values.most) : '',
        ...values,
      });
    return typeof found === 'string' ? found : otherwise;
  } catch {
    return otherwise;
  }
}

const nameOf = (key: string) =>
  key.replace(/[^A-Za-z0-9]+([A-Za-z0-9])/g, (_, letter: string) => letter.toUpperCase());
