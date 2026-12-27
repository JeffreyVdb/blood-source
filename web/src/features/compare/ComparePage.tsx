import * as commits from '#texts/commits';
import * as t from '#texts/compare';
import * as changes from '#texts/diff';
import { createSignal, Show } from 'solid-js';
import { usePatience } from '../../api/patient';
import type { CompareData, CompareSide } from '../../api/shapes-history';
import { commitAddress, encodePath, pointName, repoAddress, shortId } from '../../app/addresses';
import { useActions } from '../../app/actions';
import { Answered } from '../../app/Answered';
import { Awaited } from '../../app/Awaited';
import { Page } from '../../app/Page';
import { useSession } from '../../app/session';
import { usePage } from '../../app/use-page';
import { Icon } from '../../design/Icon';
import { CodeShape } from '../../design/Shape';
import { CommitRows } from '../commits/CommitRows';
import { Diff } from '../diff/Diff';
import { RefSwitcher } from '../repository/RefSwitcher';
import '../commits/history.css';
import './compare.css';

/** `/{owner}/{repo}/compare/{base}...{head}`, and with two dots */
export default function ComparePage() {
  const page = usePage<CompareData>();
  return (
    <Answered page={page()} waiting={<CodeShape title={t.title} />}>
      {(data) => <Compare data={data()} />}
    </Answered>
  );
}

const FEW = 10;

const ABOUT = {
  base: { branch: t.baseBranch, tag: t.baseTag, commit: t.baseCommit, other: t.baseOther },
  head: { branch: t.headBranch, tag: t.headTag, commit: t.headCommit, other: t.headOther },
};

function Compare(props: { data: CompareData }) {
  const { session } = useSession();
  const repo = () => props.data.repo;
  const base = () => nameOf(props.data.base);
  const head = () => nameOf(props.data.head);
  // Both names are always written: a server may refuse an address that ends with dots.
  const address = (from: string, to: string, isDirect = props.data.direct) =>
    `${repoAddress(repo())}/compare/${encodePath(from)}${isDirect ? '..' : '...'}${encodePath(to)}`;
  const isKnown = () => Boolean(props.data.base.point && props.data.head.point);
  const isApart = () => isKnown() && !props.data.merge_base && !props.data.direct;
  const isSame = () => props.data.base.point?.commit === props.data.head.point?.commit;
  const swapped = () => address(props.data.head.text, props.data.base.text);
  /** Where a merge request of the two begins. Only branches can be merged, and only what is new. */
  const mergeable = () => {
    const { base, head, ahead } = props.data;
    const isBranches = base.point?.kind === 'branch' && head.point?.kind === 'branch';
    if (!repo().has.merge_requests || repo().archived || !isBranches || !ahead) return undefined;
    if (session().state !== 'person') return undefined;
    const query = new URLSearchParams({ base: base.point!.name, head: head.point!.name });
    return `${repoAddress(repo())}/pulls/new?${query}`;
  };
  const later = usePatience(
    () => props.data,
    ({ complete, diff }) => !complete || (isKnown() && !isApart() && !isSame() && !diff),
  );
  const [all, setAll] = createSignal(false);
  const names = {
    head: () => <strong>{head()}</strong>,
    base: () => <strong>{base()}</strong>,
  };
  const commitLink = (id: string) => (
    <a href={commitAddress(repo(), id)}>
      <code>{shortId(id)}</code>
    </a>
  );
  const rows = () => (all() ? props.data.commits : props.data.commits.slice(0, FEW));

  useActions(() => [
    {
      words: t.swap,
      group: t.group,
      keys: 's',
      to: swapped(),
    },
  ]);

  return (
    <Page title={t.titleOf({ head: head(), base: base() })} heading="hidden">
      <div class="compare-tools">
        <RefSwitcher
          repo={repo()}
          point={props.data.base.point ?? undefined}
          words={props.data.base.text}
          label={t.base}
          about={ABOUT.base}
          to={({ name }) => address(name, props.data.head.text)}
        />
        <a class="icon-button swap" href={swapped()} title={t.swap}>
          <Icon name="arrow" />
          <span class="sr">{t.swap}</span>
        </a>
        <RefSwitcher
          repo={repo()}
          point={props.data.head.point ?? undefined}
          words={props.data.head.text}
          label={t.head}
          about={ABOUT.head}
          keys="e"
          to={({ name }) => address(props.data.base.text, name)}
        />
        <Show when={isKnown() && !isSame()}>
          <nav class="segments" aria-label={t.what}>
            <a
              href={address(props.data.base.text, props.data.head.text, false)}
              aria-current={props.data.direct ? undefined : 'true'}
              title={t.sincePartedTitle}
            >
              {t.sinceParted}
            </a>
            <a
              href={address(props.data.base.text, props.data.head.text, true)}
              aria-current={props.data.direct ? 'true' : undefined}
              title={t.endsTitle}
            >
              {t.ends}
            </a>
          </nav>
        </Show>
        <Show when={mergeable()}>
          {(to) => (
            <a class="button compare-merge" href={to()}>
              <Icon name="pull" />
              {t.newMerge}
            </a>
          )}
        </Show>
      </div>
      <Show
        when={isKnown()}
        fallback={
          <>
            <Unknown side={props.data.base} />
            <Show when={props.data.head.text !== props.data.base.text}>
              <Unknown side={props.data.head} />
            </Show>
          </>
        }
      >
        <Show
          when={!isSame()}
          fallback={
            <p class="lead prose compare-nothing">
              {t.same({ commit: () => commitLink(props.data.head.point?.commit ?? '') })}
            </p>
          }
        >
          <p class="compare-words">
            {props.data.ahead ? t.ahead({ count: props.data.ahead, ...names }) : t.notAhead(names)}
            <Show when={props.data.behind}>
              {' '}
              {t.behind({ count: props.data.behind, base: names.base })}
            </Show>
            <Show when={props.data.merge_base}>
              {(id) => <> {t.parted({ commit: () => commitLink(id()) })}</>}
            </Show>
          </p>
          <Show when={isApart()}>
            <div class="notice compare-notice">
              <Icon name="issue" />
              <p>
                {t.apart({
                  strong: (words) => <strong>{words}</strong>,
                  ends: (words) => (
                    <a href={address(props.data.base.text, props.data.head.text, true)}>{words}</a>
                  ),
                })}
              </p>
            </div>
          </Show>
          <Show when={props.data.commits.length > 0}>
            <section class="compare-commits" aria-label={commits.title}>
              <CommitRows repo={repo()} rows={rows()} />
              <Show when={!all() && props.data.commits.length > FEW}>
                <button class="button quiet" type="button" onClick={() => setAll(true)}>
                  {props.data.more
                    ? t.showLast({ count: props.data.commits.length })
                    : t.showAll({ count: props.data.commits.length })}
                </button>
              </Show>
              <Show when={all() && props.data.more}>
                <p class="muted">
                  {t.last({ known: props.data.commits.length, count: props.data.ahead })}
                </p>
              </Show>
            </section>
          </Show>
          <Show when={!props.data.complete}>
            <p class="muted" role="status">
              <Awaited later={later}>{commits.finding}</Awaited>
            </p>
          </Show>
          <Show when={!isApart()}>
            <Show
              when={props.data.diff}
              fallback={
                <p class="muted" role="status">
                  <Awaited later={later}>{changes.finding}</Awaited>
                </p>
              }
            >
              {(diff) => (
                <Show
                  when={diff().total > 0}
                  fallback={
                    <p class="lead">{diff().too_large ? changes.tooMuch : nothing(props.data)}</p>
                  }
                >
                  <Diff repo={repo()} diff={diff()} ignoresSpace={props.data.ignores_space} />
                </Show>
              )}
            </Show>
          </Show>
        </Show>
      </Show>
    </Page>
  );
}

const nameOf = (side: CompareSide) => (side.point ? pointName(side.point) : side.text);

const nothing = (data: CompareData) => {
  if (data.ignores_space) return t.onlyBlanks;
  return data.ahead === 0 && !data.direct
    ? t.nothingNew({ base: nameOf(data.base), head: nameOf(data.head) })
    : t.sameFiles;
};

function Unknown(props: { side: CompareSide }) {
  return (
    <Show when={!props.side.point}>
      <p class="lead prose compare-nothing">
        {t.unknown({ name: () => <code class="address">{props.side.text}</code> })}
      </p>
    </Show>
  );
}
