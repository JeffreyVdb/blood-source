import { useNavigate } from '@solidjs/router';
import { createMemo, createSignal, For, Show, untrack } from 'solid-js';
import * as changes from '#texts/diff';
import * as d from '#texts/discussion';
import * as f from '#texts/facts';
import * as t from '#texts/new-merge';
import { change } from '../../api/page';
import { usePatience } from '../../api/patient';
import type { Repo, Someone } from '../../api/shapes';
import type { NewMergeData, Place } from '../../api/shapes-merges';
import { repoAddress } from '../../app/addresses';
import { Answered } from '../../app/Answered';
import { Awaited } from '../../app/Awaited';
import { createForm } from '../../app/form';
import { Page } from '../../app/Page';
import { useSession } from '../../app/session';
import { usePage } from '../../app/use-page';
import { FormError, SendButton, TextField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { CodeShape } from '../../design/Shape';
import { CommitRows } from '../commits/CommitRows';
import '../commits/history.css';
import '../compare/compare.css';
import { Diff } from '../diff/Diff';
import { getChoices, ours } from '../discussion/api';
import { Chooser } from '../discussion/Chooser';
import { optionsOf, personOption } from '../discussion/choices';
import { createDraft } from '../discussion/draft-form';
import { DraftNote } from '../discussion/DraftNote';
import { parsed, withChange } from '../discussion/facts-of-new';
import { Fact, Facts, type FactChange, type FactsOf } from '../discussion/Facts';
import { MarkdownEditor } from '../discussion/MarkdownEditor';
import { Person } from '../discussion/Person';
import { WritingIcon } from '../discussion/WritingIcon';
import '../issues/issues.css';
import { RefSwitcher } from '../repository/RefSwitcher';
import { mergeAddress, newMergeAddress } from './addresses';
import './merges.css';

/**
 * `/{owner}/{repo}/pulls/new?base=&head=`: `head` is a branch, or `owner/name:branch` of a fork. The
 * two are chosen above, and what they bring is below the form.
 */
export default function NewMergePage() {
  const page = usePage<NewMergeData>();
  return (
    <Answered page={page()} waiting={<CodeShape title={t.title} />}>
      {(data) => (
        <Page title={t.title}>
          <Show
            when={data().may.open}
            fallback={<p class="lead prose">{data().repo.archived ? t.archived : t.mayNot}</p>}
          >
            <New data={data()} />
          </Show>
        </Page>
      )}
    </Answered>
  );
}

const FEW = 10;

/** Why these two branches make no merge request, by the code of the server. */
const PROBLEMS: Record<string, string> = {
  'nothing-to-merge': t.nothingToMerge,
  'same-branches': t.sameBranches,
  unrelated: t.unrelated,
  'no-base-branch': t.noBase,
  'no-head-branch': t.noHead,
  'not-a-related-fork': t.notAFork,
  'head-private': t.headPrivate,
  'head-stays-private': t.headStaysPrivate,
};

function New(props: { data: NewMergeData }) {
  const repo = () => props.data.repo;
  const later = usePatience(
    () => props.data,
    ({ head, problem, diff }) => head !== '' && !problem && !diff,
  );
  const [all, setAll] = createSignal(false);
  const rows = () => (all() ? props.data.commits : props.data.commits.slice(0, FEW));
  /** The commits of a fork are in the fork. Those that both have are too. */
  const source = (): Repo => ({
    ...repo(),
    owner: props.data.head_owner,
    name: props.data.head_repository,
  });
  const isReady = () => props.data.head !== '' && !props.data.problem;
  return (
    <>
      <Branches data={props.data} />
      <Show when={props.data.existing !== null && props.data.existing}>
        {(number) => (
          <p class="notice">
            <Icon name="pull" />
            <span>
              {t.isThere({
                link: (words) => <a href={mergeAddress(repo(), number())}>{words}</a>,
                number: String(number()),
              })}
            </span>
          </p>
        )}
      </Show>
      <Show when={props.data.head === ''}>
        <p class="lead prose">{t.chooseBranch}</p>
      </Show>
      <Show when={props.data.problem}>
        {(code) => (
          <p class="notice">
            <Icon name="issue" />
            <span>{PROBLEMS[code()] ?? t.cannot}</span>
          </p>
        )}
      </Show>
      <Show when={isReady()}>
        <Show when={props.data.existing === null}>
          {/* Two other branches are another merge request, with words of their own. */}
          <Show when={`${props.data.base} ${props.data.head}`} keyed>
            <Write data={props.data} />
          </Show>
        </Show>
        <section class="compare-commits" aria-labelledby="new-commits">
          <h2 class="title new-merge-title" id="new-commits">
            {t.brings({ count: props.data.ahead })}
          </h2>
          <CommitRows repo={source()} rows={rows()} />
          <Show when={!all() && props.data.commits.length > FEW}>
            <button class="button quiet" type="button" onClick={() => setAll(true)}>
              {t.showCommits({ count: props.data.commits.length })}
            </button>
          </Show>
          <Show when={all() && props.data.more}>
            <p class="muted">
              {t.lastCommits({ known: props.data.commits.length, count: props.data.ahead })}
            </p>
          </Show>
        </section>
        <Show
          when={props.data.diff}
          fallback={
            <p class="muted" role="status">
              <Awaited later={later}>{changes.finding}</Awaited>
            </p>
          }
        >
          {(diff) => (
            <Show when={!diff().too_large} fallback={<p class="lead">{changes.tooMuch}</p>}>
              <Diff repo={source()} diff={diff()} ignoresSpace={false} />
            </Show>
          )}
        </Show>
      </Show>
    </>
  );
}

const nameOfPlace = ({ owner, repository }: Place) => `${owner}/${repository}`;

/** From which branch into which. Every choice is a link, so the page follows it. */
function Branches(props: { data: NewMergeData }) {
  const repo = () => props.data.repo;
  const here = () => `${repo().owner}/${repo().name}`;
  const from = (): Place =>
    props.data.from.find(
      (place) =>
        place.owner === props.data.head_owner && place.repository === props.data.head_repository,
    ) ?? {
      owner: props.data.head_owner,
      repository: props.data.head_repository,
      default_branch: '',
    };
  const asRepo = (place: Place): Repo => ({
    ...repo(),
    owner: place.owner,
    name: place.repository,
    default_branch: place.default_branch,
  });
  const headIn = (place: Place, branch: string) =>
    nameOfPlace(place) === here() ? branch : `${nameOfPlace(place)}:${branch}`;
  const branch = (name: string) => (name ? { kind: 'branch' as const, name } : undefined);
  /** Into another repository, the branch is still the one that was chosen. */
  const into = (place: Place) => {
    const { head_branch: name } = props.data;
    const isSame = nameOfPlace(place) === nameOfPlace(from());
    return newMergeAddress(
      { owner: place.owner, name: place.repository },
      { head: name && (isSame ? name : `${nameOfPlace(from())}:${name}`) },
    );
  };
  return (
    <div class="compare-tools merge-branches">
      <span class="muted">{t.from}</span>
      <Show when={props.data.from.length > 1}>
        <PlaceMenu
          label={t.fromRepository}
          at={from()}
          places={props.data.from}
          to={(place) =>
            newMergeAddress(repo(), {
              base: props.data.base,
              head: headIn(place, place.default_branch),
            })
          }
        />
      </Show>
      <RefSwitcher
        repo={asRepo(from())}
        point={branch(props.data.head_branch)}
        words={t.noBranchYet}
        label={t.fromBranch}
        about={{
          branch: t.fromBranchNow,
          tag: t.fromBranchNow,
          commit: t.fromBranchNow,
          other: () => t.fromBranchNow({ name: t.noBranchYet }),
        }}
        only="branch"
        to={({ name }) =>
          newMergeAddress(repo(), { base: props.data.base, head: headIn(from(), name) })
        }
      />
      <span class="muted">{t.into}</span>
      <Show when={props.data.into.length > 1}>
        <PlaceMenu
          label={t.intoRepository}
          at={{ owner: repo().owner, repository: repo().name, default_branch: '' }}
          places={props.data.into}
          to={into}
        />
      </Show>
      <RefSwitcher
        repo={repo()}
        point={branch(props.data.base)}
        label={t.intoBranch}
        about={{
          branch: t.intoBranchNow,
          tag: t.intoBranchNow,
          commit: t.intoBranchNow,
          other: () => t.intoBranch,
        }}
        keys="e"
        only="branch"
        to={({ name }) => newMergeAddress(repo(), { base: name, head: props.data.head })}
      />
    </div>
  );
}

function PlaceMenu(props: {
  label: string;
  at: Place;
  places: Place[];
  to: (place: Place) => string;
}) {
  return (
    <Menu
      class="button quiet ref-button"
      button={
        <>
          <Icon name="repo" />
          <span class="sr">{props.label}: </span>
          <span class="ref-name">{nameOfPlace(props.at)}</span>
          <Icon name="down" />
        </>
      }
    >
      <p class="menu-note">{props.label}</p>
      <For each={props.places} keyed={nameOfPlace}>
        {(place) => (
          <a
            class="pick"
            href={props.to(place())}
            aria-current={nameOfPlace(place()) === nameOfPlace(props.at) ? 'true' : undefined}
          >
            {nameOfPlace(place())}
            <Show when={nameOfPlace(place()) === nameOfPlace(props.at)}>
              <Icon name="check" />
            </Show>
          </a>
        )}
      </For>
    </Menu>
  );
}

const NONE: FactsOf = { labels: [], assignees: [], milestone: null, due_at: null };
/** How a title says that it is a draft, in Forgejo's API and in ours. */
const DRAFT = 'WIP: ';

function Write(props: { data: NewMergeData }) {
  const navigate = useNavigate();
  const { session } = useSession();
  const isMe = ({ account }: Someone) => account === session().person?.name;
  const { data } = untrack(() => ({ ...props }));
  const { repo } = data;
  const [facts, setFacts] = createSignal<FactsOf>(NONE);
  const [reviewers, setReviewers] = createSignal<Someone[]>([]);
  const isFork = createMemo(
    () => data.head_owner !== repo.owner || data.head_repository !== repo.name,
  );
  const draft = createDraft({
    place: () => `${repo.id}/pulls/new/${data.base}/${data.head}`,
    more: () => ({ facts: [JSON.stringify(facts())], reviewers: [JSON.stringify(reviewers())] }),
    onRestore: ({ fields }) => {
      setFacts(parsed(fields.facts?.[0]) ?? NONE);
      setReviewers(readPeople(fields.reviewers?.[0]));
    },
  });
  const { busy, at, submit } = createForm<'title' | 'body' | 'draft' | 'maintainers' | 'share'>({
    check: ({ title, share }) => {
      if (!title.trim()) return { at: 'title', text: t.enterTitle };
      return data.needs_sharing && share !== 'on'
        ? { at: 'share', text: t.haveToShare }
        : undefined;
    },
    send: async (values) => {
      const chosen = facts();
      const title = values.title.trim();
      const { number } = await change(
        'POST',
        `${ours(repo)}/pulls`,
        {
          title: values.draft && !title.startsWith(DRAFT) ? DRAFT + title : title,
          body: values.body,
          base: data.base,
          head: data.head,
          ...(data.needs_sharing ? { share_head: values.share === 'on' } : {}),
          ...(isFork() ? { allow_maintainer_edit: values.maintainers === 'on' } : {}),
          ...(data.may.manage
            ? {
                labels: chosen.labels.map(({ id }) => id),
                assignees: chosen.assignees.map(({ account }) => account),
                milestone: chosen.milestone?.id,
                due_date: chosen.due_at?.slice(0, 10),
                reviewers: reviewers().map(({ account }) => account),
              }
            : {}),
        },
        {
          forget: [repoAddress(repo), '/issues'],
          read: (json) => json as { number: number },
          timeout: 60_000,
        },
      );
      draft.sent();
      navigate(mergeAddress(repo, number));
    },
    explain: (error) =>
      error.code === 'text-too-long' && error.values.what !== 'title'
        ? { at: 'body', text: error.message }
        : undefined,
  });
  const changeFacts = async (change: FactChange) => {
    setFacts(await withChange(facts(), change, () => getChoices(repo, 'pulls')));
    draft.changed();
  };
  const chooseReviewers = async (names: string[]) => {
    const { writers } = await getChoices(repo, 'pulls');
    setReviewers(writers.filter(({ account }) => account && names.includes(account)));
    draft.changed();
  };
  return (
    <div class="issue-page">
      <Show when={data.may.manage}>
        <aside class="issue-beside" aria-label={d.facts}>
          <dl class="issue-facts">
            <Fact
              name={t.reviewers}
              shown
              busy={false}
              chooser={
                <Chooser
                  label={t.chooseReviewers}
                  named="by-label"
                  class="icon-button"
                  align="end"
                  button={<WritingIcon name="pencil" />}
                  many
                  chosen={reviewers().flatMap(({ account }) => account ?? [])}
                  load={() =>
                    optionsOf(
                      repo,
                      'writers',
                      personOption,
                      reviewers(),
                      (one) => !isMe(one),
                      'pulls',
                    )
                  }
                  onChoose={(names) => void chooseReviewers(names)}
                  none={t.nobodyToAsk}
                />
              }
            >
              <Show when={reviewers().length > 0} fallback={<span class="muted">{f.nobody}</span>}>
                <ul class="fact-people">
                  <For each={reviewers()} keyed={(one) => one.account}>
                    {(one) => (
                      <li>
                        <Person of={one()} cell />
                      </li>
                    )}
                  </For>
                </ul>
              </Show>
            </Fact>
          </dl>
          <Facts repo={repo} of={facts()} may onChange={changeFacts} list="pulls" />
        </aside>
      </Show>
      <form class="writing-form new-issue issue-main" ref={draft.keep} onSubmit={submit} novalidate>
        <DraftNote draft={draft} />
        <FormError text={at('form')} />
        <TextField name="title" label={t.titleLabel} value={data.title} error={at('title')} />
        <MarkdownEditor
          repo={repo}
          name="body"
          label={t.text}
          value={data.body}
          placeholder={t.textPlaceholder}
          busy={busy()}
          error={at('body')}
        />
        <label class="choice">
          <input type="checkbox" name="draft" />
          <span>
            <strong>{t.asDraft}</strong>
            <span class="hint">{t.asDraftAbout}</span>
          </span>
        </label>
        <Show when={isFork()}>
          <label class="choice">
            <input type="checkbox" name="maintainers" checked={data.maintainers_may_edit} />
            <span>
              <strong>{t.maintainers}</strong>
              <span class="hint">{t.maintainersAbout({ branch: data.head_branch })}</span>
            </span>
          </label>
        </Show>
        <Show when={data.needs_sharing}>
          <div class="field">
            <label class="choice">
              <input
                type="checkbox"
                name="share"
                aria-invalid={at('share') ? 'true' : undefined}
                aria-describedby="share-note"
              />
              <span>
                <strong>{t.share}</strong>
                <span class="hint">
                  {t.shareAbout({ from: `${data.head_owner}/${data.head_repository}` })}
                </span>
              </span>
            </label>
            <div class="note" id="share-note" role="alert">
              <Show when={at('share')}>
                <p class="error">
                  <Icon name="issue" />
                  {at('share')}
                </p>
              </Show>
            </div>
          </div>
        </Show>
        <div class="writing-end">
          <SendButton busy={busy()}>{t.create}</SendButton>
        </div>
      </form>
    </div>
  );
}

function readPeople(text: string | undefined): Someone[] {
  try {
    const people = JSON.parse(text ?? '') as Someone[];
    return Array.isArray(people) ? people : [];
  } catch {
    return [];
  }
}
