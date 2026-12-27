import { Show } from 'solid-js';
import { Icon } from '../../design/Icon';

/** A place for an error about a whole form. It is there from the start, so that it is read out. */
export function FormError(props: { text?: string }) {
  return (
    <div role="alert">
      <Show when={props.text}>
        <div class="notice fail on-clot">
          <Icon name="issue" />
          <p>{props.text}</p>
        </div>
      </Show>
    </div>
  );
}
