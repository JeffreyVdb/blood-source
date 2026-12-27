import { onCleanup } from 'solid-js';
import { createForm } from '../../app/form';
import { toast } from '../../design/toast';

type Values<Field extends string> = Record<Field, string>;
type Options<Field extends string> = Parameters<typeof createForm<Field>>[0] & {
  /** What to say when it worked: 'The description is saved.' */
  saved?: string;
  /**
   * Empties the form after it worked: for adding one more of something. A function empties what the
   * fields don't know. Nothing is emptied when somebody typed on in the meantime.
   */
  adds?: boolean | (() => void);
  /**
   * Goes elsewhere after it worked. Nobody is asked about this form then, and nobody can type on while
   * it is sent: that would be lost.
   */
  leaves?: (values: Values<Field>) => unknown;
};

interface Kept {
  isChanged: () => boolean;
}
const kept = new Set<Kept>();

/** Whether a form on the page has something in it that was not sent. */
export const hasUnsaved = () => [...kept].some((form) => form.isChanged());

/**
 * A form of the settings: like `createForm`, and it says when it worked. Whoever leaves with
 * something typed that was not sent is asked first. `keep` goes to the `ref` of the form.
 */
export function createSettingsForm<Field extends string>(options: Options<Field>) {
  let form: HTMLFormElement | undefined;
  let before: string | undefined;
  let touched = false;
  /** What was in it after the last change, if there was one since it was sent. */
  let typed: FormData | undefined;
  let isLeaving = false;

  const { busy, at, submit } = createForm<Field>({
    ...options,
    send: async (values) => {
      const sent = form && contents(form);
      typed = undefined;
      const open = options.leaves && form && hold(form);
      try {
        await options.send(values);
      } catch (error) {
        open?.();
        throw error;
      }
      if (typed && contents(typed) !== sent) {
        // Somebody typed on while this was under way. That is still to be sent.
        if (form) pickAgain(form, typed);
        before = sent;
      } else {
        touched = false;
        if (typeof options.adds === 'function') options.adds();
        if (options.adds) form?.reset();
        before = form && contents(form);
      }
      if (options.saved) toast(options.saved);
      isLeaving = options.leaves !== undefined;
      await options.leaves?.(values);
      open?.();
    },
  });

  // What was there first is read when somebody arrives in the form, because a page can get a
  // newer answer until then.
  const look = () => {
    if (!touched && form) before = contents(form);
  };
  const keep = (element: HTMLFormElement) => {
    form = element;
    element.addEventListener('focusin', look);
    element.addEventListener('pointerdown', look);
    element.addEventListener('input', () => {
      touched = true;
      isLeaving = false;
      typed = new FormData(element);
    });
  };
  const me: Kept = {
    isChanged: () =>
      touched && !isLeaving && form !== undefined && form.isConnected && contents(form) !== before,
  };
  kept.add(me);
  onCleanup(() => kept.delete(me));
  return { busy, at, submit, keep };
}

/** Nothing in the form can be used until the function that this gives was called. */
function hold(form: HTMLFormElement): () => void {
  const active = document.activeElement;
  form.toggleAttribute('inert', true);
  return () => {
    form.toggleAttribute('inert', false);
    if (active instanceof HTMLElement && form.contains(active)) active.focus();
  };
}

const contents = (from: HTMLFormElement | FormData) =>
  JSON.stringify([...(from instanceof FormData ? from : new FormData(from))]);

/** A new answer of the server chooses in a list what it says, over what somebody chose there. */
function pickAgain(form: HTMLFormElement, picked: FormData) {
  for (const field of form.querySelectorAll('select')) {
    const value = picked.get(field.name);
    if (typeof value === 'string') field.value = value;
  }
}
