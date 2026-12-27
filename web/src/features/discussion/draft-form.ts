import { createEffect, createSignal, onCleanup, onSettled } from 'solid-js';
import { useSession } from '../../app/session';
import { dropDraft, readDraft, writeDraft, type Draft } from './drafts';

const TYPING_MS = 300;

/**
 * Keeps what is typed in a form in this browser until it was sent, so that neither a failed request
 * nor leaving the page loses it. `keep` goes to the `ref` of the form.
 *
 *     const draft = createDraft({ place: () => draftOf(place) });
 *     // after sending
 *     draft.sent();
 */
export function createDraft(options: {
  /** What it is written for: `draftOf(place)`. */
  place: () => string;
  /** Which version of a text it changes. */
  version?: () => number;
  /** What was chosen beside the fields, such as labels. */
  more?: () => Record<string, string[]>;
  /** Puts back what `more` said, from last time or, when that is thrown away, from the start. */
  onRestore?: (draft: Draft) => void;
}) {
  const { session } = useSession();
  const [restored, setRestored] = createSignal<Draft>();
  let form: HTMLFormElement | undefined;
  let before = '';
  let timer: ReturnType<typeof setTimeout> | undefined;
  let isWaiting = false;
  /** For whom and for what the form is now. */
  let here: { account: string; place: string } | undefined;

  const contents = () => ({ ...(form ? fieldsOf(form) : {}), ...options.more?.() });
  const save = () => {
    clearTimeout(timer);
    if (!isWaiting || !here) return;
    isWaiting = false;
    const fields = contents();
    if (JSON.stringify(fields) === before) dropDraft(here.account, here.place);
    else
      writeDraft(here.account, here.place, {
        fields,
        version: restored()?.version ?? options.version?.(),
        at: Date.now(),
      });
  };
  const changed = () => {
    isWaiting = true;
    clearTimeout(timer);
    timer = setTimeout(save, TYPING_MS);
  };
  const keep = (element: HTMLFormElement) => {
    form = element;
    element.addEventListener('input', changed);
    element.addEventListener('change', changed);
  };

  onSettled(() => {
    before ||= JSON.stringify(contents());
    window.addEventListener('pagehide', save);
    return () => window.removeEventListener('pagehide', save);
  });
  onCleanup(save);
  createEffect(
    () => ({ account: session().person?.name, place: options.place() }),
    ({ account, place }) => {
      if (!account || !form) return;
      here = { account, place };
      const draft = readDraft(account, place);
      // Whoever was quicker than the answer about who they are goes on with what they typed.
      if (!draft || JSON.stringify(contents()) !== (before ||= JSON.stringify(contents()))) return;
      fill(form, draft.fields);
      options.onRestore?.(draft);
      setRestored(draft);
    },
  );

  const forget = () => {
    clearTimeout(timer);
    isWaiting = false;
    if (here) dropDraft(here.account, here.place);
    setRestored(undefined);
  };
  return {
    keep,
    changed,
    /** What was there from last time, if anything. */
    restored,
    /** After it was sent: it is on the server now. */
    sent: forget,
    /** Throws it away, and puts the form back to how it was. */
    discard: () => {
      forget();
      const fields = JSON.parse(before) as Draft['fields'];
      if (form) fill(form, fields);
      options.onRestore?.({ fields, at: 0 });
    },
  };
}

type Field = HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement;
const fieldsIn = (form: HTMLFormElement) =>
  [...form.elements].filter(
    (field): field is Field =>
      field.matches('input:not([type=hidden], [type=search]), textarea, select') &&
      (field as Field).name !== '',
  );
const isBox = (field: Field): field is HTMLInputElement =>
  field.type === 'checkbox' || field.type === 'radio';

function fieldsOf(form: HTMLFormElement): Draft['fields'] {
  const fields: Draft['fields'] = {};
  for (const field of fieldsIn(form)) {
    const all = (fields[field.name] ??= []);
    if (field instanceof HTMLSelectElement)
      all.push(...[...field.selectedOptions].map(({ value }) => value));
    else if (!isBox(field) || field.checked) all.push(field.value);
  }
  return fields;
}

function fill(form: HTMLFormElement, fields: Draft['fields']) {
  for (const field of fieldsIn(form)) {
    const values = fields[field.name];
    if (!values) continue;
    if (field instanceof HTMLSelectElement)
      for (const option of field.options) option.selected = values.includes(option.value);
    else if (isBox(field)) field.checked = values.includes(field.value);
    else field.value = values[0] ?? '';
  }
}
