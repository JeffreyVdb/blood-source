import { useNavigate } from '@solidjs/router';
import { createSignal, Show } from 'solid-js';
import { change, forgetOnLeaving } from '../../api/page';
import type { Repo } from '../../api/shapes';
import type { DangerData } from '../../api/shapes-settings';
import { accountAddress, repoAddress } from '../../app/addresses';
import { ConfirmByName } from '../../design/ConfirmByName';
import { FormError, SelectField, SendButton } from '../../design/Field';
import { toast } from '../../design/toast';
import { createAct } from '../settings/act';
import { createSettingsForm } from '../settings/form';
import { ActButton, Confirm, NotOffered, Part } from '../settings/parts';
import { belongsTo } from '../settings/words';
import { changeRepo, isOwner, repoApi } from './api';

export default function DangerSection(props: { data: DangerData }) {
  return (
    <>
      <Visibility repo={props.data.repo} />
      <Archive repo={props.data.repo} />
      <Transfer data={props.data} />
      <Delete repo={props.data.repo} />
    </>
  );
}

function Visibility(props: { repo: Repo }) {
  const [asking, setAsking] = createSignal(false);
  const isPrivate = () => props.repo.private;
  const publish = async () => {
    await changeRepo(props.repo, { private: false });
    setAsking(false);
    toast('The repository is public now.');
  };
  return (
    <Part
      title="Who can see it"
      about={
        isPrivate()
          ? 'It is private. Only its owner, its collaborators and the administrators of the server see it.'
          : 'It is public. Everybody who reaches this server can read and clone it, without signing in.'
      }
    >
      <Show
        when={!props.repo.archived}
        fallback={<NotOffered>Unarchive it first to change who can see it.</NotOffered>}
      >
        <Show
          when={!isPrivate() || isOwner(props.repo)}
          fallback={<NotOffered>Only an owner of the repository can make it public.</NotOffered>}
        >
          <button class="button quiet" type="button" onClick={() => setAsking(true)}>
            {isPrivate() ? 'Make it public' : 'Make it private'}
          </button>
        </Show>
      </Show>
      <Show when={asking()}>
        <Show
          when={isPrivate()}
          fallback={
            <Confirm
              title="Make this repository private?"
              action="Make it private"
              act={() => changeRepo(props.repo, { private: true })}
              done="The repository is private now."
              onClose={() => setAsking(false)}
            >
              <p>
                From then on, only its owner, its collaborators and the administrators of the server
                can read it. For everybody else it looks as if it did not exist.
              </p>
              <p>What people have cloned before stays with them.</p>
            </Confirm>
          }
        >
          <ConfirmByName
            title="Make this repository public?"
            name={`${props.repo.owner}/${props.repo.name}`}
            action="Make it public"
            act={publish}
            onClose={() => setAsking(false)}
          >
            <p>
              Everybody who reaches this server can then read all files, all branches and the whole
              history, also what was deleted in a later commit. Check it for passwords and keys.
            </p>
            <p>You can make it private again, but not take back what somebody has cloned.</p>
          </ConfirmByName>
        </Show>
      </Show>
    </Part>
  );
}

function Archive(props: { repo: Repo }) {
  const act = createAct();
  const archived = () => props.repo.archived;
  const set = (value: boolean) => {
    const { repo } = props;
    return act.run(
      'archive',
      () => changeRepo(repo, { archived: value }),
      value ? 'The repository is archived.' : 'The repository takes changes again.',
    );
  };
  return (
    <Part
      title="Archive"
      about={
        archived()
          ? 'It is archived: people can read and clone it, and nobody can push to it or change its settings.'
          : 'An archived repository can be read and cloned, but not pushed to or changed. You can take that back at any time.'
      }
    >
      <FormError text={act.error()} />
      <Show
        when={isOwner(props.repo)}
        fallback={
          <NotOffered>
            Only an owner of the repository can {archived() ? 'unarchive' : 'archive'} it.
          </NotOffered>
        }
      >
        <ActButton busy={act.busy('archive')} onClick={() => void set(!archived())}>
          {archived() ? 'Unarchive it' : 'Archive it'}
        </ActButton>
      </Show>
    </Part>
  );
}

function Transfer(props: { data: DangerData }) {
  const navigate = useNavigate();
  const [to, setTo] = createSignal<string>();
  const repo = () => props.data.repo;
  const { busy, at, submit, keep } = createSettingsForm<'receiver'>({
    check: ({ receiver }) =>
      receiver ? undefined : { at: 'receiver', text: 'Choose who gets the repository.' },
    // The question comes in a dialog, which does the work.
    send: ({ receiver }) => Promise.resolve(void setTo(receiver)),
    explain: belongsTo('receiver'),
  });
  const transfer = async (receiver: string) => {
    const { name } = repo();
    await change('POST', `${repoApi(repo())}/transfer`, { new_owner: receiver }, { forget: [] });
    setTo(undefined);
    toast(`The repository belongs to ${receiver} now.`);
    forgetOnLeaving();
    navigate(repoAddress({ owner: receiver, name }));
  };
  return (
    <Part
      title="Transfer"
      about="Gives the repository to an organisation where you can create repositories, or takes it to yourself. The old address goes on working."
    >
      <Show
        when={isOwner(repo())}
        fallback={<NotOffered>Only an owner of the repository can transfer it.</NotOffered>}
      >
        <Show
          when={props.data.receivers.length > 0}
          fallback={
            <NotOffered>
              There is nobody it could go to: you can’t create repositories in another organisation.
              Giving it to another person is not possible yet, because they would have to accept it.
            </NotOffered>
          }
        >
          <form class="line-form" ref={keep} onSubmit={submit} novalidate>
            <FormError text={at('form')} />
            <SelectField
              name="receiver"
              label="New owner"
              error={at('receiver')}
              options={[
                { value: '', words: 'Choose one' },
                ...props.data.receivers.map(({ name, organisation }) => ({
                  value: name,
                  words: organisation ? name : `${name} (you)`,
                })),
              ]}
            />
            <SendButton busy={busy()} quiet>
              Transfer it
            </SendButton>
          </form>
        </Show>
      </Show>
      <Show when={to()} keyed>
        {(receiver) => (
          <ConfirmByName
            title={`Transfer this repository to ${receiver}?`}
            name={`${repo().owner}/${repo().name}`}
            action="Transfer it"
            act={() => transfer(receiver)}
            onClose={() => setTo(undefined)}
          >
            <p>
              From then on, {receiver} decides about it. Collaborators keep their roles, and the old
              address leads to the new one.
            </p>
            <p>Taking it back needs somebody who may give it away there.</p>
          </ConfirmByName>
        )}
      </Show>
    </Part>
  );
}

function Delete(props: { repo: Repo }) {
  const navigate = useNavigate();
  const [asking, setAsking] = createSignal(false);
  const full = () => `${props.repo.owner}/${props.repo.name}`;
  const remove = async () => {
    const { owner } = props.repo;
    await change('DELETE', repoApi(props.repo), undefined, { forget: [] });
    setAsking(false);
    toast('The repository is deleted. You can restore it for 30 days.');
    forgetOnLeaving();
    navigate(accountAddress(owner));
  };
  return (
    <Part
      title="Delete"
      about="Takes the repository away for everybody. For 30 days it can be restored with everything that was in it. After that it is gone for good."
    >
      <Show
        when={isOwner(props.repo)}
        fallback={<NotOffered>Only an owner of the repository can delete it.</NotOffered>}
      >
        <button class="button quiet" type="button" onClick={() => setAsking(true)}>
          Delete this repository
        </button>
        <p class="muted">
          Deleted repositories are in <a href="/user/settings/deleted">your settings</a>, where you
          can restore them.
        </p>
      </Show>
      <Show when={asking()}>
        <ConfirmByName
          title="Delete this repository?"
          name={full()}
          action="Delete this repository"
          act={remove}
          onClose={() => setAsking(false)}
        >
          <p>
            Nobody can read it, clone it or push to it from then on. Within 30 days you can restore
            it from your settings, under “Deleted repositories”.
          </p>
        </ConfirmByName>
      </Show>
    </Part>
  );
}
