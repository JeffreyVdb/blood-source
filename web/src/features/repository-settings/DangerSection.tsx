import { useNavigate } from '@solidjs/router';
import { createSignal, Show } from 'solid-js';
import * as t from '#texts/repository-settings';
import * as fields from '#texts/fields';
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
    toast(t.isPublicNow);
  };
  return (
    <Part title={fields.whoCanSee} about={isPrivate() ? t.visibilityPrivate : t.visibilityPublic}>
      <Show when={!props.repo.archived} fallback={<NotOffered>{t.unarchiveFirst}</NotOffered>}>
        <Show
          when={!isPrivate() || isOwner(props.repo)}
          fallback={<NotOffered>{t.onlyOwnerPublishes}</NotOffered>}
        >
          <button class="button quiet" type="button" onClick={() => setAsking(true)}>
            {isPrivate() ? t.makePublic : t.makePrivate}
          </button>
        </Show>
      </Show>
      <Show when={asking()}>
        <Show
          when={isPrivate()}
          fallback={
            <Confirm
              title={t.makePrivateTitle}
              action={t.makePrivate}
              act={() => changeRepo(props.repo, { private: true })}
              done={t.isPrivateNow}
              onClose={() => setAsking(false)}
            >
              <p>{t.makePrivateAbout}</p>
              <p>{t.makePrivateCloned}</p>
            </Confirm>
          }
        >
          <ConfirmByName
            title={t.makePublicTitle}
            name={`${props.repo.owner}/${props.repo.name}`}
            action={t.makePublic}
            act={publish}
            onClose={() => setAsking(false)}
          >
            <p>{t.makePublicAbout}</p>
            <p>{t.makePublicCloned}</p>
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
      value ? t.isArchivedNow : t.isUnarchivedNow,
    );
  };
  return (
    <Part title={t.archive} about={archived() ? t.archivedAbout : t.archiveAbout}>
      <FormError text={act.error()} />
      <Show
        when={isOwner(props.repo)}
        fallback={
          <NotOffered>{archived() ? t.onlyOwnerUnarchives : t.onlyOwnerArchives}</NotOffered>
        }
      >
        <ActButton busy={act.busy('archive')} onClick={() => void set(!archived())}>
          {archived() ? t.unarchiveIt : t.archiveIt}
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
    check: ({ receiver }) => (receiver ? undefined : { at: 'receiver', text: t.chooseReceiver }),
    // The question comes in a dialog, which does the work.
    send: ({ receiver }) => Promise.resolve(void setTo(receiver)),
    explain: belongsTo('receiver'),
  });
  const transfer = async (receiver: string) => {
    const { name } = repo();
    await change('POST', `${repoApi(repo())}/transfer`, { new_owner: receiver }, { forget: [] });
    setTo(undefined);
    toast(t.transferred({ name: receiver }));
    forgetOnLeaving();
    navigate(repoAddress({ owner: receiver, name }));
  };
  return (
    <Part title={t.transfer} about={t.transferAbout}>
      <Show when={isOwner(repo())} fallback={<NotOffered>{t.onlyOwnerTransfers}</NotOffered>}>
        <Show
          when={props.data.receivers.length > 0}
          fallback={<NotOffered>{t.nobodyToTransfer}</NotOffered>}
        >
          <form class="line-form" ref={keep} onSubmit={submit} novalidate>
            <FormError text={at('form')} />
            <SelectField
              name="receiver"
              label={t.newOwner}
              error={at('receiver')}
              options={[
                { value: '', words: t.chooseOne },
                ...props.data.receivers.map(({ name, organisation }) => ({
                  value: name,
                  words: organisation ? name : t.nameOfYou({ name }),
                })),
              ]}
            />
            <SendButton busy={busy()} quiet>
              {t.transferIt}
            </SendButton>
          </form>
        </Show>
      </Show>
      <Show when={to()} keyed>
        {(receiver) => (
          <ConfirmByName
            title={t.transferTitle({ name: receiver })}
            name={`${repo().owner}/${repo().name}`}
            action={t.transferIt}
            act={() => transfer(receiver)}
            onClose={() => setTo(undefined)}
          >
            <p>{t.transferQuestionAbout({ name: receiver })}</p>
            <p>{t.transferWhatStays}</p>
            <p>{t.transferWhatEnds}</p>
            <p>{t.transferBack}</p>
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
    toast(t.deleted);
    forgetOnLeaving();
    navigate(accountAddress(owner));
  };
  return (
    <Part title={t.deletion} about={t.deleteAbout}>
      <Show when={isOwner(props.repo)} fallback={<NotOffered>{t.onlyOwnerDeletes}</NotOffered>}>
        <button class="button quiet" type="button" onClick={() => setAsking(true)}>
          {t.deleteIt}
        </button>
        <p class="muted">
          {t.deletedAreIn({ link: (words) => <a href="/user/settings/deleted">{words}</a> })}
        </p>
      </Show>
      <Show when={asking()}>
        <ConfirmByName
          title={t.deleteTitle}
          name={full()}
          action={t.deleteIt}
          act={remove}
          onClose={() => setAsking(false)}
        >
          <p>{t.deleteQuestionAbout}</p>
        </ConfirmByName>
      </Show>
    </Part>
  );
}
