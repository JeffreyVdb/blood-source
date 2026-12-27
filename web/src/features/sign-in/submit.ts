import { createSignal, flush } from 'solid-js';
import { ApiError } from '../../api/client';

/** What is wrong in a form: at a field, or with the whole thing. */
export type Wrong<Field extends string> =
  { at: Field; text: string } | { at: 'form'; text: string };

/**
 * Sends a form with a name and a password. `check` finds mistakes before anything is sent, `send`
 * leaves the page when it works, and `explain` says where an error of the server belongs.
 */
export function createSubmit(options: {
  check: (name: string, password: string) => Wrong<'name' | 'password'> | undefined;
  send: (name: string, password: string) => Promise<void>;
  explain: (error: ApiError) => Wrong<'name' | 'password'>;
}) {
  const [busy, setBusy] = createSignal(false);
  const [wrong, setWrong] = createSignal<Wrong<'name' | 'password'>>();

  const submit = async (event: SubmitEvent & { currentTarget: HTMLFormElement }) => {
    event.preventDefault();
    if (busy()) return;
    const form = event.currentTarget;
    const text = (name: string) => (form.elements.namedItem(name) as HTMLInputElement).value;
    const name = text('name').trim();
    const password = text('password');

    // An error that comes a second time is only read out if it was gone in between.
    setWrong(undefined);
    flush();
    let found = options.check(name, password);
    if (!found) {
      setBusy(true);
      try {
        // It stays busy, because the browser is on its way to the next page.
        return await options.send(name, password);
      } catch (error) {
        found = explained(error, options.explain);
      }
    }
    setBusy(false);
    setWrong(found);
    flush();
    if (found.at !== 'form') (form.elements.namedItem(found.at) as HTMLInputElement).focus();
  };

  const at = (field: 'name' | 'password' | 'form') => {
    const now = wrong();
    return now?.at === field ? now.text : undefined;
  };
  return { busy, at, submit };
}

function explained(
  error: unknown,
  explain: (error: ApiError) => Wrong<'name' | 'password'>,
): Wrong<'name' | 'password'> {
  if (!(error instanceof ApiError)) throw error;
  return error.kind === 'status' ? explain(error) : { at: 'form', text: serverTrouble(error) };
}

/** A sentence for an error that has nothing to do with what the person typed. */
export function serverTrouble(error: ApiError): string {
  if (error.kind === 'unreachable')
    return 'The server is not responding. Check your connection and try again.';
  if (error.kind === 'format') return 'The answer is not from Blood Source. Try again later.';
  return error.message || `The server answered with an error (HTTP ${error.status}).`;
}
