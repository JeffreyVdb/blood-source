import * as t from '#texts/account-settings';
import * as settings from '#texts/settings';
import * as fieldsTexts from '#texts/fields';
import { badText } from '../../api/client';
import { change } from '../../api/page';
import type { ProfileData } from '../../api/shapes-settings';
import { leaveTo } from '../../app/leave';
import { FormError, SendButton, TextArea, TextField } from '../../design/Field';
import { AccountPicture } from '../settings/AccountPicture';
import { createSettingsForm } from '../settings/form';
import { Part } from '../settings/parts';
import { belongsTo } from '../settings/words';
import { accountApi, HERE } from './api';

export default function ProfileSection(props: { data: ProfileData }) {
  return (
    <>
      <About data={props.data} />
      <Part title={settings.picture} about={t.pictureAbout}>
        <AccountPicture account={props.data.name} name={props.data.full_name} api="/api/v1/user" />
      </Part>
      <Name data={props.data} />
    </>
  );
}

type Field = 'full-name' | 'about' | 'website' | 'location';

function About(props: { data: ProfileData }) {
  const { busy, at, submit, keep } = createSettingsForm<Field>({
    send: (values) =>
      change(
        'PATCH',
        '/api/v1/user/settings',
        {
          full_name: values['full-name'].trim(),
          description: values.about.trim(),
          website: values.website.trim(),
          location: values.location.trim(),
        },
        { forget: [''] },
      ),
    saved: t.profileSaved,
    explain: (error) => {
      if (error.status !== 422) return undefined;
      const fields: Record<string, Field> = {
        'full-name': 'full-name',
        description: 'about',
        location: 'location',
      };
      const field = error.code === 'bad-website' ? 'website' : fields[badText(error) ?? ''];
      return { at: field ?? 'form', text: error.message };
    },
  });
  return (
    <Part title={t.about} about={t.aboutAbout}>
      <form class="form" ref={keep} onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <TextField
          name="full-name"
          label={fieldsTexts.fullName}
          value={props.data.full_name}
          error={at('full-name')}
        />
        <TextArea
          name="about"
          label={fieldsTexts.description}
          rows={3}
          value={props.data.description}
          error={at('about')}
        />
        <TextField
          name="website"
          label={settings.website}
          type="url"
          placeholder="https://"
          exact
          value={props.data.website}
          error={at('website')}
        />
        <TextField
          name="location"
          label={t.place}
          value={props.data.location}
          error={at('location')}
        />
        <SendButton busy={busy()}>{settings.save}</SendButton>
      </form>
    </Part>
  );
}

function Name(props: { data: ProfileData }) {
  const { busy, at, submit, keep } = createSettingsForm<'account-name'>({
    check: (values) => {
      const name = values['account-name'].trim();
      if (!name) return { at: 'account-name', text: t.enterAccountName };
      if (name === props.data.name) return { at: 'account-name', text: t.sameAccountName };
      return undefined;
    },
    send: (values) =>
      change(
        'POST',
        `${accountApi(props.data.name)}/rename`,
        { name: values['account-name'].trim() },
        { forget: [] },
      ),
    // The name stands in the bar and in every address, so everything begins anew.
    leaves: () => leaveTo(HERE),
    explain: belongsTo('account-name'),
  });
  return (
    <Part title={fieldsTexts.accountName} about={t.accountNameAbout}>
      <form class="form" ref={keep} onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <TextField
          name="account-name"
          label={fieldsTexts.accountName}
          exact
          hint={settings.accountNameHint}
          value={props.data.name}
          error={at('account-name')}
        />
        <SendButton busy={busy()} quiet>
          {t.renameAccount}
        </SendButton>
      </form>
    </Part>
  );
}
