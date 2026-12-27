import { For, Show } from 'solid-js';
import * as t from '#texts/one-issue';
import type { Repo } from '../../api/shapes';
import type { CloseReason } from '../../api/shapes-issues';
import { Icon, type IconName } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { changeIn, ours } from '../discussion/api';
import type { Commenting } from '../discussion/CommentForm';
import { createAct } from '../settings/act';

/** Closes an issue with a reason, or opens it again. What was typed becomes a comment first. */
export function createStateChange(repo: () => Repo, number: () => number) {
  const { run, busy, error } = createAct();
  const set = (body: object, commenting?: Commenting) =>
    run('state', async () => {
      await commenting?.send();
      await changeIn(repo(), 'PATCH', `${ours(repo())}/issues/${number()}`, body);
    });
  return {
    close: (reason: CloseReason, commenting?: Commenting) =>
      set({ state: 'closed', close_reason: reason }, commenting),
    reopen: (commenting?: Commenting) => set({ state: 'open' }, commenting),
    busy: () => busy('state'),
    error,
  };
}
type StateChange = ReturnType<typeof createStateChange>;

const REASONS: { reason: CloseReason; icon: IconName; words: string; about: string }[] = [
  { reason: 'done', icon: 'check', words: t.asDone, about: t.asDoneAbout },
  { reason: 'not-planned', icon: 'close', words: t.asNotPlanned, about: t.asNotPlannedAbout },
  { reason: 'duplicate', icon: 'copy', words: t.asDuplicate, about: t.asDuplicateAbout },
];

export function CloseButton(props: { state: StateChange; commenting?: Commenting }) {
  return (
    <Menu
      button={
        <>
          <Show when={props.state.busy()}>
            <Icon name="wait" />
          </Show>
          {props.commenting?.hasText() ? t.commentAndClose : t.close}
          <Icon name="down" />
        </>
      }
    >
      {(close) => (
        <For each={REASONS}>
          {({ reason, icon, words, about }) => (
            <button
              class="reason"
              type="button"
              onClick={() => {
                close();
                void props.state.close(reason, props.commenting);
              }}
            >
              <Icon name={icon} />
              <span>
                {words}
                <span class="muted small">{about}</span>
              </span>
            </button>
          )}
        </For>
      )}
    </Menu>
  );
}

export function ReopenButton(props: { state: StateChange; commenting?: Commenting }) {
  return (
    <button
      class="button quiet"
      type="button"
      aria-busy={props.state.busy() ? 'true' : 'false'}
      onClick={() => void props.state.reopen(props.commenting)}
    >
      <Icon name={props.state.busy() ? 'wait' : 'issue'} />
      {props.commenting?.hasText() ? t.commentAndReopen : t.reopen}
    </button>
  );
}
