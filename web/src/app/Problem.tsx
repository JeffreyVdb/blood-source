import { Match, Switch } from 'solid-js';
import type { ApiError } from '../api/client';

/** Why there is no answer from the server, and where to look. It belongs in a notice. */
export function Problem(props: { error: ApiError }) {
  return (
    <Switch>
      <Match when={props.error.kind === 'unreachable'}>
        <div>
          <p>
            <strong>The server is not responding.</strong>
          </p>
          <p>
            Check your connection, and check that <code>blood-source</code> is running.
          </p>
        </div>
      </Match>
      <Match when={props.error.kind === 'status'}>
        <div>
          <p>
            <strong>The server answered with an error.</strong>
          </p>
          <p>
            HTTP {props.error.status}
            {props.error.message ? `: ${props.error.message}` : ''}
          </p>
        </div>
      </Match>
      <Match when={props.error.kind === 'format'}>
        <div>
          <p>
            <strong>Something else answered.</strong>
          </p>
          <p>
            The answer is not from Blood Source. If there is a proxy in front of the server, check
            where it sends <code>/api</code>.
          </p>
        </div>
      </Match>
    </Switch>
  );
}
