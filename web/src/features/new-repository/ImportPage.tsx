import { useNavigate } from '@solidjs/router';
import { createSignal, Show } from 'solid-js';
import * as fields from '#texts/fields';
import * as t from '#texts/import-repository';
import * as made from '#texts/new-repository';
import { badText, isAboutName, type ApiError } from '../../api/client';
import { change } from '../../api/page';
import type { ImportRepositoryData } from '../../api/shapes-mirrors';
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
import { intervals, USUAL } from '../mirrors/intervals';
import { mirrorsAddress, nameFrom, waysIn, wrongAt, type Field } from '../mirrors/place';
import { Where } from '../mirrors/Where';
import { NotOffered } from '../settings/parts';
import './new.css';

/** `/repo/migrate`, also with `?owner=`: a repository with what is at an address. */
export default function ImportPage() {
  const page = usePage<ImportRepositoryData>();
  return (
    <Answered page={page()} waiting={<TextShape title={t.title} />}>
      {(data) => (
        <Page title={t.title}>
          <Show when={data().on} fallback={<Off />}>
            <p class="prose">{t.about}</p>
            <Bring data={data()} />
          </Show>
        </Page>
      )}
    </Answered>
  );
}

function Off() {
  return (
    <>
      <NotOffered>{t.off}</NotOffered>
      <p>
        <a class="button" href="/repo/create">
          {t.newInstead}
        </a>
      </p>
    </>
  );
}

type Own = 'owner' | 'name' | 'description' | 'visibility' | 'how';

const explain = (error: ApiError): Wrong<Own | Field> =>
  wrongAt(error) ?? {
    at: isAboutName(error) ? 'name' : badText(error) === 'description' ? 'description' : 'form',
    text: error.message,
  };

function Bring(props: { data: ImportRepositoryData }) {
  const navigate = useNavigate();
  const { verdict, check } = createNameCheck('repository');
  const [address, setAddress] = createSignal('');
  const [how, setHow] = createSignal('once');
  const [owner, setOwner] = createSignal(() => props.data.owner);
  /** The name follows the address until somebody types one. */
  let isNamed = false;
  const isMine = (name: string) => name === props.data.owners[0]?.name;

  const { busy, at, submit } = createForm<Own | Field>({
    check: (values) => {
      if (!values['mirror-address'].trim()) return { at: 'mirror-address', text: t.enterAddress };
      return values.name.trim() ? undefined : { at: 'name', text: fields.enterName };
    },
    send: async (values) => {
      const from = values['mirror-address'].trim();
      const isMirror = values.how === 'mirror';
      const repo = await change(
        'POST',
        '/api/v1/repos/migrate',
        {
          clone_addr: from,
          repo_owner: values.owner,
          repo_name: values.name.trim(),
          description: values.description.trim(),
          private: values.visibility === 'private',
          mirror: isMirror,
          ...(isMirror && { mirror_interval: values['mirror-interval'] }),
          ...(waysIn(from) !== 'key' && {
            auth_username: values['mirror-login'].trim(),
            auth_password: values['mirror-secret'],
          }),
        },
        { forget: [''], read: (json) => ({ owner: values.owner, ...(json as { name: string }) }) },
      );
      const there = { owner: values.owner, name: repo.name };
      // With a key somebody has to do something first, and there it says what.
      navigate(waysIn(from) === 'key' ? `${mirrorsAddress(there)}/pull` : repoAddress(there));
    },
    explain,
  });

  const onInput = (event: InputEvent) => {
    const form = event.currentTarget as HTMLFormElement;
    const changed = (event.target as HTMLInputElement).name;
    const name = form.elements.namedItem('name') as HTMLInputElement;
    if (changed === 'how') setHow(String(new FormData(form).get('how')));
    if (changed === 'name') isNamed = name.value !== '';
    if (changed === 'owner') setOwner(String(new FormData(form).get('owner')));
    if (changed === 'mirror-address') {
      const now = (event.target as HTMLInputElement).value;
      setAddress(now);
      if (isNamed) return;
      name.value = nameFrom(now);
    }
    if (['name', 'owner', 'mirror-address'].includes(changed))
      check(name.value.trim(), { owner: owner() });
  };
  const nameHint = () => {
    const now = verdict();
    return now && !now.problem ? made.willBe({ address: `${owner()}/${now.name}` }) : made.nameHint;
  };

  return (
    <form class="form new" onSubmit={submit} onInput={onInput} novalidate>
      <FormError text={at('form')} />
      <Where address={address()} at={at} label={t.address} />
      <Choices
        name="how"
        label={t.how}
        value="once"
        options={[
          { value: 'once', words: t.once, hint: t.onceHint },
          { value: 'mirror', words: t.mirror, hint: t.mirrorHint },
        ]}
      />
      <Show when={how() === 'mirror'}>
        <SelectField
          name="mirror-interval"
          label={t.interval}
          value={USUAL}
          options={intervals(USUAL)}
          error={at('mirror-interval')}
        />
      </Show>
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
        autocomplete="off"
        hint={nameHint()}
        error={at('name') ?? verdict()?.problem ?? undefined}
      />
      <TextField
        name="description"
        label={fields.description}
        hint={made.descriptionHint}
        error={at('description')}
      />
      <Choices
        name="visibility"
        label={fields.whoCanSee}
        hint={t.visibilityHint}
        value="private"
        options={[
          {
            value: 'private',
            words: made.asPrivate,
            hint: isMine(owner())
              ? made.privateHint
              : made.privateHintOrganisation({ owner: owner() }),
          },
          { value: 'public', words: made.asPublic, hint: made.publicHint },
        ]}
      />
      <SendButton busy={busy()}>{t.bring}</SendButton>
    </form>
  );
}
