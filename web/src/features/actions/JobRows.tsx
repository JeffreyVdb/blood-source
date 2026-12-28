import { For, Show } from 'solid-js';
import * as t from '#texts/run';
import type { JobLine, RunData } from '../../api/shapes-actions';
import { list } from '../../app/language';
import { Icon } from '../../design/Icon';
import { inText, Name } from '../../design/Name';
import { StateMark, Waiting } from './parts';
import { jobAddress } from './places';
import { lookOfJob, reasonInWords, tookInWords } from './words';

/** Each after all that it needs, and otherwise as they are in the file. */
function afterNeeds(jobs: JobLine[]): JobLine[] {
  const left = [...jobs];
  const out: JobLine[] = [];
  while (left.length > 0) {
    const free = left.findIndex(({ needs }) => !left.some(({ place }) => needs.includes(place)));
    // None is free if they wait for each other. The server starts no such run.
    out.push(...left.splice(Math.max(free, 0), 1));
  }
  return out;
}

/** Those that a job calls stand below it. All others stay in the order in which they can run. */
export function inOrder(all: JobLine[]): { job: JobLine; depth: number }[] {
  const jobs = afterNeeds(all);
  const out: { job: JobLine; depth: number }[] = [];
  const known = new Set(jobs.map(({ place }) => place));
  const add = (parent: number | null, depth: number) => {
    for (const job of jobs) {
      const isTop = job.parent === null || !known.has(job.parent) || job.parent === job.place;
      if (parent === null ? !isTop : isTop || job.parent !== parent) continue;
      out.push({ job, depth });
      if (depth < jobs.length) add(job.place, depth + 1);
    }
  };
  add(null, 0);
  return out;
}

/**
 * The jobs of a run below each other. What each needs is said in words: that can be read on a phone and by
 * a screen reader, and stays true with fifty of them.
 */
export function JobRows(props: { data: RunData; now: number }) {
  const attempt = () =>
    props.data.attempt < props.data.run.attempt ? props.data.attempt : undefined;
  const namesOf = (places: number[]) =>
    list(
      props.data.jobs.filter((job) => places.includes(job.place)).map(({ name }) => inText(name)),
    );
  const to = (job: JobLine) =>
    jobAddress(props.data.repo, props.data.run.number, job.place, attempt());
  return (
    <section class="sheet" aria-labelledby="jobs">
      <header>
        <h2 id="jobs" tabindex="-1">
          {t.jobs}
        </h2>
      </header>
      <ul class="rows entries act-jobs">
        <For each={inOrder(props.data.jobs)} keyed={({ job }) => job.place}>
          {(row) => {
            const job = () => row().job;
            return (
              <li class={{ inside: row().depth > 0 }}>
                <StateMark look={lookOfJob(job())} hidden />
                <div class="entry">
                  <p class="entry-name">
                    <Show
                      when={!job().calls}
                      fallback={
                        <strong>
                          <Name of={job().name} />
                        </strong>
                      }
                    >
                      <a href={to(job())}>
                        <Name of={job().name} />
                      </a>
                    </Show>
                  </p>
                  <div class="act-about">
                    <Show when={job().needs.length > 0 && job().wait?.why !== 'needs'}>
                      <span class="act-needs">
                        <Icon name="arrow" />
                        <span dir="auto">{t.after({ names: namesOf(job().needs) })}</span>
                      </span>
                    </Show>
                    <Show when={job().wait}>
                      {(wait) => (
                        <span>
                          <Waiting
                            wait={wait()}
                            repo={props.data.repo}
                            jobs={props.data.jobs}
                            admin={props.data.may.admin}
                          />
                        </span>
                      )}
                    </Show>
                    <Show when={job().reason}>
                      {(reason) => <span dir="auto">{reasonInWords(reason())}</span>}
                    </Show>
                    <Show when={job().kept}>
                      <span>{t.kept}</span>
                    </Show>
                  </div>
                </div>
                <div class="end act-end">
                  <span class="act-word">{lookOfJob(job()).word}</span>
                  <span class="num">{tookInWords(job(), props.now)}</span>
                </div>
              </li>
            );
          }}
        </For>
      </ul>
    </section>
  );
}
