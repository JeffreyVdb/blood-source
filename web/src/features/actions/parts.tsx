import type { JSX } from '@solidjs/web';
import { For, Show } from 'solid-js';
import * as t from '#texts/actions-words';
import type { Repo } from '../../api/shapes';
import type { JobLine, RunLine, Wait } from '../../api/shapes-actions';
import { commitAddress, repoAddress, shortId } from '../../app/addresses';
import { list } from '../../app/language';
import { Icon, State } from '../../design/Icon';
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
  const labels = () => <code>{list(props.wait.labels)}</code>;
  const settings = (words: JSX.Element) => (
    <Show when={props.admin} fallback={words}>
      <a href={`${repoAddress(props.repo)}/settings/runners`}>{words}</a>
    </Show>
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
          .map(({ name }) => name);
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
        return t.waitsNoRunner({ link: settings });
      case 'no-labels':
        return t.waitsNoLabels({ labels, link: settings });
      case 'no-outside':
        return t.waitsNoOutside({ labels, link: settings });
      case 'paused':
        return t.waitsPaused({ labels, link: settings });
      case 'offline':
        return t.waitsOffline({ labels, link: settings });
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
            <code class="cut" title={name()}>
              {name()}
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

/** Paths of files, each on its line. */
export function Paths(props: { paths: string[] }) {
  return (
    <ul class="act-paths">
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
