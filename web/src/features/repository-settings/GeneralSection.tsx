import { useNavigate } from '@solidjs/router';
import { Show } from 'solid-js';
import * as t from '#texts/repository-settings';
import * as settings from '#texts/settings';
import * as fields from '#texts/fields';
import { badText } from '../../api/client';
import { change, forgetOnLeaving } from '../../api/page';
import type { GeneralData } from '../../api/shapes-settings';
import { repoAddress, repoPicture } from '../../app/addresses';
import { FormError, SelectField, SendButton, TextArea, TextField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Time } from '../../design/Time';
import { createSettingsForm } from '../settings/form';
import { NotOffered, Part } from '../settings/parts';
import { belongsTo, dayInWords, measuredInWords } from '../settings/words';
import { PictureForm } from '../settings/PictureForm';
import { Tick } from './Tick';
import { changeAndMove, changeRepo, isOwner, repoApi } from './api';

export default function GeneralSection(props: { data: GeneralData }) {
  const repo = () => props.data.repo;
  return (
    <>
      <Show when={repo().archived}>
        <Archived data={props.data} />
      </Show>
      <Show when={!repo().archived}>
        <About data={props.data} />
        <Part title={settings.picture} about={t.pictureAbout}>
          <PictureForm
            api={repoApi(repo())}
            has={repo().picture !== undefined}
            forget={['']}
            changed={() => Promise.resolve()}
          >
            <Show
              when={repoPicture(repo())}
              fallback={
                <span class="cell large ink-4" aria-hidden="true">
                  <Icon name="repo" />
                </span>
              }
            >
              {(address) => <img class="repo-picture large" src={address()} alt="" />}
            </Show>
          </PictureForm>
        </Part>
        <Show when={repo().has.code}>
          <Template data={props.data} />
        </Show>
        <Topics data={props.data} />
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
        {t.archivedNotice({
          link: (words) => <a href={`${repoAddress(props.data.repo)}/settings/danger`}>{words}</a>,
        })}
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
        ...(repo().empty || !repo().has.code
          ? {}
          : { default_branch: values['default-branch'].trim() }),
      }),
    saved: t.saved,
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
    <Part title={t.about}>
      <form class="form" ref={keep} onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <TextArea
          name="description"
          label={fields.description}
          rows={3}
          value={repo().description}
          error={at('description')}
        />
        <TextField
          name="website"
          label={settings.website}
          type="url"
          placeholder="https://"
          exact
          value={repo().website}
          error={at('website')}
        />
        <Show
          when={!repo().empty && repo().has.code}
          fallback={
            <Show when={repo().has.code}>
              <p class="muted">{t.noBranches}</p>
            </Show>
          }
        >
          <Show
            when={!branches().more}
            fallback={
              <TextField
                name="default-branch"
                label={t.defaultBranch}
                exact
                hint={t.defaultBranchTyped}
                value={repo().default_branch}
                error={at('default-branch')}
              />
            }
          >
            <SelectField
              name="default-branch"
              label={t.defaultBranch}
              hint={t.defaultBranchHint}
              value={repo().default_branch}
              error={at('default-branch')}
              options={branches().names.map((name) => ({ value: name, words: name }))}
            />
          </Show>
        </Show>
        <SendButton busy={busy()}>{settings.save}</SendButton>
      </form>
    </Part>
  );
}

/** The name of a file, and so the same in every language. */
const PLAN = '.forgejo/template';
const OTHER_PLAN = '.gitea/template';

function Template(props: { data: GeneralData }) {
  const repo = () => props.data.repo;
  const form = () => `${repoAddress(repo())}/generate`;
  const { busy, at, submit, keep } = createSettingsForm<'template'>({
    send: (values) => changeRepo(repo(), { template: values.template === 'on' }),
    saved: t.saved,
  });
  return (
    <Part
      title={t.template}
      about={
        repo().template
          ? t.templateIs({
              link: (words) => <a href={form()}>{words}</a>,
            })
          : t.templateAbout
      }
    >
      <form class="form" ref={keep} onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <Tick
          name="template"
          on={repo().template}
          words={t.isTemplate}
          hint={t.isTemplateHint({
            file: () => <code>{PLAN}</code>,
            other: () => <code>{OTHER_PLAN}</code>,
          })}
        />
        <SendButton busy={busy()} quiet>
          {settings.save}
        </SendButton>
      </form>
    </Part>
  );
}

function Topics(props: { data: GeneralData }) {
  const repo = () => props.data.repo;
  const { busy, at, submit, keep } = createSettingsForm<'topics'>({
    send: ({ topics }) =>
      change(
        'PUT',
        `${repoApi(repo())}/topics`,
        { topics: topics.split(/[\s,]+/).filter(Boolean) },
        { forget: [''] },
      ),
    saved: t.savedTopics,
    explain: belongsTo('topics'),
  });
  return (
    <Part title={t.topics} about={t.topicsAbout}>
      <form class="form" ref={keep} onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <TextField
          name="topics"
          label={t.topicsLabel}
          hint={t.topicsHint}
          exact
          value={repo().topics.join(' ')}
          error={at('topics')}
        />
        <SendButton busy={busy()} quiet>
          {t.saveTopics}
        </SendButton>
      </form>
    </Part>
  );
}

function Name(props: { data: GeneralData }) {
  const navigate = useNavigate();
  const repo = () => props.data.repo;
  const { busy, at, submit, keep } = createSettingsForm<'repo-name'>({
    check: (values) =>
      values['repo-name'].trim() ? undefined : { at: 'repo-name', text: t.enterName },
    send: (values) => changeAndMove(repo(), { name: values['repo-name'].trim() }),
    leaves: (values) => {
      const { owner } = repo();
      forgetOnLeaving();
      navigate(`${repoAddress({ owner, name: values['repo-name'].trim() })}/settings`, {
        replace: true,
      });
    },
    saved: t.renamed,
    explain: belongsTo('repo-name'),
  });
  return (
    <Part title={t.name} about={t.nameAbout}>
      <Show when={isOwner(repo())} fallback={<NotOffered>{t.onlyOwnerRenames}</NotOffered>}>
        <form class="form" ref={keep} onSubmit={submit} novalidate>
          <FormError text={at('form')} />
          <TextField
            name="repo-name"
            label={t.nameLabel}
            exact
            hint={t.nameHint}
            value={repo().name}
            error={at('repo-name')}
          />
          <SendButton busy={busy()} quiet>
            {settings.rename}
          </SendButton>
        </form>
      </Show>
    </Part>
  );
}

const FORMATS = { sha1: 'SHA-1', sha256: 'SHA-256' };

function Facts(props: { data: GeneralData }) {
  const repo = () => props.data.repo;
  const facts = () => props.data.facts;
  return (
    <Part title={t.facts}>
      <dl class="facts sheet">
        <div>
          <dt>{fields.whoCanSee}</dt>
          <dd>{repo().private ? t.visibleToRoles : t.visibleToAll}</dd>
        </div>
        <Show when={repo().has.code}>
          <div>
            <dt>{t.objectFormat}</dt>
            <dd>{FORMATS[repo().object_format]}</dd>
          </div>
          <div>
            <dt>{t.size}</dt>
            <dd class="num">{repo().empty ? settings.empty : measuredInWords(facts().size)}</dd>
          </div>
        </Show>
        <div>
          <dt>{t.created}</dt>
          <dd>{dayInWords(facts().created_at)}</dd>
        </div>
        <Show when={repo().has.code}>
          <div>
            <dt>{t.tidied}</dt>
            <dd>
              <Show when={facts().packed_at ?? facts().packed_all_at} fallback={t.notTidied}>
                {(at) => <Time at={at()} />}
              </Show>
            </dd>
          </div>
        </Show>
        <Show when={facts().failed_at}>
          {(at) => (
            <div>
              <dt>{t.tidyingFailed}</dt>
              <dd>{t.tidyingFailedAt({ time: () => <Time at={at()} /> })}</dd>
            </div>
          )}
        </Show>
      </dl>
    </Part>
  );
}
