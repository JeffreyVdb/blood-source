import { useNavigate } from '@solidjs/router';
import { createSignal, Show } from 'solid-js';
import * as t from '#texts/organisation-settings';
import * as settingsTexts from '#texts/settings';
import { change, forgetOnLeaving } from '../../api/page';
import type { OrganisationSettingsData } from '../../api/shapes-people';
import { accountAddress } from '../../app/addresses';
import { createNameCheck } from '../../app/check-name';
import { createForm } from '../../app/form';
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
        : { at: 'new_name', text: settingsTexts.enterAnotherName },
    send: async ({ new_name }) => {
      const name = new_name.trim();
      await change(
        'POST',
        `/api/v1/orgs/${encodeURIComponent(props.name)}/rename`,
        { new_name: name },
        { forget: [] },
      );
      toast(t.isCalled({ name: props.name, new: name }));
      // Its name is in the address of everything that it owns.
      forgetOnLeaving();
      navigate(`/org${accountAddress(name)}/settings/danger`, { replace: true });
    },
    explain: (error) => ({ at: 'new_name', text: error.message }),
  });
  return (
    <section class="sheet">
      <header>
        <h2>{t.anotherName}</h2>
      </header>
      <form
        class="form panel"
        onSubmit={submit}
        onInput={(event) =>
          check((event.target as HTMLInputElement).value.trim(), { account: props.name })
        }
        novalidate
      >
        <p>{t.anotherNameHint}</p>
        <FormError text={at('form')} />
        <NameField
          name="new_name"
          label={settingsTexts.newName}
          autocomplete={'off' as 'username'}
          value={props.name}
          error={at('new_name') ?? verdict()?.problem ?? undefined}
        />
        <SendButton quiet busy={busy()}>
          {settingsTexts.rename}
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
    toast(t.wasDeleted({ name: name() }));
    forgetOnLeaving();
    navigate('/');
  };
  return (
    <section class="sheet">
      <header>
        <h2>{t.deleteThis}</h2>
      </header>
      <div class="form panel">
        <Show
          when={props.data.repositories > 0}
          fallback={
            <>
              <p>{t.deleteHint}</p>
              <button class="button quiet" type="button" onClick={() => setAsking(true)}>
                {t.deleteName({ name: name() })}
              </button>
            </>
          }
        >
          <p>
            {t.deleteOwns({ count: props.data.repositories })}{' '}
            <Show when={deleted() > 0}>{t.deleteOfThem({ count: deleted() })} </Show>
            {t.deleteFirst}
          </p>
          <p class="choices">
            <a href={accountAddress(name())}>{t.deleteSee}</a>
            <Show when={deleted() > 0}>
              <a href={`${settings()}/deleted`}>{t.deleteSeeDeleted}</a>
            </Show>
          </p>
        </Show>
      </div>
      <Show when={asking()}>
        <ConfirmByName
          title={t.deleteName({ name: name() })}
          name={name()}
          action={t.deleteThis}
          onClose={() => setAsking(false)}
          act={remove}
        >
          <p>{t.deleteLast}</p>
        </ConfirmByName>
      </Show>
    </section>
  );
}
