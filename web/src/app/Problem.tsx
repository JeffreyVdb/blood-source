import { Match, Switch } from 'solid-js';
import * as t from '#texts/common';
import type { ApiError } from '../api/client';

/** 'HTTP 503: Too busy'. The words are the server's. */
const statusOf = ({ status, message }: ApiError) =>
  `HTTP ${status}${message ? `: ${message}` : ''}`;

/** Why there is no answer from the server, and where to look. It belongs in a notice. */
export function Problem(props: { error: ApiError }) {
  return (
    <Switch>
      <Match when={props.error.kind === 'unreachable'}>
        <div>
          <p>
            <strong>{t.noResponse}</strong>
          </p>
          <p>{t.checkConnection({ program: (words) => <code>{words}</code> })}</p>
        </div>
      </Match>
      <Match when={props.error.kind === 'status'}>
        <div>
          <p>
            <strong>{t.answeredWithError}</strong>
          </p>
          <p>{statusOf(props.error)}</p>
        </div>
      </Match>
      <Match when={props.error.kind === 'format'}>
        <div>
          <p>
            <strong>{t.somethingElse}</strong>
          </p>
          <p>{t.checkProxy({ address: (words) => <code>{words}</code> })}</p>
        </div>
      </Match>
      <Match when={props.error.kind === 'account'}>
        <p>{props.error.message}</p>
      </Match>
    </Switch>
  );
}
