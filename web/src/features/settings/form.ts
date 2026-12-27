import { onCleanup } from 'solid-js';
import { createForm } from '../../app/form';
import { toast } from '../../design/toast';

type Options<Field extends string> = Parameters<typeof createForm<Field>>[0] & {
  /** What to say when it worked: 'The description is saved.' */
  saved?: string;
  /** Empties the form after it worked: for adding one more of something. */
  adds?: boolean;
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

  const { busy, at, submit } = createForm<Field>({
    ...options,
    send: async (values) => {
      await options.send(values);
      touched = false;
      if (options.adds) form?.reset();
      before = form && contents(form);
      if (options.saved) toast(options.saved);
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
    element.addEventListener('input', () => (touched = true));
  };
  const me: Kept = {
    isChanged: () =>
      touched && !busy() && form !== undefined && form.isConnected && contents(form) !== before,
  };
  kept.add(me);
  onCleanup(() => kept.delete(me));
  return { busy, at, submit, keep };
}

const contents = (form: HTMLFormElement) => JSON.stringify([...new FormData(form)]);
