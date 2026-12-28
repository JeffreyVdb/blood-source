import {
  createEffect,
  createSignal,
  flush,
  lazy,
  Loading,
  onCleanup,
  Show,
  untrack,
} from 'solid-js';
import * as t from '#texts/actions-approval';
import type { Repo } from '../../api/shapes';
import type { Hidden, RunLine } from '../../api/shapes-actions';
import type { Diff as DiffData } from '../../api/shapes-history';
import { FormError } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { toast } from '../../design/toast';
import { nameOf } from '../discussion/AvatarRow';
import { Person } from '../discussion/Person';
import { forget } from '../../api/page';
import { repoAddress } from '../../app/addresses';
import { createAct } from '../settings/act';
import { Confirm } from '../settings/parts';
import { Paths } from './parts';
import { changeRuns, ours } from './places';

const Diff = lazy(() => import('../diff/Diff').then(({ Diff }) => ({ default: Diff })));

type Causer = NonNullable<RunLine['by']>;

/** What somebody saw when they were asked whether they trust a person. */
interface Asked {
  runs: { number: number; commit: string }[];
  by: Causer;
}

const isSame = (asked: Asked, runs: RunLine[], by: Causer | null) =>
  by !== null &&
  fullName(by) === fullName(asked.by) &&
  runs.length === asked.runs.length &&
  runs.every(({ number, commit }, at) => {
    const seen = asked.runs[at];
    return seen?.number === number && seen.commit === commit;
  });

/**
 * Runs from somebody who may not write here, which wait until somebody has looked at them. They are of one
 * change, so one decision is for all. What was approved is the commit on the screen, and no other.
 */
export function Approval(props: {
  repo: Repo;
  runs: RunLine[];
  /** The files of workflows that it changes, as far as the server could say. Null if it could not at all. */
  paths: string[] | null;
  /** So many more have no place in `paths`. */
  more: number;
  /** The server could not say it for one of the runs from outside, whatever is known of the others. */
  isUnknown: boolean;
  /** Those of `paths` whose change is not in `diff`. */
  hidden?: Hidden[];
  diff?: DiffData | null;
  /** Whether whoever sees this may decide. */
  may: boolean;
  /** Where all that changes can be seen. */
  changes?: string;
  /** Beside another filled button. */
  quiet?: boolean;
}) {
  const { run, busy, error } = createAct();
  const by = () => props.runs[0]?.by ?? null;
  const [asked, setAsked] = createSignal<Asked>();
  const [isSending, setSending] = createSignal(false);
  const [hasChanged, setChanged] = createSignal(false);
  /** One of them has secrets and may write, once it runs: the workflow is that of the base branch. */
  const isInside = () => props.runs.some(({ outside }) => !outside);
  /** An issue or a comment changes nothing here, but can cause a run. */
  const title = () => {
    if (props.changes) return props.may ? t.title : t.titleOthers;
    return props.may ? t.titleRun : t.titleRunOthers;
  };
  const askForTrust = (by: Causer) => {
    setChanged(false);
    setSending(false);
    setAsked({ runs: props.runs.map(({ number, commit }) => ({ number, commit })), by });
  };
  // Whoever is asked has seen this commit. If there is another one meanwhile, the question is over.
  createEffect(
    () => {
      const now = asked();
      return now !== undefined && !isSending() && !isSame(now, props.runs, by());
    },
    (isOver) => {
      if (!isOver) return;
      setAsked(undefined);
      setChanged(true);
      flush();
      heading.focus();
    },
  );
  // What waited can be gone altogether, and this with it. Then the place to say so is gone too.
  const place = window.location.pathname;
  onCleanup(() => {
    const isAsking = untrack(() => asked() && !isSending());
    if (isAsking && window.location.pathname === place) toast(t.changed);
  });
  let heading!: HTMLHeadingElement;
  const trust = async ({ runs }: Asked) => {
    setSending(true);
    try {
      await approve(runs, true);
    } catch (error) {
      setSending(false);
      throw error;
    }
  };
  const approve = async (runs: Asked['runs'], trust: boolean) => {
    const { repo } = props;
    try {
      // All together: if one of them cannot be approved, none is, and nobody is trusted.
      await changeRuns(repo, 'POST', `${ours(repo)}/approvals`, {
        runs: runs.map(({ number, commit }) => ({ number, commit })),
        trust,
      });
    } catch (error) {
      // Mostly there is another commit by now, and the page shows the old one.
      void forget(repoAddress(repo));
      throw error;
    }
  };
  return (
    <>
      <section class="sheet act-approval" aria-labelledby="approval">
        <header>
          <h2 id="approval" class="act-asks" tabindex="-1" ref={heading}>
            <Icon name="wait" />
            {title()}
          </h2>
        </header>
        <div class="panel stack">
          <p class="prose">
            <Show when={by()} fallback={isInside() ? t.insideNobody : t.aboutNobody}>
              {(by) =>
                (isInside() ? t.aboutInside : t.about)({ person: () => <Person of={by()} /> })
              }
            </Show>
          </p>
          <Show when={props.isUnknown}>
            <p class="notice">
              <Icon name="issue" />
              <span>{props.paths ? t.unknownSome : t.unknownFiles}</span>
            </p>
          </Show>
          <Show when={props.paths}>
            {(paths) => (
              <Show
                when={paths().length > 0}
                fallback={
                  <Show when={!props.isUnknown}>
                    <p class="prose">{t.noFiles}</p>
                  </Show>
                }
              >
                <div>
                  <p>
                    <strong>{t.changesFiles({ count: paths().length + props.more })}</strong>
                  </p>
                  <Paths paths={paths()} hidden={props.hidden} changes={props.changes} />
                  <Show when={props.more > 0}>
                    <p>
                      <strong>{t.moreFiles({ count: props.more })}</strong>
                    </p>
                  </Show>
                </div>
              </Show>
            )}
          </Show>
          <Show when={props.hidden?.length}>
            {(count) => (
              <p class="notice">
                <Icon name="issue" />
                <span>{t.hidden({ count: count() + props.more })}</span>
              </p>
            )}
          </Show>
          <Show when={props.changes}>
            {(to) => <p>{t.seeAll({ link: (words) => <a href={to()}>{words}</a> })}</p>}
          </Show>
          <Show when={props.may} fallback={<p class="muted">{t.onlyWriters}</p>}>
            <div class="choices">
              <button
                class={['button', { quiet: props.quiet }]}
                type="button"
                aria-busy={busy('once') ? 'true' : 'false'}
                onClick={() => {
                  setChanged(false);
                  void run('once', () => approve(props.runs, false), t.approved);
                }}
              >
                <Icon name={busy('once') ? 'wait' : 'check'} />
                {t.once}
              </button>
              <Show when={by()?.account ? by() : null}>
                {(by) => (
                  <button class="button quiet" type="button" onClick={() => askForTrust(by())}>
                    {t.always({ person: fullName(by()) })}
                  </button>
                )}
              </Show>
            </div>
            <p class="hint prose">{t.trustAbout}</p>
          </Show>
          <FormError text={hasChanged() ? t.changed : error()} />
        </div>
      </section>
      <Show when={asked()} keyed>
        {(asked) => (
          <Confirm
            title={t.trustTitle({ person: fullName(asked.by) })}
            action={t.trust}
            act={() => trust(asked)}
            done={t.approved}
            onClose={() => setAsked(undefined)}
          >
            <p>{t.trustWhat({ person: fullName(asked.by) })}</p>
            <p>{t.trustBack}</p>
          </Confirm>
        )}
      </Show>
      <Show when={props.diff?.files.length ? props.diff : null}>
        {(diff) => (
          <Loading fallback={null}>
            <Diff repo={props.repo} diff={diff()} ignoresSpace={false} isPart />
          </Loading>
        )}
      </Show>
    </>
  );
}

/** Anybody can call themselves anything, but only one has this account. */
const fullName = (one: Causer) =>
  one.account && nameOf(one) !== one.account ? `${nameOf(one)} (${one.account})` : nameOf(one);
