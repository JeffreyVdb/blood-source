import { useNavigate } from '@solidjs/router';
import { createSignal, For, Show } from 'solid-js';
import * as fields from '#texts/fields';
import * as t from '#texts/organisation-settings';
import { change } from '../../api/page';
import type { DeletedRepository } from '../../api/shapes-people';
import { repoAddress } from '../../app/addresses';
import { createForm } from '../../app/form';
import { Dialog } from '../../design/Dialog';
import { FormError, NameField, SendButton } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Time } from '../../design/Time';
import { toast } from '../../design/toast';
import { pagesOf } from './addresses';

/** Repositories that were deleted, until they are gone for good. */
export function Deleted(props: { organisation: string; deleted: DeletedRepository[] }) {
  const [back, setBack] = createSignal<DeletedRepository>();
  return (
    <div class="stack">
      <p class="prose">{t.keptFor}</p>
      <Show
        when={props.deleted.length > 0}
        fallback={<p class="sheet panel">{t.noneDeleted({ organisation: props.organisation })}</p>}
      >
        <ul class="rows sheet entries">
          <For each={props.deleted} keyed={(repo) => repo.id}>
            {(repo) => (
              <li>
                <Icon name={repo().private ? 'lock' : 'repo'} />
                <div class="entry">
                  <p class="entry-name">
                    <strong>{repo().name}</strong>
                  </p>
                  <p class="small muted">
                    <Show when={repo().deleted_at}>
                      {(at) => <When at={at()} until={repo().purge_after} />}
                    </Show>
                  </p>
                </div>
                <button
                  class="button quiet"
                  type="button"
                  aria-label={t.bringBackRepository({ name: repo().name })}
                  onClick={() => setBack(repo())}
                >
                  {t.bringBack}
                </button>
              </li>
            )}
          </For>
        </ul>
      </Show>
      <Show when={back()}>
        {(repo) => (
          <BringBack
            organisation={props.organisation}
            repo={repo()}
            onClose={() => setBack(undefined)}
          />
        )}
      </Show>
    </div>
  );
}

/** When it was deleted, and when it is gone for good. */
function When(props: { at: string; until: string | null }) {
  const time = () => <Time at={props.at} />;
  return (
    <Show when={props.until} fallback={t.deletedAt({ time })}>
      {(until) => <>{t.deletedUntil({ time, until: () => <Time at={until()} /> })}</>}
    </Show>
  );
}

function BringBack(props: { organisation: string; repo: DeletedRepository; onClose: () => void }) {
  const navigate = useNavigate();
  const { busy, at, submit } = createForm<'name'>({
    check: ({ name }) => (name.trim() ? undefined : { at: 'name', text: fields.enterName }),
    send: async ({ name }) => {
      await change(
        'POST',
        `/api/blood-source/v1/deleted-repositories/${props.repo.id}/undelete`,
        { name: name.trim() },
        { forget: pagesOf(props.organisation) },
      );
      toast(t.isBack({ name: name.trim() }));
      navigate(repoAddress({ owner: props.organisation, name: name.trim() }));
    },
    explain: (error) => ({ at: 'name', text: error.message }),
  });
  return (
    <Dialog
      title={t.bringBackRepository({ name: props.repo.name })}
      onClose={() => props.onClose()}
    >
      <form class="form" onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <NameField
          name="name"
          label={fields.name}
          autocomplete={'off' as 'username'}
          value={props.repo.name}
          hint={t.bringBackHint}
          error={at('name')}
        />
        <div class="choices">
          <SendButton busy={busy()}>{t.bringBack}</SendButton>
          <button class="button quiet" type="button" onClick={() => props.onClose()}>
            {fields.cancel}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
