import { badText } from '../../api/client';
import { change } from '../../api/page';
import type { ProfileData } from '../../api/shapes-settings';
import { leaveTo } from '../../app/leave';
import { FormError, SendButton, TextArea, TextField } from '../../design/Field';
import { createSettingsForm } from '../settings/form';
import { Part } from '../settings/parts';
import { belongsTo } from '../settings/words';
import { accountApi, HERE } from './api';

export default function ProfileSection(props: { data: ProfileData }) {
  return (
    <>
      <About data={props.data} />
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
    saved: 'Your profile is saved.',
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
    <Part title="About you" about="Everybody who reaches this server can see these.">
      <form class="form" ref={keep} onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <TextField
          name="full-name"
          label="Full name"
          value={props.data.full_name}
          error={at('full-name')}
        />
        <TextArea
          name="about"
          label="Description"
          rows={3}
          value={props.data.description}
          error={at('about')}
        />
        <TextField
          name="website"
          label="Website"
          type="url"
          placeholder="https://"
          exact
          value={props.data.website}
          error={at('website')}
        />
        <TextField
          name="location"
          label="Place"
          value={props.data.location}
          error={at('location')}
        />
        <SendButton busy={busy()}>Save</SendButton>
      </form>
    </Part>
  );
}

function Name(props: { data: ProfileData }) {
  const { busy, at, submit, keep } = createSettingsForm<'account-name'>({
    check: (values) => {
      const name = values['account-name'].trim();
      if (!name) return { at: 'account-name', text: 'Enter a name for your account.' };
      if (name === props.data.name)
        return { at: 'account-name', text: 'This is the name you have now.' };
      return undefined;
    },
    send: async (values) => {
      await change(
        'POST',
        `${accountApi(props.data.name)}/rename`,
        { name: values['account-name'].trim() },
        { forget: [] },
      );
      // The name stands in the bar and in every address, so everything begins anew.
      await leaveTo(HERE);
    },
    explain: belongsTo('account-name'),
  });
  return (
    <Part
      title="Account name"
      about="It is part of the address of your repositories, and what you sign in with. The old addresses go on working until somebody else takes the old name."
    >
      <form class="form" ref={keep} onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <TextField
          name="account-name"
          label="Account name"
          exact
          hint="Letters and digits, with - _ or . between them."
          value={props.data.name}
          error={at('account-name')}
        />
        <SendButton busy={busy()} quiet>
          Rename the account
        </SendButton>
      </form>
    </Part>
  );
}
