import * as fields from '#texts/fields';
import * as t from '#texts/organisation-settings';
import * as settingsTexts from '#texts/settings';
import { change } from '../../api/page';
import type { Account } from '../../api/shapes-people';
import { createForm } from '../../app/form';
import { Choices, FormError, SendButton, TextArea, TextField } from '../../design/Field';
import { toast } from '../../design/toast';
import { pagesOf } from './addresses';
import { VISIBILITIES } from './visibility';

/** What an organisation says about itself, and who sees it. */
export function Profile(props: { account: Account }) {
  type Field = 'full_name' | 'description' | 'website' | 'location' | 'visibility';
  const { busy, at, submit } = createForm<Field>({
    check: ({ website }) =>
      website.trim() && !/^https?:\/\/\S+$/i.test(website.trim())
        ? { at: 'website', text: t.beginWith }
        : undefined,
    send: async (values) => {
      await change('PATCH', `/api/v1/orgs/${encodeURIComponent(props.account.name)}`, values, {
        forget: pagesOf(props.account.name),
      });
      toast(t.saved);
    },
    explain: (error) => ({
      at: error.code === 'bad-website' ? 'website' : 'form',
      text: error.message,
    }),
  });
  return (
    <form class="form settings-form" onSubmit={submit} novalidate>
      <FormError text={at('form')} />
      <TextField
        name="full_name"
        label={fields.fullName}
        value={props.account.full_name}
        error={at('full_name')}
      />
      <TextArea
        name="description"
        label={fields.description}
        rows={3}
        value={props.account.description}
        error={at('description')}
      />
      <TextField
        name="website"
        label={settingsTexts.website}
        type="url"
        value={props.account.website}
        error={at('website')}
      />
      <TextField
        name="location"
        label={t.place}
        value={props.account.location}
        error={at('location')}
      />
      <Choices
        name="visibility"
        label={fields.whoCanSee}
        value={props.account.private ? 'private' : 'public'}
        options={VISIBILITIES}
      />
      <SendButton busy={busy()}>{settingsTexts.save}</SendButton>
    </form>
  );
}
