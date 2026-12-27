import { useLocation, useNavigate } from '@solidjs/router';
import { createMemo, createSignal, For, Show, untrack } from 'solid-js';
import * as d from '#texts/discussion';
import * as t from '#texts/new-issue';
import type { Repo } from '../../api/shapes';
import type { IssueChoices, NewIssueData, Template } from '../../api/shapes-issues';
import { pointAddress, repoAddress } from '../../app/addresses';
import { Answered } from '../../app/Answered';
import { createForm } from '../../app/form';
import { Page } from '../../app/Page';
import { withQuery } from '../../app/query';
import { usePage } from '../../app/use-page';
import { FormError, SendButton, TextField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { TextShape } from '../../design/Shape';
import { forgejo, getChoices, ours } from '../discussion/api';
import { change } from '../../api/page';
import { createDraft } from '../discussion/draft-form';
import { DraftNote } from '../discussion/DraftNote';
import { Facts, type FactChange, type FactsOf } from '../discussion/Facts';
import { LabelChips } from '../discussion/LabelChip';
import { MarkdownEditor } from '../discussion/MarkdownEditor';
import { mistakeIn, valuesOf } from './answers';
import { TemplateFields } from './TemplateFields';
import './issues.css';

/** In the address, for an issue that begins without a template although there are some. */
const BLANK = 'blank';

/**
 * `/{owner}/{repo}/issues/new`, also with `?title=`, `body`, `labels`, `milestone`, `assignees` and
 * `template`. With templates in the repository, one is chosen first.
 */
export default function NewIssuePage() {
  const page = usePage<NewIssueData>();
  return (
    <Answered page={page()} waiting={<TextShape title={t.title} />}>
      {(data) => (
        <Page title={t.title}>
          <Show
            when={data().may.open}
            fallback={<p class="lead prose">{data().repo.archived ? t.archived : t.mayNot}</p>}
          >
            <Broken data={data()} />
            <New data={data()} />
          </Show>
        </Page>
      )}
    </Answered>
  );
}

function New(props: { data: NewIssueData }) {
  const location = useLocation();
  const query = createMemo(() => new URLSearchParams(location.search));
  const all = () => props.data.templates.issues;
  /** By its file, with or without the directory, or by its name. */
  const template = createMemo(() => {
    const asked = query().get('template');
    if (!asked) return undefined;
    return all().find(
      ({ file, name }) => file === asked || file.endsWith(`/${asked}`) || name === asked,
    );
  });
  const isBlank = () =>
    query().get('template') === BLANK || all().length === 0 || query().has('body');
  const mayBeBlank = () => props.data.templates.blank;
  return (
    <Show
      when={template() ? template() : isBlank() && mayBeBlank() ? BLANK : undefined}
      keyed
      fallback={<ChooseTemplate data={props.data} missing={query().get('template') ?? ''} />}
    >
      {(chosen) => (
        <Write
          data={props.data}
          template={typeof chosen === 'string' ? undefined : chosen}
          query={untrack(query)}
        />
      )}
    </Show>
  );
}

function ChooseTemplate(props: { data: NewIssueData; missing: string }) {
  const location = useLocation();
  const templates = () => props.data.templates;
  return (
    <>
      <Show when={props.missing && props.missing !== BLANK}>
        <p class="notice">
          <Icon name="issue" />
          <span>{t.noSuchTemplate({ name: () => <code>{props.missing}</code> })}</span>
        </p>
      </Show>
      <Show
        when={templates().issues.length + templates().links.length > 0 || templates().blank}
        fallback={<p class="lead prose">{t.noTemplateLeft}</p>}
      >
        <p class="lead prose">{t.choose}</p>
        <ul class="rows sheet entries templates">
          <For each={templates().issues} keyed={(one) => one.file}>
            {(one) => (
              <li>
                <Icon name="file" />
                <div class="entry">
                  <p class="entry-name">
                    <a href={withQuery(location, { template: one().file })} dir="auto">
                      {one().name}
                    </a>
                    <LabelChips labels={one().labels} />
                  </p>
                  <p class="entry-about" dir="auto">
                    {one().about}
                  </p>
                </div>
                <Icon name="arrow" />
              </li>
            )}
          </For>
          <For each={templates().links} keyed={(link) => link.url}>
            {(link) => (
              <li>
                <Icon name="link" />
                <div class="entry">
                  <p class="entry-name">
                    <a href={link().url} rel="external noreferrer" dir="auto">
                      {link().name}
                    </a>
                    <span class="muted small">{hostOf(link().url)}</span>
                  </p>
                  <p class="entry-about" dir="auto">
                    {link().about}
                  </p>
                </div>
                <Icon name="arrow" />
              </li>
            )}
          </For>
          <Show when={templates().blank}>
            <li>
              <Icon name="plus" />
              <div class="entry">
                <p class="entry-name">
                  <a href={withQuery(location, { template: BLANK })}>{t.blank}</a>
                </p>
                <p class="entry-about">{t.blankAbout}</p>
              </div>
              <Icon name="arrow" />
            </li>
          </Show>
        </ul>
      </Show>
    </>
  );
}

const hostOf = (url: string) => {
  try {
    return new URL(url).host;
  } catch {
    return '';
  }
};

function Write(props: { data: NewIssueData; template?: Template; query: URLSearchParams }) {
  const navigate = useNavigate();
  const location = useLocation();
  const { data, template, query } = untrack(() => ({ ...props }));
  const { repo, given } = data;
  const isForm = (template?.fields.length ?? 0) > 0;
  const [labelsOfTemplate] = [template?.labels ?? []];
  const [facts, setFacts] = createSignal<FactsOf>({
    labels: [
      ...given.labels,
      ...labelsOfTemplate
        .filter(({ id }) => !given.labels.some((label) => label.id === id))
        .map((label) => ({ ...label, ...PLAIN })),
    ],
    assignees: given.assignees,
    milestone: given.milestone,
    due_at: null,
  });
  // A link with a title or a text in it is about something else than what was begun before.
  const named = ['title', 'body']
    .map((name) => query.get(name) ?? '')
    .join('\n')
    .trim();
  const draft = createDraft({
    place: () =>
      `${repo.id}/issues/new/${template?.file ?? ''}${named && `?${named.slice(0, 200)}`}`,
    more: () => ({ facts: [JSON.stringify(facts())] }),
    onRestore: ({ fields }) => {
      const before = parsed(fields.facts?.[0]);
      if (before) setFacts(before);
    },
  });

  const { busy, at, submit } = createForm<string>({
    check: ({ title }) => {
      if (!title?.trim()) return { at: 'title', text: t.enterTitle };
      const form = document.querySelector<HTMLFormElement>('.new-issue');
      return isForm && form ? mistakeIn(template!.fields, new FormData(form)) : undefined;
    },
    send: async (values) => {
      const form = document.querySelector<HTMLFormElement>('.new-issue');
      const body =
        isForm && form ? await filled(repo, template!, new FormData(form)) : (values.body ?? '');
      const chosen = facts();
      const { number } = await change(
        'POST',
        `${forgejo(repo)}/issues`,
        {
          title: values.title!.trim(),
          body,
          ...(data.may.manage
            ? {
                labels: chosen.labels.map(({ id }) => id),
                assignees: chosen.assignees.map(({ account }) => account),
                milestone: chosen.milestone?.id,
                due_date: chosen.due_at?.slice(0, 10),
              }
            : // The server gives the labels of a template also to those who may not choose any.
              { template: template?.file }),
        },
        { forget: [repoAddress(repo), '/issues'], read: (json) => json as { number: number } },
      );
      draft.sent();
      navigate(`${repoAddress(repo)}/issues/${number}`);
    },
    explain: (error) =>
      error.code === 'text-too-long' && !isForm && error.values.what !== 'title'
        ? { at: 'body', text: error.message }
        : undefined,
  });

  const changeFacts = async (change: FactChange) => {
    const next = await withChange(facts(), change, () => getChoices(repo));
    setFacts(next);
    draft.changed();
  };
  const hasChoice = () => data.templates.issues.length + data.templates.links.length > 0;
  return (
    <div class="issue-page">
      <Show when={data.may.manage}>
        <aside class="issue-beside" aria-label={d.facts}>
          <Facts repo={repo} of={facts()} may onChange={changeFacts} />
        </aside>
      </Show>
      <form class="writing-form new-issue issue-main" ref={draft.keep} onSubmit={submit} novalidate>
        <Show when={template}>
          {(template) => (
            <p>
              {t.withTemplate({ template: () => <strong dir="auto">{template().name}</strong> })}{' '}
              <Show when={hasChoice()}>
                <a href={withQuery(location, { template: undefined })}>{t.another}</a>
              </Show>
            </p>
          )}
        </Show>
        <DraftNote draft={draft} />
        <FormError text={at('form')} />
        <TextField
          name="title"
          label={t.titleLabel}
          value={query.get('title') ?? template?.title ?? ''}
          error={at('title')}
        />
        <Show
          when={isForm}
          fallback={
            <MarkdownEditor
              repo={repo}
              name="body"
              label={t.text}
              value={query.get('body') ?? template?.content ?? ''}
              placeholder={t.textPlaceholder}
              busy={busy()}
              error={at('body')}
            />
          }
        >
          <TemplateFields
            repo={repo}
            fields={template!.fields}
            given={query}
            busy={busy()}
            errorAt={at}
          />
        </Show>
        <div class="writing-end">
          <SendButton busy={busy()}>{t.create}</SendButton>
        </div>
      </form>
    </div>
  );
}

const PLAIN = { description: '', exclusive: false, archived: false, shared: false };

function parsed(text: string | undefined): FactsOf | undefined {
  try {
    const facts = JSON.parse(text ?? '') as FactsOf;
    return Array.isArray(facts.labels) && Array.isArray(facts.assignees) ? facts : undefined;
  } catch {
    return undefined;
  }
}

/** The same as the server does for an issue that is there, for one that is still being written. */
async function withChange(
  now: FactsOf,
  change: FactChange,
  choices: () => Promise<IssueChoices>,
): Promise<FactsOf> {
  if ('due' in change) return { ...now, due_at: change.due && `${change.due}T23:59:59Z` };
  const { labels, writers, milestones } = await choices();
  if ('labels' in change)
    return {
      ...now,
      labels: [...now.labels, ...labels].filter(
        ({ id }, at, all) =>
          change.labels.includes(id) && all.findIndex((label) => label.id === id) === at,
      ),
    };
  if ('assignees' in change)
    return {
      ...now,
      assignees: writers.filter(({ account }) => account && change.assignees.includes(account)),
    };
  return { ...now, milestone: milestones.find(({ id }) => id === change.milestone) ?? null };
}

/** The answers to a form as Markdown. The server makes it, as Forgejo's does. */
async function filled(repo: Repo, { file, fields }: Template, form: FormData): Promise<string> {
  const answers = valuesOf(fields, form);
  const read = (json: unknown) => (json as { body: string }).body;
  return change('POST', `${ours(repo)}/templates/filled`, { file, answers }, { forget: [], read });
}

/** Templates with mistakes are not offered. Those who can repair them see where the mistakes are. */
function Broken(props: { data: NewIssueData }) {
  return (
    <Show when={props.data.templates.broken.length > 0}>
      <section class="notice broken-templates" aria-labelledby="broken">
        <Icon name="issue" />
        <div>
          <h2 id="broken">{t.broken({ count: props.data.templates.broken.length })}</h2>
          <ul>
            <For each={props.data.templates.broken} keyed={(one) => one.file}>
              {(one) => (
                <li>
                  <a
                    href={`${pointAddress(props.data.repo, { kind: 'branch', name: props.data.repo.default_branch }, one().file)}#L${one().line}`}
                  >
                    {t.fileAndLine({ file: one().file, line: String(one().line) })}
                  </a>
                  : <span lang="en">{one().what}</span>
                </li>
              )}
            </For>
          </ul>
          <p class="muted small">{t.brokenAbout}</p>
        </div>
      </section>
    </Show>
  );
}
