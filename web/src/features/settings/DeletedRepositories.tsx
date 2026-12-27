import { createSignal, For, Show } from 'solid-js';
import * as t from '#texts/settings';
import * as list from '#texts/list';
import { ApiError } from '../../api/client';
import { BASE, change } from '../../api/page';
import type { DeletedRepository } from '../../api/shapes-settings';
import { repoAddress } from '../../app/addresses';
import { FormError, SendButton, TextField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Time } from '../../design/Time';
import { createSettingsForm } from './form';
import { sizeInWords } from '../../app/size';
import { dayInWords } from './words';

/** Deleted repositories, each with the way back. */
export function DeletedRepositories(props: { repositories: DeletedRepository[]; none: string }) {
  const [restored, setRestored] = createSignal<{ owner: string; name: string }>();
  return (
    <>
      <div role="status">
        <Show when={restored()}>
          {(repo) => (
            <p class="notice">
              <Icon name="check" />
              <span>
                {t.restored({
                  repository: () => (
                    <a href={repoAddress(repo())}>
                      {repo().owner}/{repo().name}
                    </a>
                  ),
                })}
              </span>
            </p>
          )}
        </Show>
      </div>
      <Show when={props.repositories.length > 0} fallback={<p class="muted">{props.none}</p>}>
        <ul class="sheet rows things">
          <For each={props.repositories} keyed={(repository) => repository.id}>
            {(repository) => <Row repository={repository()} onRestored={setRestored} />}
          </For>
        </ul>
      </Show>
    </>
  );
}

function Row(props: {
  repository: DeletedRepository;
  onRestored: (repository: { owner: string; name: string }) => void;
}) {
  // Its name may have been taken in the meantime. Only then does it need another one.
  const [taken, setTaken] = createSignal(false);
  const field = () => `name-${props.repository.id}`;
  const { busy, at, submit, keep } = createSettingsForm<string>({
    check: (values) =>
      taken() && !values[field()]?.trim() ? { at: field(), text: t.enterAnotherName } : undefined,
    send: async (values) => {
      const { id, owner, name: before } = props.repository;
      const { onRestored } = props;
      const name = values[field()]?.trim() || before;
      try {
        await change(
          'POST',
          `${BASE}/deleted-repositories/${id}/undelete`,
          name === before ? {} : { name },
          { forget: [''] },
        );
      } catch (error) {
        if (error instanceof ApiError && error.code === 'name-taken') setTaken(true);
        throw error;
      }
      onRestored({ owner, name });
    },
    explain: (error) =>
      [409, 422].includes(error.status) ? { at: field(), text: error.message } : undefined,
  });
  return (
    <li>
      <Icon name={props.repository.private ? 'lock' : 'repo'} />
      <div class="thing">
        <span class="thing-name">
          {props.repository.owner}/{props.repository.name}
          <Show when={props.repository.private}>
            <span class="label">{list.isPrivate}</span>
          </Show>
        </span>
        <Show when={props.repository.deleted_at}>
          {(when) => (
            <span class="muted">
              {props.repository.size > 0
                ? t.deletedAtWithSize({
                    time: () => <Time at={when()} />,
                    size: sizeInWords(props.repository.size),
                  })
                : t.deletedAt({ time: () => <Time at={when()} /> })}
            </span>
          )}
        </Show>
        <Show when={props.repository.purge_after}>
          {(until) => <span class="muted">{t.goneAfter({ date: dayInWords(until()) })}</span>}
        </Show>
      </div>
      <form class="line-form" ref={keep} onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <Show when={taken()}>
          <TextField name={field()} label={t.newName} exact error={at(field())} />
        </Show>
        <SendButton busy={busy()} quiet>
          {t.restore}
        </SendButton>
      </form>
    </li>
  );
}
