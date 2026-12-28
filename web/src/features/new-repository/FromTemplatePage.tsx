import { useNavigate } from '@solidjs/router';
import { createSignal, Show } from 'solid-js';
import * as common from '#texts/common';
import * as fields from '#texts/fields';
import * as t from '#texts/from-template';
import * as made from '#texts/new-repository';
import { badText, isAboutName, type ApiError } from '../../api/client';
import { change } from '../../api/page';
import type { FromTemplateData } from '../../api/shapes-people';
import { repoAddress } from '../../app/addresses';
import { Answered } from '../../app/Answered';
import { createNameCheck } from '../../app/check-name';
import { createForm, type Wrong } from '../../app/form';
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
import { repoApi } from '../repository-settings/api';
import { Tick } from '../repository-settings/Tick';
import './new.css';

/** `/{owner}/{repo}/generate`: a new repository with what is in this one. */
export default function FromTemplatePage() {
  const page = usePage<FromTemplateData>();
  return (
    <Answered page={page()} waiting={<TextShape title={common.newRepository} />}>
      {(data) => (
        <Page title={common.newRepository}>
          <p class="lead prose">
            {t.about({
              template: () => (
                <a href={repoAddress(data().repo)}>
                  {data().repo.owner}/{data().repo.name}
                </a>
              ),
            })}
          </p>
          <Make data={data()} />
        </Page>
      )}
    </Answered>
  );
}

const PARTS = ['files', 'labels', 'webhooks', 'rules'] as const;
type Field = 'owner' | 'name' | 'description' | 'visibility' | (typeof PARTS)[number];

const explain = (error: ApiError): Wrong<Field> => ({
  at: isAboutName(error)
    ? 'name'
    : badText(error) === 'description'
      ? 'description'
      : error.code === 'fork-stays-private'
        ? 'visibility'
        : 'form',
  text: error.message,
});

function Make(props: { data: FromTemplateData }) {
  const navigate = useNavigate();
  const { verdict, check } = createNameCheck('repository');
  const [owner, setOwner] = createSignal(() => props.data.owner);
  const isMine = () => owner() === props.data.owners[0]?.name;

  const { busy, at, submit } = createForm<Field>({
    check: (values) => {
      if (!values.name.trim()) return { at: 'name', text: fields.enterName };
      return PARTS.some((part) => values[part] === 'on')
        ? undefined
        : { at: 'form', text: t.chooseSomething };
    },
    send: async (values) => {
      const { name } = await change(
        'POST',
        `${repoApi(props.data.repo)}/generate`,
        {
          owner: values.owner,
          name: values.name.trim(),
          description: values.description.trim(),
          private: values.visibility !== 'public',
          git_content: values.files === 'on',
          labels: values.labels === 'on',
          webhooks: values.webhooks === 'on',
          protected_branch: values.rules === 'on',
        },
        { forget: [''], read: (json) => json as { name: string } },
      );
      navigate(repoAddress({ owner: values.owner, name }));
    },
    explain,
  });

  const onInput = (event: InputEvent) => {
    const changed = (event.target as HTMLInputElement).name;
    if (changed !== 'name' && changed !== 'owner') return;
    const values = new FormData(event.currentTarget as HTMLFormElement);
    setOwner(String(values.get('owner')));
    check(String(values.get('name')).trim(), { owner: owner() });
  };
  const nameHint = () => {
    const now = verdict();
    return now && !now.problem ? made.willBe({ address: `${owner()}/${now.name}` }) : made.nameHint;
  };

  return (
    <form class="form new" onSubmit={submit} onInput={onInput} novalidate>
      <FormError text={at('form')} />
      <SelectField
        name="owner"
        label={made.owner}
        hint={made.ownerHint}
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
        hint={made.descriptionHint}
        error={at('description')}
      />
      <Show when={!props.data.only_private} fallback={<p class="muted prose">{t.onlyPrivate}</p>}>
        <Choices
          name="visibility"
          label={fields.whoCanSee}
          value="private"
          error={at('visibility')}
          options={[
            {
              value: 'private',
              words: made.asPrivate,
              hint: isMine() ? made.privateHint : made.privateHintOrganisation({ owner: owner() }),
            },
            { value: 'public', words: made.asPublic, hint: made.publicHint },
          ]}
        />
      </Show>
      <fieldset class="new-parts">
        <legend>{t.whatToCopy}</legend>
        <Show when={props.data.may.files}>
          <Tick name="files" on words={t.files} hint={t.filesHint} />
        </Show>
        <Show when={props.data.may.labels}>
          <Tick name="labels" on={!props.data.may.files} words={t.labels} />
        </Show>
        <Show when={props.data.may.administered}>
          <Tick name="rules" on={false} words={t.rules} hint={t.rulesHint} />
          <Tick name="webhooks" on={false} words={t.webhooks} hint={t.webhooksHint} />
        </Show>
        <p class="muted prose">{t.never}</p>
      </fieldset>
      <SendButton busy={busy()}>{made.create}</SendButton>
    </form>
  );
}
