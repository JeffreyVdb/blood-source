import { For, Show } from 'solid-js';
import * as t from '#texts/run';
import type { Repo } from '../../api/shapes';
import type { JobLine, Remark } from '../../api/shapes-actions';
import { fileAddress, jobAddress } from './places';
import { StateMark } from './parts';
import type { Look } from './words';

const LOOKS: Record<Remark['level'], Look> = {
  failure: { sign: 'failed', word: t.levelError },
  warning: { sign: 'running', word: t.levelWarning },
  notice: { sign: 'skipped', word: t.levelNotice },
};

/** What the steps said about the code. The words are those of a program, and go into the page as text. */
export function Remarks(props: {
  repo: Repo;
  commit: string;
  number: number;
  /** The attempt that is on the screen, unless it is the last one. */
  attempt?: number;
  remarks: Remark[];
  /** Says of which job each is. */
  jobs?: JobLine[];
}) {
  const place = (one: Remark) => (one.line ? `${one.path}:${one.line}` : one.path);
  const nameOf = (one: Remark) => props.jobs?.find((job) => job.place === one.place)?.name;
  return (
    <section class="sheet" aria-labelledby="remarks">
      <header>
        <h2 id="remarks">{t.remarks}</h2>
      </header>
      <ul class="rows entries act-remarks">
        <For each={props.remarks}>
          {(one) => (
            <li>
              <StateMark look={LOOKS[one.level] ?? LOOKS.notice} />
              <div class="entry">
                <Show when={one.title}>
                  <p>
                    <strong dir="auto">{one.title}</strong>
                  </p>
                </Show>
                <p class="act-message" dir="auto">
                  {one.message}
                </p>
                <p class="act-about">
                  <Show when={one.path}>
                    <a
                      href={`${fileAddress(props.repo, one.path, props.commit)}${one.line ? `#L${one.line}` : ''}`}
                    >
                      <code>
                        <bdi>{place(one)}</bdi>
                      </code>
                    </a>
                  </Show>
                  <Show when={nameOf(one)}>
                    {(name) => (
                      <a
                        href={jobAddress(props.repo, props.number, one.place, props.attempt)}
                        dir="auto"
                      >
                        {name()}
                      </a>
                    )}
                  </Show>
                </p>
              </div>
            </li>
          )}
        </For>
      </ul>
    </section>
  );
}
