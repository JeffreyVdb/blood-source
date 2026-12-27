import { createSignal, flush } from 'solid-js';
import { ApiError, inWords } from '../api/client';

/** What is wrong in a form: at a field, or with the whole thing. */
export type Wrong<Field extends string> = { at: Field | 'form'; text: string };

/**
 * A form that is sent once at a time and says at the right field what is wrong. The fields are
 * found by `name`. `check` finds mistakes before anything is sent, and may take a while. `send` does the work: while it
 * runs, `busy` is true. `explain` says where an error of the server belongs; without it, the
 * server's words show above the form.
 *
 *     const { busy, at, submit } = createForm<'name' | 'description'>({
 *       check: ({ name }) => (name ? undefined : { at: 'name', text: 'Enter a name.' }),
 *       send: (values) => change('POST', '/api/v1/user/repos', values, { forget: [''] }),
 *     });
 *     <form onSubmit={submit} novalidate>
 *       <FormError text={at('form')} />
 *       <TextField name="name" label="Name" error={at('name')} />
 */
export function createForm<Field extends string>(options: {
  check?: (
    values: Record<Field, string>,
  ) => Wrong<Field> | undefined | Promise<Wrong<Field> | undefined>;
  send: (values: Record<Field, string>) => Promise<unknown>;
  explain?: (error: ApiError) => Wrong<Field> | undefined;
}) {
  const [busy, setBusy] = createSignal(false);
  const [wrong, setWrong] = createSignal<Wrong<Field>>();

  const submit = async (event: SubmitEvent & { currentTarget: HTMLFormElement }) => {
    event.preventDefault();
    if (busy()) return;
    const form = event.currentTarget;
    const values = Object.fromEntries(new FormData(form)) as Record<Field, string>;

    // An error that comes a second time is only read out if it was gone in between.
    setWrong(undefined);
    flush();
    const checked = options.check?.(values);
    let found: Wrong<Field> | undefined;
    if (checked instanceof Promise) {
      setBusy(true);
      found = await checked;
      if (found) setBusy(false);
    } else found = checked;
    if (!found) {
      setBusy(true);
      try {
        await options.send(values);
      } catch (error) {
        const explained =
          error instanceof ApiError && error.kind === 'status'
            ? options.explain?.(error)
            : undefined;
        found = explained ?? { at: 'form', text: inWords(error) };
      } finally {
        setBusy(false);
      }
    }
    setWrong(() => found);
    flush();
    if (found && found.at !== 'form') {
      const field = form.elements.namedItem(found.at);
      // Of several with one name, such as choices, the first.
      const first = field instanceof Element ? field : field?.[0];
      (first as HTMLElement | undefined)?.focus();
    }
  };

  const at = (field: Field | 'form') => {
    const now = wrong();
    return now?.at === field ? now.text : undefined;
  };
  return { busy, at, submit };
}
