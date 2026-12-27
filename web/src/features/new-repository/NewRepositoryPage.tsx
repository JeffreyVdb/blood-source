import { useNavigate } from '@solidjs/router';
import { createSignal } from 'solid-js';
import { isAboutName } from '../../api/client';
import { change } from '../../api/page';
import type { NewRepositoryData } from '../../api/shapes-people';
import { accountAddress, repoAddress } from '../../app/addresses';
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
import './new.css';

/** `/repo/create`, also with `?owner=`. */
export default function NewRepositoryPage() {
  const page = usePage<NewRepositoryData>();
  return (
    <Answered page={page()} waiting={<TextShape title="New repository" />}>
      {(data) => (
        <Page title="New repository">
          <Make data={data()} />
        </Page>
      )}
    </Answered>
  );
}

type Field = 'owner' | 'name' | 'description' | 'visibility' | 'branch' | 'readme' | 'format';

function Make(props: { data: NewRepositoryData }) {
  const navigate = useNavigate();
  const { verdict, check } = createNameCheck('repository');
  const [owner, setOwner] = createSignal(() => props.data.owner);
  const isMine = (name: string) => name === props.data.owners[0]?.name;

  const { busy, at, submit } = createForm<Field>({
    check: ({ name }) => (name.trim() ? undefined : { at: 'name', text: 'Enter a name.' }),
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
          forget: ['/', '/explore', accountAddress(values.owner)],
          read: (json) => json as { name: string },
        },
      );
      navigate(repoAddress({ owner: values.owner, name: made.name }));
    },
    explain: (error) => ({
      at: error.code === 'bad-branch-name' ? 'branch' : isAboutName(error) ? 'name' : 'form',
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
    return now && !now.problem ? `It will be ${owner()}/${now.name}.` : 'Short and easy to type.';
  };

  return (
    <form class="form new" onSubmit={submit} onInput={onInput} novalidate>
      <FormError text={at('form')} />
      <SelectField
        name="owner"
        label="Owner"
        hint="You, or an organisation in which you may create repositories."
        value={props.data.owner}
        options={props.data.owners.map((one) => ({ value: one.name, words: one.name }))}
      />
      <NameField
        name="name"
        label="Name"
        autocomplete={'off' as 'username'}
        hint={nameHint()}
        error={at('name') ?? verdict()?.problem ?? undefined}
      />
      <TextField
        name="description"
        label="Description"
        hint="Optional. What it is, in a sentence."
        error={at('description')}
      />
      <Choices
        name="visibility"
        label="Who can see it"
        value="private"
        options={[
          {
            value: 'private',
            words: 'Private',
            hint: isMine(owner())
              ? 'Only you, those you add as collaborators, and the administrators of this server.'
              : `Only the members of ${owner()}, collaborators, and the administrators of this server.`,
          },
          {
            value: 'public',
            words: 'Public',
            hint: 'Everybody who can reach this server can read and clone it, also without an account.',
          },
        ]}
      />
      <label class="check">
        <input type="checkbox" name="readme" />
        Begin with a README, so that it can be cloned at once
      </label>
      <details class="more">
        <summary>More options</summary>
        <div class="form">
          <NameField
            name="branch"
            label="Default branch"
            autocomplete={'off' as 'username'}
            value="main"
            hint="What people see first, and what they clone."
            error={at('branch')}
          />
          <Choices
            name="format"
            label="Object format"
            value="sha1"
            hint="It decides how commits are named, and can't be changed later. A repository without commits takes the format of the first push."
            options={[
              {
                value: 'sha1',
                words: 'SHA-1',
                hint: 'Works with every version of Git and every tool.',
              },
              {
                value: 'sha256',
                words: 'SHA-256',
                hint: 'A stronger hash with longer commit ids. Needs Git 2.29 or later, and many tools and other forges do not support it.',
              },
            ]}
          />
        </div>
      </details>
      <SendButton busy={busy()}>Create repository</SendButton>
    </form>
  );
}
