import { useNavigate } from '@solidjs/router';
import { createSignal, For, Show } from 'solid-js';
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
      <p class="prose">
        A deleted repository is kept for 30 days. Until then it can come back as it was, with
        everything in it.
      </p>
      <Show
        when={props.deleted.length > 0}
        fallback={<p class="sheet panel">No repository of {props.organisation} is deleted.</p>}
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
                      {(at) => (
                        <>
                          Deleted <Time at={at()} />
                        </>
                      )}
                    </Show>
                    <Show when={repo().purge_after}>
                      {(at) => (
                        <>
                          , gone for good <Time at={at()} />
                        </>
                      )}
                    </Show>
                  </p>
                </div>
                <button class="button quiet" type="button" onClick={() => setBack(repo())}>
                  Bring back<span class="sr"> {repo().name}</span>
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

function BringBack(props: { organisation: string; repo: DeletedRepository; onClose: () => void }) {
  const navigate = useNavigate();
  const { busy, at, submit } = createForm<'name'>({
    check: ({ name }) => (name.trim() ? undefined : { at: 'name', text: 'Enter a name.' }),
    send: async ({ name }) => {
      await change(
        'POST',
        `/api/blood-source/v1/deleted-repositories/${props.repo.id}/undelete`,
        { name: name.trim() },
        { forget: pagesOf(props.organisation) },
      );
      toast(`${name.trim()} is back.`);
      navigate(repoAddress({ owner: props.organisation, name: name.trim() }));
    },
    explain: (error) => ({ at: 'name', text: error.message }),
  });
  return (
    <Dialog title={`Bring back ${props.repo.name}`} onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <NameField
          name="name"
          label="Name"
          autocomplete={'off' as 'username'}
          value={props.repo.name}
          hint="Choose another one if there is a new repository with this name."
          error={at('name')}
        />
        <div class="choices">
          <SendButton busy={busy()}>Bring back</SendButton>
          <button class="button quiet" type="button" onClick={() => props.onClose()}>
            Cancel
          </button>
        </div>
      </form>
    </Dialog>
  );
}
