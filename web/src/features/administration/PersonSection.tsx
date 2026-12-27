import { useNavigate } from '@solidjs/router';
import { createSignal, For, Show } from 'solid-js';
import * as t from '#texts/administration';
import * as settings from '#texts/settings';
import * as fields from '#texts/fields';
import { BASE, change, forgetOnLeaving } from '../../api/page';
import type { Email, PersonData } from '../../api/shapes-settings';
import { accountAddress } from '../../app/addresses';
import { leaveTo } from '../../app/leave';
import { Avatar } from '../../design/Avatar';
import { ConfirmByName } from '../../design/ConfirmByName';
import { FormError, SendButton, TextField } from '../../design/Field';
import { Time } from '../../design/Time';
import { toast } from '../../design/toast';

import { createAct } from '../settings/act';
import { createSettingsForm } from '../settings/form';
import { ActButton, Confirm, EmailState, NotOffered, Part } from '../settings/parts';
import { belongsTo } from '../settings/words';
import { ADMIN, personAddress } from './parts';
import { Standing } from './PeopleSection';

const userApi = (name: string) => `/api/v1/admin/users/${encodeURIComponent(name)}`;

/** `/admin/people/{name}` */
export default function PersonSection(props: { data: PersonData }) {
  const person = () => props.data.person;
  return (
    <>
      <div class="person-head">
        <Avatar account={person().name} name={person().full_name} agent={person().agent} large />
        <div class="thing">
          <span class="thing-name">
            <a href={ADMIN}>{t.people}</a> / <strong>{person().name}</strong>
            <Standing person={person()} />
          </span>
          <Show when={person().full_name}>
            <span>
              <bdi>{person().full_name}</bdi>
            </span>
          </Show>
          <span class="muted">
            <Since data={props.data} />
          </span>
          <Show when={props.data.belongs_to}>
            {(owner) => (
              <span class="muted">
                {t.agentOf({ owner: () => <a href={personAddress(owner())}>{owner()}</a> })}
              </span>
            )}
          </Show>
        </div>
      </div>
      <Show when={props.data.agents.length > 0}>
        <Part title={settings.agents}>
          <ul class="choices">
            <For each={props.data.agents}>
              {(name) => (
                <li>
                  <a href={personAddress(name)}>{name}</a>
                </li>
              )}
            </For>
          </ul>
        </Part>
      </Show>
      <Show when={!person().agent}>
        <Emails data={props.data} />
        <Role data={props.data} />
      </Show>
      <Rename data={props.data} />
      <Disable data={props.data} />
      <Delete data={props.data} />
    </>
  );
}

/** How long somebody has had the account, and what is in it. */
function Since(props: { data: PersonData }) {
  const words = () => {
    const { person, repositories: count } = props.data;
    const time = () => <Time at={person.created_at} />;
    const page = (words: string) => <a href={accountAddress(person.name)}>{words}</a>;
    return count === 0
      ? t.sinceWithoutRepositories({ time, page })
      : t.sinceWithRepositories({ count, time, page });
  };
  return <>{words()}</>;
}

function Emails(props: { data: PersonData }) {
  const act = createAct();
  const confirm = (email: Email) => {
    const { name } = props.data.person;
    return act.run(
      `confirm ${email.id}`,
      () =>
        change(
          'PUT',
          `${BASE}/accounts/${encodeURIComponent(name)}/emails/${email.id}/confirmed`,
          undefined,
          { forget: [''] },
        ),
      settings.addressConfirmed({ address: email.address }),
    );
  };
  return (
    <Part title={settings.emailAddresses} about={t.emailsAbout}>
      <FormError text={act.error()} />
      <Show when={props.data.emails.length > 0} fallback={<p class="muted">{t.noAddress}</p>}>
        <ul class="sheet rows things">
          <For each={props.data.emails} keyed={(email) => email.id}>
            {(email) => (
              <li>
                <div class="thing">
                  <span class="thing-name">
                    <span>{email().address}</span>
                    <Show when={email().main}>
                      <span class="label">{settings.mainAddress}</span>
                    </Show>
                  </span>
                  <EmailState email={email()} />
                </div>
                <Show when={!email().confirmed_at}>
                  <ActButton
                    label={settings.confirmAddress({ address: email().address })}
                    busy={act.busy(`confirm ${email().id}`)}
                    onClick={() => void confirm(email())}
                  >
                    {settings.confirm}
                  </ActButton>
                </Show>
              </li>
            )}
          </For>
        </ul>
      </Show>
    </Part>
  );
}

/** Changes the account. A disabled one looks different to administrators everywhere. */
const changePerson = (name: string, body: object) =>
  change('PATCH', userApi(name), body, { forget: [''] });

function Role(props: { data: PersonData }) {
  const [asking, setAsking] = createSignal(false);
  const person = () => props.data.person;
  return (
    <Part
      title={t.administrator}
      about={person().admin ? t.administers({ name: person().name }) : t.administratorsAbout}
    >
      <Show
        when={!(props.data.me && person().admin)}
        fallback={<NotOffered>{t.takeAwayNotOwn}</NotOffered>}
      >
        <button class="button quiet" type="button" onClick={() => setAsking(true)}>
          {person().admin ? t.takeAway : t.makeAdministrator}
        </button>
      </Show>
      <Show when={asking()}>
        <Confirm
          title={person().admin ? t.takeAwayTitle : t.makeAdministratorTitle}
          action={person().admin ? t.takeItAway : t.makeAdministrator}
          act={() => changePerson(person().name, { admin: !person().admin })}
          done={
            person().admin
              ? t.noAdministratorNow({ name: person().name })
              : t.administratorNow({ name: person().name })
          }
          onClose={() => setAsking(false)}
        >
          <p>
            {person().admin
              ? t.takeAwayAbout({ name: () => <strong>{person().name}</strong> })
              : t.makeAdministratorAbout({ name: () => <strong>{person().name}</strong> })}
          </p>
        </Confirm>
      </Show>
    </Part>
  );
}

function Rename(props: { data: PersonData }) {
  const navigate = useNavigate();
  const { busy, at, submit, keep } = createSettingsForm<'new-username'>({
    check: (values) => {
      const name = values['new-username'].trim();
      if (!name) return { at: 'new-username', text: t.enterAccountName };
      if (name === props.data.person.name) return { at: 'new-username', text: t.sameAccountName };
      return undefined;
    },
    send: (values) =>
      change(
        'POST',
        `${userApi(props.data.person.name)}/rename`,
        { new_username: values['new-username'].trim() },
        { forget: [] },
      ),
    leaves: (values) => {
      const address = personAddress(values['new-username'].trim());
      // The name in the bar is one's own.
      if (props.data.me) return leaveTo(address);
      forgetOnLeaving();
      navigate(address, { replace: true });
      return undefined;
    },
    saved: t.renamed,
    explain: belongsTo('new-username'),
  });
  return (
    <Part title={fields.accountName} about={t.accountNameAbout}>
      <form class="line-form" ref={keep} onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <TextField
          name="new-username"
          label={fields.accountName}
          exact
          value={props.data.person.name}
          error={at('new-username')}
        />
        <SendButton busy={busy()} quiet>
          {settings.rename}
        </SendButton>
      </form>
    </Part>
  );
}

function Disable(props: { data: PersonData }) {
  const act = createAct();
  const [asking, setAsking] = createSignal(false);
  const person = () => props.data.person;
  const enable = () => {
    const { name } = person();
    return act.run('enable', () => changePerson(name, { active: true }), t.enabledNow({ name }));
  };
  return (
    <Part
      title={person().disabled ? t.enable : t.disable}
      about={person().disabled ? t.enableAbout : t.disableAbout}
    >
      <FormError text={act.error()} />
      <Show when={!props.data.me} fallback={<NotOffered>{t.ownAccount}</NotOffered>}>
        <Show
          when={person().disabled}
          fallback={
            <button class="button quiet" type="button" onClick={() => setAsking(true)}>
              {t.disableAccount}
            </button>
          }
        >
          <ActButton busy={act.busy('enable')} onClick={() => void enable()}>
            {t.enableAccount}
          </ActButton>
        </Show>
      </Show>
      <Show when={asking()}>
        <Confirm
          title={t.disableTitle}
          action={t.disableAccount}
          act={() => changePerson(person().name, { active: false })}
          done={t.disabledNow({ name: person().name })}
          onClose={() => setAsking(false)}
        >
          <p>
            {person().agent
              ? t.disableAgentAbout({ name: () => <strong>{person().name}</strong> })
              : t.disablePersonAbout({ name: () => <strong>{person().name}</strong> })}
          </p>
        </Confirm>
      </Show>
    </Part>
  );
}

function Delete(props: { data: PersonData }) {
  const navigate = useNavigate();
  const [asking, setAsking] = createSignal(false);
  const person = () => props.data.person;
  const remove = async () => {
    const { name } = person();
    await change('DELETE', userApi(name), undefined, { forget: [] });
    setAsking(false);
    toast(t.accountDeleted({ name }));
    forgetOnLeaving();
    navigate(ADMIN);
  };
  return (
    <Part title={t.deletion} about={t.deleteAbout}>
      <Show when={!props.data.me} fallback={<NotOffered>{t.ownAccount}</NotOffered>}>
        <Show
          when={props.data.repositories === 0}
          fallback={<NotOffered>{t.stillOwns({ count: props.data.repositories })}</NotOffered>}
        >
          <button class="button quiet" type="button" onClick={() => setAsking(true)}>
            {t.deleteAccount}
          </button>
        </Show>
      </Show>
      <Show when={asking()}>
        <ConfirmByName
          title={t.deleteTitle}
          name={person().name}
          action={t.deleteAccount}
          act={remove}
          onClose={() => setAsking(false)}
        >
          <p>{t.deleteQuestionAbout}</p>
        </ConfirmByName>
      </Show>
    </Part>
  );
}
