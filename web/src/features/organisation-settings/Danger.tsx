import { useNavigate } from '@solidjs/router';
import { number } from '../../app/language';
import { createSignal, Show } from 'solid-js';
import { change, forgetOnLeaving } from '../../api/page';
import type { OrganisationSettingsData } from '../../api/shapes-people';
import { accountAddress } from '../../app/addresses';
import { createNameCheck } from '../../app/check-name';
import { createForm } from '../../app/form';
import { counted } from '../../app/query';
import { ConfirmByName } from '../../design/ConfirmByName';
import { FormError, NameField, SendButton } from '../../design/Field';
import { toast } from '../../design/toast';

/** Another name, and deleting: what changes the addresses of everything in the organisation. */
export function Danger(props: { data: OrganisationSettingsData }) {
  return (
    <div class="stack settings-form">
      <Rename name={props.data.account.name} />
      <Delete data={props.data} />
    </div>
  );
}

function Rename(props: { name: string }) {
  const navigate = useNavigate();
  const { verdict, check } = createNameCheck('account');
  const { busy, at, submit } = createForm<'new_name'>({
    check: ({ new_name }) =>
      new_name.trim() && new_name.trim() !== props.name
        ? undefined
        : { at: 'new_name', text: 'Enter another name.' },
    send: async ({ new_name }) => {
      const name = new_name.trim();
      await change(
        'POST',
        `/api/v1/orgs/${encodeURIComponent(props.name)}/rename`,
        { new_name: name },
        { forget: [] },
      );
      toast(`${props.name} is called ${name} now.`);
      // Its name is in the address of everything that it owns.
      forgetOnLeaving();
      navigate(`/org${accountAddress(name)}/settings/danger`, { replace: true });
    },
    explain: (error) => ({ at: 'new_name', text: error.message }),
  });
  return (
    <section class="sheet">
      <header>
        <h2>Another name</h2>
      </header>
      <form
        class="form panel"
        onSubmit={submit}
        onInput={(event) =>
          check((event.target as HTMLInputElement).value.trim(), { account: props.name })
        }
        novalidate
      >
        <p>
          All its repositories get new addresses. The old ones lead to the new ones, for the web and
          for Git, until somebody else takes the name.
        </p>
        <FormError text={at('form')} />
        <NameField
          name="new_name"
          label="New name"
          autocomplete={'off' as 'username'}
          value={props.name}
          error={at('new_name') ?? verdict()?.problem ?? undefined}
        />
        <SendButton quiet busy={busy()}>
          Rename
        </SendButton>
      </form>
    </section>
  );
}

function Delete(props: { data: OrganisationSettingsData }) {
  const navigate = useNavigate();
  const [asking, setAsking] = createSignal(false);
  const name = () => props.data.account.name;
  const deleted = () => props.data.deleted_repositories;
  const settings = () => `/org${accountAddress(name())}/settings`;
  const remove = async () => {
    await change('DELETE', `/api/v1/orgs${accountAddress(name())}`, undefined, {
      forget: [],
    });
    toast(`${name()} was deleted.`);
    forgetOnLeaving();
    navigate('/');
  };
  return (
    <section class="sheet">
      <header>
        <h2>Delete this organisation</h2>
      </header>
      <div class="form panel">
        <Show
          when={props.data.repositories > 0}
          fallback={
            <>
              <p>
                Its page and its memberships go, and nobody can work in it any more. An
                administrator of this server can bring it back for a while.
              </p>
              <button class="button quiet" type="button" onClick={() => setAsking(true)}>
                Delete {name()}
              </button>
            </>
          }
        >
          <p>
            This is not possible yet: it owns{' '}
            {counted(props.data.repositories, 'repository', 'repositories')}
            <Show when={deleted() > 0}>
              , of which {number(deleted())} {deleted() === 1 ? 'is' : 'are'} deleted but can still
              come back
            </Show>
            . Nothing is deleted along with an organisation, so transfer or delete each repository
            first.
          </p>
          <p class="choices">
            <a href={accountAddress(name())}>See the repositories</a>
            <Show when={deleted() > 0}>
              <a href={`${settings()}/deleted`}>See the deleted ones</a>
            </Show>
          </p>
        </Show>
      </div>
      <Show when={asking()}>
        <ConfirmByName
          title={`Delete ${name()}`}
          name={name()}
          action="Delete this organisation"
          onClose={() => setAsking(false)}
          act={remove}
        >
          <p>Its members lose their access at once. It has no repositories, so none are lost.</p>
        </ConfirmByName>
      </Show>
    </section>
  );
}
