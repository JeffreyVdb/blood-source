import { useNavigate } from '@solidjs/router';
import { createSignal, Show, untrack } from 'solid-js';
import * as t from '#texts/mirrors';
import * as settings from '#texts/settings';
import type { Repo } from '../../api/shapes';
import type { Mirror } from '../../api/shapes-mirrors';
import { FormError, SelectField, SendButton, TextField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Tick } from '../repository-settings/Tick';
import { createSettingsForm } from '../settings/form';
import { intervals, USUAL } from './intervals';
import {
  addMirror,
  changeMirror,
  changesOf,
  mirrorAddress,
  newMirror,
  wrongAt,
  type Field,
  type Values,
} from './place';
import { Where } from './Where';

/** Everything about a mirror. Without `mirror` it adds one that the repository is pushed to, and goes there. */
export function MirrorForm(props: { repo: Repo; mirror?: Mirror }) {
  const navigate = useNavigate();
  const before = untrack(() => props.mirror);
  const isPush = before?.direction !== 'pull';
  const [address, setAddress] = createSignal(before?.address ?? '');
  const [branches, setBranches] = createSignal(before?.branch_filter ?? '');
  let form: HTMLFormElement | undefined;
  let made = 0;

  const { busy, at, submit, keep } = createSettingsForm<Field>({
    check: (values) =>
      values['mirror-address'].trim() ? undefined : { at: 'mirror-address', text: t.enterAddress },
    send: async (values) => {
      const { repo, mirror } = props;
      if (mirror) await changeMirror(repo, 'PATCH', `/${mirror.id}`, changesOf(mirror, values));
      else made = await addMirror(repo, newMirror(values));
      // What is secret is with the server now, and no longer here.
      for (const field of form?.querySelectorAll<HTMLInputElement>('.mirror-secret input') ?? [])
        if (field.type === 'checkbox') field.checked = false;
        else field.value = '';
    },
    explain: wrongAt,
    saved: before ? t.saved : t.added,
    ...(before
      ? {}
      : { leaves: () => navigate(mirrorAddress(props.repo, { id: made, direction: 'push' })) }),
  });

  const watch = () => {
    if (!form) return;
    const values = Object.fromEntries(new FormData(form)) as Values;
    setAddress(values['mirror-address'] ?? '');
    setBranches(values['mirror-branches'] ?? '');
  };

  return (
    <form
      class="form"
      ref={(element) => {
        form = element;
        keep(element);
      }}
      onSubmit={submit}
      onInput={watch}
      novalidate
    >
      <FormError text={at('form')} />
      <Where
        address={address()}
        at={at}
        mirror={props.mirror}
        label={isPush ? t.pushAddress : t.pullAddress}
      />
      <Show when={isPush}>
        <TextField
          name="mirror-branches"
          label={t.branches}
          hint={t.branchesHint}
          exact
          value={before?.branch_filter}
          error={at('mirror-branches')}
        />
        <Tick
          name="mirror-on-push"
          on={before?.on_push ?? true}
          words={t.onPush}
          hint={t.onPushHint}
        />
      </Show>
      <Show when={!before?.is_once}>
        <SelectField
          name="mirror-interval"
          label={t.interval}
          hint={isPush ? t.intervalPushHint : t.intervalPullHint}
          value={before?.interval ?? USUAL}
          options={intervals(before?.interval ?? USUAL)}
          error={at('mirror-interval')}
        />
      </Show>
      <Show when={before && !isPush && !before.is_once}>
        <Tick name="mirror-prune" on={before?.prune ?? true} words={t.prune} hint={t.pruneHint} />
      </Show>
      <Show when={isPush}>
        <div role="status">
          <p class="notice wait">
            <Icon name="issue" />
            <span>{branches().trim() ? t.replacesSome : t.replacesAll}</span>
          </p>
        </div>
      </Show>
      <SendButton busy={busy()}>{before ? settings.save : t.addThis}</SendButton>
    </form>
  );
}
