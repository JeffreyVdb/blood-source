import type { JSX } from '@solidjs/web';
import { Errored, Loading, type ParentProps } from 'solid-js';

/**
 * Around a part that loads by itself and that a page can do without. If its code does not come, as after
 * an update of the server, the page stays and `failed` stands there, or nothing.
 */
export function Extra(props: ParentProps<{ failed?: JSX.Element }>) {
  return (
    <Errored fallback={() => props.failed}>
      <Loading fallback={null}>{props.children}</Loading>
    </Errored>
  );
}
