import { createSignal, For, Show } from 'solid-js';
import * as settings from '#texts/settings';
import * as t from '#texts/wiki-settings';
import { BASE, change } from '../../api/page';
import type { Repo } from '../../api/shapes';
import type { DeletedWiki, WikiSettingsData } from '../../api/shapes-wiki';
import { repoAddress } from '../../app/addresses';
import { FormError, SendButton, TextField } from '../../design/Field';
import { Time } from '../../design/Time';
import { createAct } from '../settings/act';
import { createSettingsForm } from '../settings/form';
import { ActButton, Confirm, NotOffered, Part } from '../settings/parts';
import { dayInWords } from '../settings/words';
import { changeRepo, partsAddress } from './api';
import { Tick } from './Tick';

const ours = (repo: Repo) => `${BASE}/repos${repoAddress(repo)}`;

/** Whether there is a wiki, where it is, who may write in it, and the way to be rid of it. */
export default function WikiSection(props: { data: WikiSettingsData }) {
  const now = () => props.data.wiki;
  return (
    <Show when={!props.data.repo.archived} fallback={<NotOffered>{t.archived}</NotOffered>}>
      <Rules data={props.data} />
      <Show when={now().branch}>
        <Remove repo={props.data.repo} />
      </Show>
      <Show when={now().deleted.length > 0}>
        <Part title={t.deletedOnes} about={now().branch ? t.deletedAbout : undefined}>
          <ul class="sheet rows things">
            <For each={now().deleted} keyed={(wiki) => wiki.id}>
              {(wiki) => <Row repo={props.data.repo} wiki={wiki()} />}
            </For>
          </ul>
        </Part>
      </Show>
    </Show>
  );
}

function Rules(props: { data: WikiSettingsData }) {
  const now = () => props.data.wiki;
  const [address, setAddress] = createSignal<string>();
  const here = () => now().on && !(address() ?? now().address).trim();
  const { busy, at, submit, keep } = createSettingsForm<'open' | 'address' | 'branch'>({
    send: ({ open, address, branch }) =>
      changeRepo(props.data.repo, {
        globally_editable_wiki: open === 'on',
        external_wiki: { external_wiki_url: address.trim() },
        // Without a wiki there is no branch to choose.
        ...(!address.trim() && branch?.trim() && branch.trim() !== now().branch
          ? { wiki_branch: branch.trim() }
          : {}),
      }),
    saved: t.saved,
    explain: (error) => {
      if (error.code === 'bad-wiki-address') return { at: 'address', text: error.message };
      if (error.code === 'default-branch-missing' || error.code === 'bad-branch-name')
        return { at: 'branch', text: error.message };
      return undefined;
    },
  });
  return (
    <Part
      title={t.rules}
      about={(now().on ? t.isOn : t.isOff)({
        link: (words) => <a href={partsAddress(props.data.repo)}>{words}</a>,
      })}
    >
      <form
        class="form"
        ref={keep}
        onSubmit={submit}
        onInput={(event) => {
          const field = event.target;
          if (field instanceof HTMLInputElement && field.name === 'address')
            setAddress(field.value);
        }}
        novalidate
      >
        <FormError text={at('form')} />
        <Tick name="open" on={now().open} words={t.open} hint={t.openHint} />
        <TextField
          name="address"
          type="url"
          label={t.address}
          hint={t.addressHint}
          value={now().address}
          exact
          error={at('address')}
        />
        <Show when={here() && now().branch}>
          {(branch) => (
            <TextField
              name="branch"
              label={t.branch}
              hint={t.branchHint}
              value={branch()}
              exact
              error={at('branch')}
            />
          )}
        </Show>
        <SendButton busy={busy()}>{settings.save}</SendButton>
      </form>
    </Part>
  );
}

function Remove(props: { repo: Repo }) {
  const [isAsked, setAsked] = createSignal(false);
  return (
    <Part title={t.remove} about={t.removeAbout}>
      <ActButton onClick={() => setAsked(true)}>{t.remove}</ActButton>
      <Show when={isAsked()}>
        <Confirm
          title={t.remove}
          action={t.remove}
          done={t.removed}
          act={() =>
            change('DELETE', `${ours(props.repo)}/wiki`, undefined, {
              forget: [repoAddress(props.repo)],
            })
          }
          onClose={() => setAsked(false)}
        >
          <p>{t.removeConfirm}</p>
        </Confirm>
      </Show>
    </Part>
  );
}

function Row(props: { repo: Repo; wiki: DeletedWiki }) {
  const act = createAct();
  const restore = () => {
    const { repo, wiki } = props;
    return act.run(
      'restore',
      () =>
        change('POST', `${ours(repo)}/deleted-wikis/${wiki.id}/undelete`, undefined, {
          forget: [repoAddress(repo)],
        }),
      t.restored,
    );
  };
  return (
    <li>
      <div class="thing">
        <span>{settings.deletedAt({ time: () => <Time at={props.wiki.deleted_at} /> })}</span>
        <span class="muted">
          {settings.goneAfter({ date: dayInWords(props.wiki.purge_after) })}
        </span>
        <FormError text={act.error()} />
      </div>
      <ActButton busy={act.busy('restore')} onClick={() => void restore()}>
        {settings.restore}
      </ActButton>
    </li>
  );
}
