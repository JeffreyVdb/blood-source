import type { JSX } from '@solidjs/web';
import { createSignal, For, Show } from 'solid-js';
import * as fields from '#texts/fields';
import * as t from '#texts/merging';
import type { Check, MergeData, Obstacle } from '../../api/shapes-merges';
import { commitAddress, shortId } from '../../app/addresses';
import { createForm } from '../../app/form';
import { listInWords } from '../../app/language';
import { Dialog } from '../../design/Dialog';
import { FormError, SendButton, TextField } from '../../design/Field';
import { State, type StateName } from '../../design/Icon';
import { Time } from '../../design/Time';
import { toast } from '../../design/toast';
import { changeIn, forgejo, ours } from '../discussion/api';
import { nameOf } from '../discussion/AvatarRow';
import { Person } from '../discussion/Person';
import { createAct } from '../settings/act';
import { ActButton } from '../settings/parts';
import { headName } from './addresses';
import { LOOKS } from './Glance';
import { MergeForm } from './MergeForm';
import { offerOf, quoted, standingOf, type Standing } from './standing';

type Method = 'POST' | 'PUT' | 'DELETE' | 'PATCH';

const HEADINGS: Record<Standing, string> = {
  merged: t.isMerged,
  closed: t.isClosed,
  merging: t.isMerging,
  'no-branch': t.cannotNow,
  'no-base': t.cannotNow,
  draft: t.isDraft,
  conflict: t.cannotNow,
  nothing: t.nothingLeft,
  unknown: t.isLooking,
  blocked: t.hasToWait,
  ready: t.isReady,
};

/** Why it does not follow its branch, by the code of the server. */
const PAUSES: Record<string, string> = {
  'head-private': t.pausedPrivate,
  'head-stays-private': t.pausedForGood,
  'head-unreadable': t.pausedUnreadable,
};

/** Says whether it can be merged, what is missing, and lets those who may do something about it. */
export function MergeBox(props: { data: MergeData }) {
  const { run, busy, error } = createAct();
  const [isByHand, setByHand] = createSignal(false);
  const repo = () => props.data.repo;
  const merge = () => props.data.merge;
  const merging = () => props.data.merging;
  const standing = () => standingOf(props.data);
  const isOpen = () => merge().state === 'open';
  const pull = () => `${forgejo(repo())}/pulls/${merge().number}`;
  const act = (key: string, method: Method, path: string, body?: object) => {
    const of = repo();
    return run(key, () => changeIn(of, method, path, body));
  };
  const branch = (method: 'POST' | 'DELETE') =>
    act('branch', method, `${ours(repo())}/pulls/${merge().number}/branch`);
  const share = (method: 'PUT' | 'DELETE') =>
    act('share', method, `${ours(repo())}/pulls/${merge().number}/shared-head`);
  const head = () => headName(repo(), merge().head);

  return (
    <section class="sheet merge-box" aria-labelledby="merging">
      <header>
        <h2 class="title" id="merging" tabindex="-1">
          {HEADINGS[standing()]}
        </h2>
      </header>
      <ul class="merge-points">
        <Show when={merge().merged}>
          {(merged) => (
            <Point look="passed">
              <p>
                {t.mergedBy({
                  person: () => <Person of={merged().by} />,
                  time: () => <Time at={merged().at} />,
                  base: () => <code>{merge().base}</code>,
                })}
              </p>
              <Show when={merged().commit}>
                {(id) => (
                  <p>
                    <a href={commitAddress(repo(), id())}>
                      {t.toCommit({ id: () => <code>{shortId(id())}</code> })}
                    </a>
                  </p>
                )}
              </Show>
            </Point>
          )}
        </Show>
        <Show when={standing() === 'merging'}>
          <Point look="running">
            <p>{t.mergingAbout}</p>
          </Point>
        </Show>
        <Show when={isOpen() && !merge().merging}>
          <Show when={merge().base_tip === null}>
            <Point look="failed">
              <p>{t.baseGone({ base: () => <code>{merge().base}</code> })}</p>
            </Point>
          </Show>
          <Show when={merge().draft}>
            <Point
              look="running"
              end={
                <Show when={props.data.may.change}>
                  <ActButton
                    busy={busy('ready')}
                    onClick={() => void act('ready', 'PATCH', pull(), { title: merge().title })}
                  >
                    {t.makeReady}
                  </ActButton>
                </Show>
              }
            >
              <p>{t.draftAbout}</p>
            </Point>
          </Show>
          <Show when={merge().head.paused}>
            {(code) => (
              <Point
                look="running"
                end={
                  <Show when={merging().may_share_head}>
                    <ActButton busy={busy('share')} onClick={() => void share('PUT')}>
                      {t.shareHead}
                    </ActButton>
                  </Show>
                }
              >
                <p>{PAUSES[code()] ?? t.paused}</p>
                <Show when={merging().may_share_head}>
                  <p class="muted">{t.shareHeadAbout({ branch: () => <code>{head()}</code> })}</p>
                </Show>
              </Point>
            )}
          </Show>
          <Show when={merging().may_unshare_head}>
            <Point
              look="skipped"
              end={
                <ActButton busy={busy('share')} onClick={() => void share('DELETE')}>
                  {t.unshareHead}
                </ActButton>
              }
            >
              <p>{t.isShared}</p>
            </Point>
          </Show>
          <Fit data={props.data} />
          <Checks data={props.data} />
          <Reviews data={props.data} />
          <For each={merging().obstacles.filter(({ kind }) => kind === 'files')}>
            {(obstacle) => (
              <Point look="failed">
                <p>{t.protectedFiles({ count: obstacle.names.length })}</p>
                <Paths paths={obstacle.names} />
              </Point>
            )}
          </For>
          <For each={merging().obstacles.filter(({ kind }) => kind === 'dependencies')}>
            {(obstacle) => (
              <Point look="running">
                <p>{t.waitsForOthers({ count: obstacle.needs })}</p>
              </Point>
            )}
          </For>
          <For each={merging().obstacles.filter(({ kind }) => kind === 'signatures')}>
            {(obstacle) => (
              <Point look="failed">
                <p>
                  {t.unsigned({
                    count: obstacle.needs,
                    base: () => <code>{merge().base}</code>,
                    commit: () => (
                      <a href={commitAddress(props.data.repo, obstacle.names[0] ?? '')}>
                        <code>{shortId(obstacle.names[0] ?? '')}</code>
                      </a>
                    ),
                  })}
                </p>
              </Point>
            )}
          </For>
          <For each={merging().obstacles.filter(({ kind }) => kind === 'too-many-commits')}>
            {(obstacle) => (
              <Point look="failed">
                <p>
                  {t.tooManyToCheck({
                    count: obstacle.needs,
                    base: () => <code>{merge().base}</code>,
                  })}
                </p>
              </Point>
            )}
          </For>
          <Show when={props.data.may.merge && merging().obstacles.some(isNotAllowed)}>
            <Point look="failed">
              <p>{t.notAllowed({ base: () => <code>{merge().base}</code> })}</p>
            </Point>
          </Show>
          <Behind data={props.data} busy={busy} act={act} />
          <Show when={merging().asked}>
            {(asked) => (
              <Point
                look="running"
                end={
                  <Show when={props.data.may.cancel}>
                    <ActButton
                      busy={busy('cancel')}
                      onClick={() => void act('cancel', 'DELETE', `${pull()}/merge`)}
                    >
                      {t.takeBack}
                    </ActButton>
                  </Show>
                }
              >
                <p>
                  {t.mergesByItself({
                    person: () => <Person of={asked().by} />,
                    time: () => <Time at={asked().at} />,
                  })}
                </p>
              </Point>
            )}
          </Show>
        </Show>
        <Show
          when={merge().head.gone || merging().may_delete_branch || merging().may_restore_branch}
        >
          <Point
            look="skipped"
            end={
              <>
                <Show when={merging().may_delete_branch}>
                  <ActButton busy={busy('branch')} onClick={() => void branch('DELETE')}>
                    {t.deleteBranch}
                  </ActButton>
                </Show>
                <Show when={merging().may_restore_branch}>
                  <ActButton busy={busy('branch')} onClick={() => void branch('POST')}>
                    {t.restoreBranch}
                  </ActButton>
                </Show>
              </>
            }
          >
            <p>
              {(merge().head.gone
                ? isOpen()
                  ? t.branchGoneOpen
                  : t.branchGone
                : t.branchNotNeeded)({ branch: () => <code>{head()}</code> })}
            </p>
          </Point>
        </Show>
      </ul>
      <div class="merge-act">
        <FormError text={error()} />
        <MergeForm data={props.data} offer={offerOf(props.data)} />
        <Show when={isOpen() && !props.data.may.merge}>
          <p class="muted">{t.onlyWriters}</p>
        </Show>
        <Show when={isOpen() && props.data.may.merge && merging().by_hand && !merge().merging}>
          <p>
            <button class="as-link" type="button" onClick={() => setByHand(true)}>
              {t.wasByHand}
            </button>
          </p>
        </Show>
      </div>
      <Show when={isByHand()}>
        <ByHand
          base={merge().base}
          act={(commit) =>
            changeIn(repo(), 'POST', `${pull()}/merge`, {
              Do: 'manually-merged',
              merge_commit_id: commit,
            })
          }
          onClose={() => setByHand(false)}
        />
      </Show>
    </section>
  );
}

const isNotAllowed = ({ kind }: Obstacle) => kind === 'not-allowed';

/** One thing that matters for merging: its state as a shape, in words, and what to do about it. */
function Point(props: { look: StateName; children: JSX.Element; end?: JSX.Element }) {
  return (
    <li>
      <State name={props.look} word="" />
      <div class="merge-point">{props.children}</div>
      <div class="merge-point-end">{props.end}</div>
    </li>
  );
}

function Paths(props: { paths: string[] }) {
  return (
    <ul class="merge-paths">
      <For each={props.paths}>
        {(path) => (
          <li>
            <code>
              <bdi>{path}</bdi>
            </code>
          </li>
        )}
      </For>
    </ul>
  );
}

/** Whether the two branches can be put together. */
function Fit(props: { data: MergeData }) {
  const merge = () => props.data.merge;
  const base = () => <code>{merge().base}</code>;
  const fit = () => props.data.merging.fit;
  /** What to type, with names that a shell takes as they are. */
  const commands = () =>
    [
      `git fetch origin ${quoted(merge().base)}`,
      `git switch ${quoted(merge().head.branch)}`,
      `git merge ${quoted(`origin/${merge().base}`)}`,
    ].join('\n');
  return (
    <Show when={merge().base_tip !== null}>
      <Show when={fit() === 'clean'}>
        <Point look="passed">
          <p>{t.fits({ base })}</p>
        </Point>
      </Show>
      <Show when={fit() === 'unknown'}>
        <Point look="running">
          <p>{t.looking({ base })}</p>
        </Point>
      </Show>
      <Show when={fit() === 'nothing'}>
        <Point look="skipped">
          <p>{t.nothingAbout({ base })}</p>
        </Point>
      </Show>
      <Show when={fit() === 'conflict'}>
        <Point look="failed">
          <p>{t.conflicts({ base, count: props.data.merging.conflicts.length })}</p>
          <Paths paths={props.data.merging.conflicts} />
          <details>
            <summary>{t.howToSolve}</summary>
            <p>{t.solveAbout}</p>
            <pre class="merge-commands" tabindex="0">
              {commands()}
            </pre>
          </details>
        </Point>
      </Show>
    </Show>
  );
}

const LOOK_OF: Record<string, StateName> = {
  ...LOOKS,
  error: 'failed',
  skipped: 'skipped',
};
const WORDS: Record<string, string> = {
  success: t.checkPassed,
  warning: t.checkWarned,
  pending: t.checkRunning,
  failure: t.checkFailed,
  error: t.checkBroken,
  skipped: t.checkSkipped,
};

/** What machines said about the last commit, and what a rule still waits for. */
function Checks(props: { data: MergeData }) {
  const checks = () => props.data.checks;
  const awaited = () =>
    props.data.merging.obstacles
      .filter(({ kind }) => kind === 'checks')
      .flatMap(({ names }) => names)
      .filter((name) => !checks().items.some(({ context }) => context === name));
  const passed = () =>
    checks().items.filter(({ state }) => state === 'success' || state === 'warning').length;
  const words = () => {
    const values = { passed: passed(), count: checks().items.length };
    const { state } = checks();
    if (state === 'failure') return t.checksFailed(values);
    if (state === 'pending') return t.checksRunning(values);
    return state === 'warning' ? t.checksWarned : t.checksPassed(values);
  };
  /** Those that need somebody come first. */
  const sorted = () => {
    const order = ['failure', 'error', 'pending', 'warning', 'skipped', 'success'];
    return checks().items.toSorted((a, b) => order.indexOf(a.state) - order.indexOf(b.state));
  };
  return (
    <>
      <Show when={checks().state}>
        {(state) => (
          <Point look={LOOK_OF[state()] ?? 'skipped'}>
            <details open={state() !== 'success'}>
              <summary>{words()}</summary>
              <ul class="merge-checks">
                <For each={sorted()} keyed={(check) => check.context}>
                  {(check) => <CheckLine check={check()} />}
                </For>
              </ul>
            </details>
          </Point>
        )}
      </Show>
      <Show when={awaited().length > 0}>
        <Point look="running">
          <p>{t.checksMissing({ count: awaited().length, names: listInWords(awaited()) })}</p>
        </Point>
      </Show>
    </>
  );
}

/** Only an address of the web is a link. Whoever reports a check can write anything there. */
const webAddress = (url: string) => {
  try {
    const { protocol, href } = new URL(url, window.location.origin);
    return protocol === 'https:' || protocol === 'http:' ? href : undefined;
  } catch {
    return undefined;
  }
};

function CheckLine(props: { check: Check }) {
  const to = () => (props.check.url ? webAddress(props.check.url) : undefined);
  return (
    <li>
      <State
        name={LOOK_OF[props.check.state] ?? 'skipped'}
        word={WORDS[props.check.state] ?? props.check.state}
      />
      <span class="check-name">
        <Show when={to()} fallback={<strong dir="auto">{props.check.context}</strong>}>
          {(to) => (
            <a href={to()} rel="noreferrer" dir="auto">
              {props.check.context}
            </a>
          )}
        </Show>
        <Show when={props.check.description}>
          <span class="muted small" dir="auto">
            {props.check.description}
          </span>
        </Show>
      </span>
    </li>
  );
}

/** What people said, as far as it counts for merging. */
function Reviews(props: { data: MergeData }) {
  const obstacle = (kind: Obstacle['kind']) =>
    props.data.merging.obstacles.find((one) => one.kind === kind);
  const saying = (state: 'approved' | 'changes' | 'waiting') =>
    listInWords(
      props.data.reviewers
        .filter((one) => one.state === state && !one.stale)
        .map(({ person }) => nameOf(person)),
    );
  return (
    <>
      <Show
        when={obstacle('approvals')}
        fallback={
          <Show when={saying('approved')}>
            {(names) => (
              <Point look="passed">
                <p>{t.approvedBy({ names: names() })}</p>
              </Point>
            )}
          </Show>
        }
      >
        {(missing) => (
          <Point look="running">
            <p>{t.approvals({ has: missing().has, count: missing().needs })}</p>
          </Point>
        )}
      </Show>
      <Show when={obstacle('changes') ?? (saying('changes') || undefined)}>
        <Point look="failed">
          <p>{saying('changes') ? t.changesBy({ names: saying('changes') }) : t.changesAsked}</p>
        </Point>
      </Show>
      <Show when={obstacle('reviews')}>
        <Point look="running">
          <p>{saying('waiting') ? t.reviewsBy({ names: saying('waiting') }) : t.reviewsOpen}</p>
        </Point>
      </Show>
    </>
  );
}

/** The branch lacks commits that its base has got since. */
function Behind(props: {
  data: MergeData;
  busy: (key: string) => boolean;
  act: (key: string, method: 'POST', path: string) => Promise<void>;
}) {
  const merge = () => props.data.merge;
  const merging = () => props.data.merging;
  const hasTo = () => merging().obstacles.some(({ kind }) => kind === 'behind');
  const styles = () => {
    const { may_rebase: may, update } = merging();
    if (!may) return ['merge'] as const;
    return update === 'rebase' ? (['rebase', 'merge'] as const) : (['merge', 'rebase'] as const);
  };
  const update = (style: 'merge' | 'rebase') =>
    props.act(
      `update-${style}`,
      'POST',
      `${forgejo(props.data.repo)}/pulls/${merge().number}/update?style=${style}`,
    );
  const isAny = () => props.busy('update-merge') || props.busy('update-rebase');
  return (
    <Show when={merge().behind > 0 || hasTo()}>
      <Point
        look={hasTo() ? 'failed' : 'skipped'}
        end={
          <Show when={merging().may_update && merge().behind > 0 && merging().fit !== 'conflict'}>
            <For each={styles()}>
              {(style) => (
                <ActButton
                  busy={props.busy(`update-${style}`)}
                  onClick={() => !isAny() && void update(style)}
                >
                  {style === 'merge' ? t.updateByMerge : t.updateByRebase}
                </ActButton>
              )}
            </For>
          </Show>
        }
      >
        <p>
          {(hasTo() ? t.behindRule : t.behind)({
            count: merge().behind,
            base: () => <code>{merge().base}</code>,
          })}
        </p>
      </Point>
    </Show>
  );
}

function ByHand(props: {
  base: string;
  act: (commit: string) => Promise<unknown>;
  onClose: () => void;
}) {
  const { busy, at, submit } = createForm<'merge-commit'>({
    check: (values) =>
      /^[0-9a-f]{40}([0-9a-f]{24})?$/i.test(values['merge-commit'].trim())
        ? undefined
        : { at: 'merge-commit', text: t.enterCommit },
    send: async (values) => {
      const { act, onClose } = props;
      await act(values['merge-commit'].trim());
      onClose();
      toast(t.merged);
    },
  });
  return (
    <Dialog title={t.byHandTitle} onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <p>{t.byHandAbout({ base: () => <code>{props.base}</code> })}</p>
        <TextField
          name="merge-commit"
          label={t.commitId}
          hint={t.commitIdHint}
          error={at('merge-commit')}
          exact
        />
        <div class="choices">
          <SendButton busy={busy()}>{t.markMerged}</SendButton>
          <button class="button quiet" type="button" onClick={() => props.onClose()}>
            {fields.cancel}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
