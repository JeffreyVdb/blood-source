import { useNavigate } from '@solidjs/router';
import * as common from '#texts/common';
import * as fields from '#texts/fields';
import * as t from '#texts/new-organisation';
import { badText, isAboutName } from '../../api/client';
import { change } from '../../api/page';
import { accountAddress } from '../../app/addresses';
import { Answered } from '../../app/Answered';
import { createNameCheck } from '../../app/check-name';
import { createForm } from '../../app/form';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { Choices, FormError, NameField, SendButton, TextField } from '../../design/Field';
import { TextShape } from '../../design/Shape';
import { VISIBILITIES } from '../organisation-settings/visibility';
import '../new-repository/new.css';

/** `/org/create` */
export default function NewOrganisationPage() {
  const page = usePage<{ page: 'new-organisation' }>();
  return (
    <Answered page={page()} waiting={<TextShape title={common.newOrganisation} />}>
      {() => (
        <Page title={common.newOrganisation}>
          <p class="prose">{t.lead}</p>
          <Make />
        </Page>
      )}
    </Answered>
  );
}

type Field = 'name' | 'full_name' | 'description' | 'visibility';
/** The fields of what the server calls so. */
const TEXTS: Record<string, Field> = { 'full-name': 'full_name', description: 'description' };

function Make() {
  const navigate = useNavigate();
  const { verdict, check } = createNameCheck('account');
  const { busy, at, submit } = createForm<Field>({
    check: ({ name }) => (name.trim() ? undefined : { at: 'name', text: fields.enterName }),
    send: async ({ name, full_name, description, visibility }) => {
      const made = await change(
        'POST',
        '/api/v1/orgs',
        {
          username: name.trim(),
          full_name: full_name.trim(),
          description: description.trim(),
          visibility,
        },
        {
          forget: [''],
          read: (json) => json as { username: string },
        },
      );
      navigate(accountAddress(made.username));
    },
    explain: (error) => ({
      at: isAboutName(error) ? 'name' : (TEXTS[badText(error) ?? ''] ?? 'form'),
      text: error.message,
    }),
  });
  const nameHint = () => {
    const now = verdict();
    return now && !now.problem
      ? t.willBe({ address: `${window.location.host}/${now.name}` })
      : t.nameHint;
  };

  return (
    <form
      class="form new"
      onSubmit={submit}
      onInput={(event) => {
        const field = event.target as HTMLInputElement;
        if (field.name === 'name') check(field.value.trim());
      }}
      novalidate
    >
      <FormError text={at('form')} />
      <NameField
        name="name"
        label={fields.name}
        autocomplete={'off' as 'username'}
        hint={nameHint()}
        error={at('name') ?? verdict()?.problem ?? undefined}
      />
      <TextField
        name="full_name"
        label={fields.fullName}
        hint={t.fullNameHint}
        error={at('full_name')}
      />
      <TextField
        name="description"
        label={fields.description}
        hint={t.optional}
        error={at('description')}
      />
      <Choices name="visibility" label={fields.whoCanSee} value="private" options={VISIBILITIES} />
      <SendButton busy={busy()}>{t.create}</SendButton>
    </form>
  );
}
