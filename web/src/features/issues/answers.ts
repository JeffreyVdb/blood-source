import * as t from '#texts/new-issue';
import type { TemplateField } from '../../api/shapes-issues';
import type { Wrong } from '../../app/form';
import { firstMisfit, type Asked } from './patterns';

/** What is filled into a form of the repository. */

/** The name of a field on the page: ids of a file must not meet those of the page. */
export const nameOfField = ({ id }: Pick<TemplateField, 'id'>) => `field-${id}`;

/** The answers as the server wants them. */
export function valuesOf(fields: TemplateField[], form: FormData) {
  return fields
    .filter(({ kind }) => kind !== 'markdown')
    .map((field) => ({
      id: field.id,
      values: form
        .getAll(nameOfField(field))
        .map(String)
        .filter((value) => value !== '' || field.kind === 'input' || field.kind === 'textarea'),
    }));
}

/** The first answer that is missing or does not fit. The server looks again, except at `regex`. */
export async function mistakeIn(
  fields: TemplateField[],
  form: FormData,
  misfit = firstMisfit,
): Promise<Wrong<string> | undefined> {
  const patterns: (Asked & Wrong<string>)[] = [];
  const mistake = plainMistakeIn(fields, form, patterns);
  // The patterns belong to answers before that mistake.
  return patterns[await misfit(patterns)] ?? mistake;
}

/** The first mistake but for `regex`. What has to be asked about before it goes into `patterns`. */
function plainMistakeIn(
  fields: TemplateField[],
  form: FormData,
  patterns: (Asked & Wrong<string>)[],
): Wrong<string> | undefined {
  for (const field of fields) {
    if (field.kind === 'markdown') continue;
    const at = nameOfField(field);
    const values = form.getAll(at).map(String);
    const text = values[0]?.trim() ?? '';
    if (field.kind === 'checkboxes') {
      const isMissing =
        (field.required && values.length === 0) ||
        field.options.some(({ label, required }) => required && !values.includes(label));
      if (isMissing) return { at, text: t.tickRequired };
      continue;
    }
    if (!text) {
      if (field.required)
        return { at, text: field.kind === 'dropdown' ? t.chooseOne : t.answerThis };
      continue;
    }
    if (field.number && !Number.isFinite(Number(text))) return { at, text: t.enterNumber };
    if (field.regex)
      patterns.push({
        regex: field.regex,
        answer: text,
        at,
        text: t.doesNotFit({ pattern: field.regex }),
      });
  }
  return undefined;
}
