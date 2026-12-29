import { createSignal, Show } from 'solid-js';
import * as t from '#texts/repository-settings';
import * as settings from '#texts/settings';
import type { ApiError } from '../../api/client';
import type { ActionsSettingsData } from '../../api/shapes-actions';
import {
  Choices,
  FormError,
  PasswordField,
  SelectField,
  SendButton,
  TextField,
} from '../../design/Field';
import { changeRuns, ours } from '../actions/places';
import { createSettingsForm } from '../settings/form';
import { Part } from '../settings/parts';

type Field = 'mode' | 'endpoint' | 'region' | 'bucket' | 'key_id' | 'secret';

function credentialError(error: ApiError) {
  if (error.code !== 'bad-field') return;
  if (error.values.field === 'key_id') return { at: 'key_id' as const, text: t.badKeyId };
  if (error.values.field === 'secret') return { at: 'secret' as const, text: t.badSecret };
}

export function ArtifactStorage(props: { data: ActionsSettingsData }) {
  const saved = () => props.data.artifact_storage;
  const [picked, pick] = createSignal<string>();
  const mode = () => picked() ?? saved().mode;
  const [generation, reset] = createSignal(1);
  const { keep, busy, submit, at } = createSettingsForm<Field>({
    check: (values) => {
      if (values.mode !== 's3') return;
      if (!values.endpoint.trim().toLowerCase().startsWith('https://'))
        return { at: 'endpoint', text: t.needEndpoint };
      if (!values.region.trim()) return { at: 'region', text: t.needRegion };
      if (!values.bucket.trim()) return { at: 'bucket', text: t.needBucket };
      if (!values.key_id.trim()) return { at: 'key_id', text: t.needKeyId };
      if (!values.secret.trim()) return { at: 'secret', text: t.needSecret };
    },
    explain: (error) => {
      if (error.code !== 'bad-field') return;
      if (error.values.field === 'endpoint') return { at: 'endpoint', text: t.badEndpoint };
      if (error.values.field === 'region') return { at: 'region', text: t.badRegion };
      if (error.values.field === 'bucket') return { at: 'bucket', text: t.badBucket };
      return credentialError(error);
    },
    send: async ({ mode, endpoint, region, bucket, key_id, secret }) => {
      const repo = props.data.repo;
      const body =
        mode === 's3'
          ? {
              mode,
              endpoint: endpoint.trim(),
              region: region.trim(),
              bucket: bucket.trim(),
              key_id: key_id.trim(),
              secret,
            }
          : { mode };
      await changeRuns(repo, 'PUT', `${ours(repo)}/artifact-storage`, body);
      reset((n) => n + 1);
      pick(undefined);
    },
    saved: t.storageSaved,
  });
  return (
    <>
      <Part title={t.storage} about={t.storageAbout}>
        <form
          class="form"
          ref={keep}
          onSubmit={submit}
          onInput={(event) => {
            const field = event.target;
            if (field instanceof HTMLInputElement && field.name === 'mode') pick(field.value);
          }}
          novalidate
          inert={busy()}
        >
          <FormError text={at('form')} />
          <Choices
            name="mode"
            label={t.storage}
            hideLabel
            value={mode()}
            options={[
              {
                value: 'default',
                words: t.useDefault,
                hint: saved().default_mode === 's3' ? t.inBucket : t.onDisk,
              },
              { value: 'local', words: t.localStorage },
              { value: 's3', words: t.ownBucket, hint: t.bucketHelp },
            ]}
          />
          <Show when={mode() === 's3' && generation()} keyed>
            <TextField
              name="endpoint"
              type="url"
              exact
              label={t.endpoint}
              value={saved().endpoint}
              placeholder="https://s3.us-west-004.backblazeb2.com"
              hint={t.endpointHint}
              error={at('endpoint')}
            />
            <TextField
              name="region"
              exact
              label={t.region}
              value={saved().region}
              placeholder="us-west-004"
              error={at('region')}
            />
            <TextField
              name="bucket"
              exact
              label={t.bucket}
              value={saved().bucket}
              error={at('bucket')}
            />
            <TextField
              name="key_id"
              exact
              label={t.keyId}
              hint={t.credentialsHint}
              error={at('key_id')}
            />
            <PasswordField
              name="secret"
              label={t.secretKey}
              autocomplete="off"
              show={t.showKey}
              error={at('secret')}
            />
          </Show>
          <SendButton busy={busy()}>{settings.save}</SendButton>
        </form>
      </Part>
      <Show when={saved().retained.length > 0}>
        <OlderBuckets data={props.data} />
      </Show>
    </>
  );
}

type Bucket = ActionsSettingsData['artifact_storage']['retained'][number];

const locationOf = (b: Bucket) => `${b.endpoint}/${b.bucket}/${b.region}`;

function OlderBuckets(props: { data: ActionsSettingsData }) {
  const buckets = () => props.data.artifact_storage.retained;
  const [generation, reset] = createSignal(1);
  const { keep, busy, submit, at } = createSettingsForm<'destination' | 'old_id' | 'old_secret'>({
    check: ({ destination, old_id, old_secret }) => {
      if (!buckets().some((b) => locationOf(b) === destination))
        return { at: 'destination', text: t.missingDestination };
      if (!old_id.trim()) return { at: 'old_id', text: t.needKeyId };
      if (!old_secret.trim()) return { at: 'old_secret', text: t.needSecret };
    },
    explain: (error) => {
      const wrong = credentialError(error);
      if (wrong) return { at: wrong.at === 'key_id' ? 'old_id' : 'old_secret', text: wrong.text };
    },
    send: async ({ destination, old_id, old_secret }) => {
      const repo = props.data.repo;
      const bucket = buckets().find((b) => locationOf(b) === destination);
      await changeRuns(repo, 'PUT', `${ours(repo)}/artifact-storage`, {
        ...bucket,
        mode: 'rotate',
        key_id: old_id.trim(),
        secret: old_secret,
      });
      reset((n) => n + 1);
    },
    saved: t.keysReplaced,
  });
  return (
    <Part title={t.olderBuckets} about={t.olderBucketsAbout}>
      <form class="form" ref={keep} onSubmit={submit} inert={busy()} novalidate>
        <FormError text={at('form')} />
        <SelectField
          name="destination"
          label={t.olderBucket}
          error={at('destination')}
          options={buckets().map((b) => ({
            value: locationOf(b),
            words: `${b.bucket} · ${b.endpoint} · ${b.region}`,
          }))}
        />
        <Show when={generation()} keyed>
          <TextField name="old_id" label={t.keyId} exact error={at('old_id')} />
          <PasswordField
            name="old_secret"
            label={t.secretKey}
            autocomplete="off"
            show={t.showKey}
            error={at('old_secret')}
          />
        </Show>
        <SendButton busy={busy()}>{t.replaceKeys}</SendButton>
      </form>
    </Part>
  );
}
