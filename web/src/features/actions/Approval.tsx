import { lazy, Loading, Show } from 'solid-js';
import * as t from '#texts/actions-approval';
import type { Repo } from '../../api/shapes';
import type { RunLine } from '../../api/shapes-actions';
import type { Diff as DiffData } from '../../api/shapes-history';
import { FormError } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { nameOf } from '../discussion/AvatarRow';
import { Person } from '../discussion/Person';
import { createAct } from '../settings/act';
import { Paths } from './parts';
import { changeRuns, ours } from './places';

const Diff = lazy(() => import('../diff/Diff').then(({ Diff }) => ({ default: Diff })));

/**
 * Runs from somebody who may not write here, which wait until somebody has looked at them. They are of one
 * change, so one decision is for all. What was approved is the commit on the screen, and no other.
 */
export function Approval(props: {
  repo: Repo;
  runs: RunLine[];
  /** The files of workflows that it changes. Null if the server could not say. */
  paths: string[] | null;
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
  const approve = (trust: boolean) => {
    const { repo, runs } = props;
    return run(
      trust ? 'trust' : 'once',
      async () => {
        for (const [index, { number, commit }] of runs.entries()) {
          // To trust somebody once is enough.
          const body = { commit, trust: trust && index === 0 };
          await changeRuns(repo, 'POST', `${ours(repo)}/runs/${number}/approve`, body);
        }
      },
      t.approved,
    );
  };
  return (
    <>
      <section class="sheet act-approval" aria-labelledby="approval">
        <header>
          <h2 id="approval" class="act-asks" tabindex="-1">
            <Icon name="wait" />
            {props.may ? t.title : t.titleOthers}
          </h2>
        </header>
        <div class="panel stack">
          <p class="prose">
            <Show when={by()} fallback={t.aboutNobody}>
              {(by) => t.about({ person: () => <Person of={by()} /> })}
            </Show>
          </p>
          <Show when={props.paths} fallback={<p class="prose">{t.unknownFiles}</p>}>
            {(paths) => (
              <Show when={paths().length > 0} fallback={<p class="prose">{t.noFiles}</p>}>
                <div>
                  <p>
                    <strong>{t.changesFiles({ count: paths().length })}</strong>
                  </p>
                  <Paths paths={paths()} />
                </div>
              </Show>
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
                onClick={() => void approve(false)}
              >
                <Icon name={busy('once') ? 'wait' : 'check'} />
                {t.once}
              </button>
              <Show when={by()?.account ? by() : null}>
                {(by) => (
                  <button
                    class="button quiet"
                    type="button"
                    aria-busy={busy('trust') ? 'true' : 'false'}
                    onClick={() => void approve(true)}
                  >
                    <Show when={busy('trust')}>
                      <Icon name="wait" />
                    </Show>
                    {t.always({ person: nameOf(by()) })}
                  </button>
                )}
              </Show>
            </div>
            <p class="hint prose">{t.trustAbout}</p>
          </Show>
          <FormError text={error()} />
        </div>
      </section>
      <Show when={props.diff}>
        {(diff) => (
          <Loading fallback={null}>
            <Diff repo={props.repo} diff={diff()} ignoresSpace={false} />
          </Loading>
        )}
      </Show>
    </>
  );
}
