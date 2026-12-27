import { useNavigate } from '@solidjs/router';
import { Show } from 'solid-js';
import { badText } from '../../api/client';
import { forgetOnLeaving } from '../../api/page';
import type { GeneralData } from '../../api/shapes-settings';
import { repoAddress } from '../../app/addresses';
import { FormError, SelectField, SendButton, TextArea, TextField } from '../../design/Field';
import { Time } from '../../design/Time';
import { createSettingsForm } from '../settings/form';
import { NotOffered, Part } from '../settings/parts';
import { belongsTo, dayInWords, measuredInWords } from '../settings/words';
import { changeAndMove, changeRepo, isOwner } from './api';

export default function GeneralSection(props: { data: GeneralData }) {
  const repo = () => props.data.repo;
  return (
    <>
      <Show when={repo().archived}>
        <Archived data={props.data} />
      </Show>
      <Show when={!repo().archived}>
        <About data={props.data} />
        <Name data={props.data} />
      </Show>
      <Facts data={props.data} />
    </>
  );
}

function Archived(props: { data: GeneralData }) {
  return (
    <div class="notice">
      <p>
        This repository is archived, so nothing about it can be changed. Unarchive it in the{' '}
        <a href={`${repoAddress(props.data.repo)}/settings/danger`}>danger zone</a> first.
      </p>
    </div>
  );
}

type AboutField = 'description' | 'website' | 'default-branch';

function About(props: { data: GeneralData }) {
  const repo = () => props.data.repo;
  const branches = () => props.data.branches;
  const { busy, at, submit, keep } = createSettingsForm<AboutField>({
    send: (values) =>
      changeRepo(repo(), {
        description: values.description.trim(),
        website: values.website.trim(),
        ...(repo().empty ? {} : { default_branch: values['default-branch'].trim() }),
      }),
    saved: 'The settings are saved.',
    explain: (error) => {
      if (error.status !== 422) return undefined;
      const field =
        error.code === 'bad-website' || badText(error) === 'website'
          ? 'website'
          : error.code === 'bad-branch-name' || error.code === 'default-branch-missing'
            ? 'default-branch'
            : badText(error) === 'description'
              ? 'description'
              : 'form';
      return { at: field, text: error.message };
    },
  });
  return (
    <Part title="About this repository">
      <form class="form" ref={keep} onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <TextArea
          name="description"
          label="Description"
          rows={3}
          value={repo().description}
          error={at('description')}
        />
        <TextField
          name="website"
          label="Website"
          type="url"
          placeholder="https://"
          exact
          value={repo().website}
          error={at('website')}
        />
        <Show
          when={!repo().empty}
          fallback={
            <p class="muted">The default branch can be chosen once something was pushed.</p>
          }
        >
          <Show
            when={!branches().more}
            fallback={
              <TextField
                name="default-branch"
                label="Default branch"
                exact
                hint="The complete name. There are too many branches for a list."
                value={repo().default_branch}
                error={at('default-branch')}
              />
            }
          >
            <SelectField
              name="default-branch"
              label="Default branch"
              hint="What people see first, and what a clone checks out."
              value={repo().default_branch}
              error={at('default-branch')}
              options={branches().names.map((name) => ({ value: name, words: name }))}
            />
          </Show>
        </Show>
        <SendButton busy={busy()}>Save</SendButton>
      </form>
    </Part>
  );
}

function Name(props: { data: GeneralData }) {
  const navigate = useNavigate();
  const repo = () => props.data.repo;
  const { busy, at, submit, keep } = createSettingsForm<'repo-name'>({
    check: (values) =>
      values['repo-name'].trim()
        ? undefined
        : { at: 'repo-name', text: 'Enter a name for the repository.' },
    send: async (values) => {
      const name = values['repo-name'].trim();
      const { owner } = repo();
      await changeAndMove(repo(), { name });
      forgetOnLeaving();
      navigate(`${repoAddress({ owner, name })}/settings`, { replace: true });
    },
    saved: 'The repository has its new name.',
    explain: belongsTo('repo-name'),
  });
  return (
    <Part
      title="Name"
      about="After renaming, the old address goes on working for the web, for Git and for the API, until another repository takes the old name."
    >
      <Show
        when={isOwner(repo())}
        fallback={<NotOffered>Only an owner of the repository can rename it.</NotOffered>}
      >
        <form class="form" ref={keep} onSubmit={submit} novalidate>
          <FormError text={at('form')} />
          <TextField
            name="repo-name"
            label="Name of the repository"
            exact
            hint="Letters, digits, dots, dashes and underscores."
            value={repo().name}
            error={at('repo-name')}
          />
          <SendButton busy={busy()} quiet>
            Rename
          </SendButton>
        </form>
      </Show>
    </Part>
  );
}

function Facts(props: { data: GeneralData }) {
  const repo = () => props.data.repo;
  const facts = () => props.data.facts;
  return (
    <Part title="Facts">
      <dl class="facts sheet">
        <div>
          <dt>Who can see it</dt>
          <dd>
            {repo().private ? 'Those with a role in it' : 'Everybody who reaches this server'}
          </dd>
        </div>
        <div>
          <dt>Object format</dt>
          <dd>{repo().object_format === 'sha256' ? 'SHA-256' : 'SHA-1'}</dd>
        </div>
        <div>
          <dt>Size on the server</dt>
          <dd class="num">{repo().empty ? 'Empty' : measuredInWords(facts().size)}</dd>
        </div>
        <div>
          <dt>Created</dt>
          <dd>{dayInWords(facts().created_at)}</dd>
        </div>
        <div>
          <dt>Last tidied up by Git</dt>
          <dd>
            <Show when={facts().packed_at ?? facts().packed_all_at} fallback="Not yet">
              {(at) => <Time at={at()} />}
            </Show>
          </dd>
        </div>
        <Show when={facts().failed_at}>
          {(at) => (
            <div>
              <dt>Tidying up failed</dt>
              <dd>
                <Time at={at()} />. The administrators of this server see why.
              </dd>
            </div>
          )}
        </Show>
      </dl>
    </Part>
  );
}
