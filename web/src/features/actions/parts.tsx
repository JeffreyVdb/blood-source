import type { JSX } from '@solidjs/web';
import { createMemo, For, Show } from 'solid-js';
import * as t from '#texts/actions-words';
import type { Repo } from '../../api/shapes';
import type { Hidden, JobLine, RunLine, Wait } from '../../api/shapes-actions';
import { commitAddress, repoAddress, shortId } from '../../app/addresses';
import { list } from '../../app/language';
import { Icon, State } from '../../design/Icon';
import { inText, Name, shown } from '../../design/Name';
import { writePlace } from '../diff/place';
import { runAddress, type Named } from './places';
import { eventInWords, type Look } from './words';
import './actions.css';

/** A state with its sign and its word. */
export function StateMark(props: { look: Look; hidden?: boolean }) {
  const look = () => props.look;
  return (
    <Show
      when={look().sign !== 'wait' && look()}
      fallback={
        <span class="state act-wait">
          <Icon name="wait" />
          <span class={{ sr: props.hidden }}>{look().word}</span>
        </span>
      }
    >
      {(look) => (
        <Show
          when={props.hidden}
          fallback={<State name={look().sign as 'passed'} word={look().word} />}
        >
          <span class="state">
            <State name={look().sign as 'passed'} word="" />
            <span class="sr">{look().word}</span>
          </span>
        </Show>
      )}
    </Show>
  );
}

/** Why something waits, and what to do about it. */
export function Waiting(props: {
  wait: Wait;
  repo: Named;
  jobs: JobLine[];
  /** Whoever asks can change the settings of the repository. */
  admin: boolean;
}) {
  const labels = () => ({
    count: props.wait.labels.length,
    labels: () => <code>{list(props.wait.labels.map(inText))}</code>,
  });
  /** With the labels, if there are some. */
  const labelled = (
    some: (values: ReturnType<typeof labels>) => JSX.Element,
    none: string,
  ): JSX.Element => (props.wait.labels.length > 0 ? some(labels()) : none);
  const settings = (words: JSX.Element) => (
    <a href={`${repoAddress(props.repo)}/settings/runners`}>{words}</a>
  );
  /** What is wrong, and then what whoever reads this can do about it, or whom to ask. */
  const helped = (
    why: JSX.Element,
    act: (values: { link: typeof settings }) => JSX.Element,
    ask: string,
  ) => (
    <>
      {why} {props.admin ? act({ link: settings }) : ask}
    </>
  );
  const run = () => props.wait.runs[0];
  const words = (): JSX.Element => {
    switch (props.wait.why) {
      case 'approval':
        return t.waitsApproval;
      case 'needs': {
        const { places } = props.wait;
        const names = props.jobs
          .filter(({ place }) => places.includes(place))
          .map(({ name }) => inText(name));
        return names.length > 0 ? t.waitsNeeds({ names: list(names) }) : t.waitsSoon;
      }
      case 'run-group':
      case 'group': {
        const number = run();
        return number === undefined
          ? t.waitsGroup
          : t.waitsRun({
              number: String(number),
              link: (words) => <a href={runAddress(props.repo, number)}>{words}</a>,
            });
      }
      case 'matrix':
        return t.waitsMatrix;
      case 'no-runner':
        return helped(t.waitsNoRunner, t.doNoRunner, t.askNoRunner);
      case 'no-labels':
        return helped(labelled(t.waitsNoLabels, t.waitsNoneFits), t.doNoLabels, t.askNoLabels);
      case 'no-outside':
        return helped(
          labelled(t.waitsNoOutside, t.waitsNoneOutside),
          t.doNoOutside,
          t.askNoOutside,
        );
      case 'paused':
        return helped(labelled(t.waitsPaused, t.waitsAllPaused), t.doPaused, t.askPaused);
      case 'offline':
        return helped(labelled(t.waitsOffline, t.waitsAllOffline), t.doOffline, t.askOffline);
      case 'turn':
        return t.waitsTurn;
      default:
        return t.waitsSoon;
    }
  };
  return <>{words()}</>;
}

/** What caused a run, and where. */
export function Cause(props: { repo: Repo; run: RunLine }) {
  const run = () => props.run;
  const isMerge = () => run().event.startsWith('pull_request');
  return (
    <>
      <span>{eventInWords(run().event)}</span>
      <Show when={run().issue}>
        {(number) => (
          <a href={`${repoAddress(props.repo)}/${isMerge() ? 'pulls' : 'issues'}/${number()}`}>
            #{number()}
          </a>
        )}
      </Show>
      <Show when={run().branch ?? run().tag}>
        {(name) => (
          <span class="act-ref">
            <Icon name={run().branch ? 'branch' : 'tag'} />
            <code class="cut" title={shown(name())}>
              <Name of={name()} />
            </code>
          </span>
        )}
      </Show>
      <Show when={run().commit}>
        {(id) => (
          <a class="num" href={commitAddress(props.repo, id())}>
            <code>{shortId(id())}</code>
          </a>
        )}
      </Show>
    </>
  );
}

const HIDDEN: Record<Hidden['why'], string> = {
  many: t.hiddenMany,
  slow: t.hiddenSlow,
  busy: t.hiddenBusy,
  large: t.hiddenLarge,
  unknown: t.hiddenUnknown,
};

/** Paths of files, each on its line. Those whose change is not on the page say why, and lead to it. */
export function Paths(props: { paths: string[]; hidden?: Hidden[]; changes?: string }) {
  const hidden = createMemo(() => new Map(props.hidden?.map(({ path, why }) => [path, why])));
  const name = (path: string) => (
    <code>
      <Name of={path} />
    </code>
  );
  return (
    <ul class="act-paths">
      <For each={props.paths}>
        {(path) => (
          <li>
            <Show when={hidden().get(path)} fallback={name(path)}>
              {(why) => (
                <>
                  <Show when={props.changes} fallback={name(path)}>
                    {(to) => <a href={to() + writePlace({ path })}>{name(path)}</a>}
                  </Show>{' '}
                  <span class="muted">{HIDDEN[why()] ?? HIDDEN.unknown}</span>
                </>
              )}
            </Show>
          </li>
        )}
      </For>
    </ul>
  );
}
