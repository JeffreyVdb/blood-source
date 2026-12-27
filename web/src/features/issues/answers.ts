import * as t from '#texts/new-issue';
import type { TemplateField } from '../../api/shapes-issues';
import type { Wrong } from '../../app/form';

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
export function mistakeIn(fields: TemplateField[], form: FormData): Wrong<string> | undefined {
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
    if (field.regex && !fits(field.regex, text))
      return { at, text: t.doesNotFit({ pattern: field.regex }) };
  }
  return undefined;
}

/** A pattern that this browser cannot read stops nobody. */
function fits(regex: string, text: string): boolean {
  try {
    return new RegExp(regex).test(text);
  } catch {
    return true;
  }
}
