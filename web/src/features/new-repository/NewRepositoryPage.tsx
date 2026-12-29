import { useNavigate } from '@solidjs/router';
import { createSignal, For, Show } from 'solid-js';
import * as common from '#texts/common';
import * as fields from '#texts/fields';
import * as large from '#texts/large-files';
import * as t from '#texts/new-repository';
import { badText, isAboutName } from '../../api/client';
import { change } from '../../api/page';
import type { NewRepositoryData } from '../../api/shapes-people';
import { repoAddress } from '../../app/addresses';
import { Answered } from '../../app/Answered';
import { createNameCheck } from '../../app/check-name';
import { createForm } from '../../app/form';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import {
  Choices,
  FormError,
  NameField,
  SelectField,
  SendButton,
  TextField,
} from '../../design/Field';
import { TextShape } from '../../design/Shape';
import { KINDS, setUpLargeFiles } from '../repository-settings/large-setup';
import { Changes } from '../repository-settings/LargeSetupForm';
import { toast } from '../../design/toast';
import '../repository-settings/large-files.css';
import './new.css';

/** `/repo/create`, also with `?owner=`. */
export default function NewRepositoryPage() {
  const page = usePage<NewRepositoryData>();
  return (
    <Answered page={page()} waiting={<TextShape title={common.newRepository} />}>
      {(data) => (
        <Page title={common.newRepository}>
          <p class="prose">
            {t.elsewhere({
              link: (words) => (
                <a href={`/repo/migrate?owner=${encodeURIComponent(data().owner)}`}>{words}</a>
              ),
            })}
          </p>
          <Make data={data()} />
        </Page>
      )}
    </Answered>
  );
}

/** Names, and so the same in every language. */
const SHA_1 = 'SHA-1';
const SHA_256 = 'SHA-256';

type Field =
  'owner' | 'name' | 'description' | 'visibility' | 'branch' | 'readme' | 'format' | 'large';
/** What is chosen when somebody asks for the setup: files that are large and never read as text. */
const USUAL = ['images', 'design', 'video', 'audio'];

const kindsIn = (values: Record<string, string>) =>
  KINDS.flatMap(({ name }) => (values[`large-${name}`] === 'on' ? [name] : []));

function Make(props: { data: NewRepositoryData }) {
  const navigate = useNavigate();
  const { verdict, check } = createNameCheck('repository');
  const [owner, setOwner] = createSignal(() => props.data.owner);
  const [wantsLarge, setWantsLarge] = createSignal(false);
  const isMine = (name: string) => name === props.data.owners[0]?.name;

  const { busy, at, submit } = createForm<Field>({
    check: (values) => {
      if (!values.name.trim()) return { at: 'name', text: fields.enterName };
      return values.large === 'on' && kindsIn(values).length === 0
        ? { at: 'large', text: large.chooseKind }
        : undefined;
    },
    send: async (values) => {
      const path = isMine(values.owner)
        ? '/api/v1/user/repos'
        : `/api/v1/orgs/${encodeURIComponent(values.owner)}/repos`;
      const made = await change(
        'POST',
        path,
        {
          name: values.name.trim(),
          description: values.description.trim(),
          private: values.visibility === 'private',
          default_branch: values.branch.trim() || 'main',
          auto_init: values.readme === 'on',
          object_format_name: values.format,
        },
        {
          forget: [''],
          read: (json) => json as { name: string },
        },
      );
      const repo = { owner: values.owner, name: made.name };
      if (values.large === 'on') {
        const wish = { kinds: kindsIn(values), patterns: [], leave_out: true, propose: false };
        try {
          await setUpLargeFiles(repo, wish);
        } catch {
          // The repository is there. The settings have the same form, and say what is wrong.
          toast(t.largeNotSetUp);
          navigate(`${repoAddress(repo)}/settings/large-files`);
          return;
        }
      }
      navigate(repoAddress(repo));
    },
    explain: (error) => ({
      at:
        error.code === 'bad-branch-name'
          ? 'branch'
          : isAboutName(error)
            ? 'name'
            : badText(error) === 'description'
              ? 'description'
              : 'form',
      text: error.message,
    }),
  });

  const onInput = (event: InputEvent) => {
    const form = event.currentTarget as HTMLFormElement;
    const changed = (event.target as HTMLInputElement).name;
    if (changed !== 'name' && changed !== 'owner') return;
    const values = new FormData(form);
    setOwner(String(values.get('owner')));
    check(String(values.get('name')).trim(), { owner: owner() });
  };
  const nameHint = () => {
    const now = verdict();
    return now && !now.problem ? t.willBe({ address: `${owner()}/${now.name}` }) : t.nameHint;
  };

  return (
    <form class="form new" onSubmit={submit} onInput={onInput} novalidate>
      <FormError text={at('form')} />
      <SelectField
        name="owner"
        label={t.owner}
        hint={t.ownerHint}
        value={props.data.owner}
        options={props.data.owners.map((one) => ({ value: one.name, words: one.name }))}
      />
      <NameField
        name="name"
        label={fields.name}
        autocomplete={'off' as 'username'}
        hint={nameHint()}
        error={at('name') ?? verdict()?.problem ?? undefined}
      />
      <TextField
        name="description"
        label={fields.description}
        hint={t.descriptionHint}
        error={at('description')}
      />
      <Choices
        name="visibility"
        label={fields.whoCanSee}
        value="private"
        options={[
          {
            value: 'private',
            words: t.asPrivate,
            hint: isMine(owner()) ? t.privateHint : t.privateHintOrganisation({ owner: owner() }),
          },
          {
            value: 'public',
            words: t.asPublic,
            hint: t.publicHint,
          },
        ]}
      />
      <label class="check">
        <input type="checkbox" name="readme" />
        {t.readme}
      </label>
      <div class="new-large">
        <label class="choice">
          <input
            type="checkbox"
            name="large"
            onChange={(event) => setWantsLarge(event.currentTarget.checked)}
          />
          <span>
            <strong>{t.large}</strong>
            <span class="hint">{t.largeHint}</span>
          </span>
        </label>
        <Show when={wantsLarge()}>
          <fieldset class="large-kinds" aria-describedby="large-note">
            <legend>{large.kinds}</legend>
            <For each={KINDS}>
              {({ name, words }) => (
                <label class="check">
                  <input
                    type="checkbox"
                    name={`large-${name}`}
                    defaultChecked={USUAL.includes(name)}
                  />
                  {words}
                </label>
              )}
            </For>
          </fieldset>
          <div class="note" id="large-note" role="alert">
            <Show when={at('large')}>{(words) => <p class="error">{words()}</p>}</Show>
          </div>
          <Changes />
        </Show>
      </div>
      <details class="more">
        <summary>{t.moreOptions}</summary>
        <div class="form">
          <NameField
            name="branch"
            label={t.branch}
            autocomplete={'off' as 'username'}
            value="main"
            hint={t.branchHint}
            error={at('branch')}
          />
          <Choices
            name="format"
            label={t.format}
            value="sha1"
            hint={t.formatHint}
            options={[
              {
                value: 'sha1',
                words: SHA_1,
                hint: t.sha1Hint,
              },
              {
                value: 'sha256',
                words: SHA_256,
                hint: t.sha256Hint,
              },
            ]}
          />
        </div>
      </details>
      <SendButton busy={busy()}>{t.create}</SendButton>
    </form>
  );
}
