import { useLocation, useNavigate } from '@solidjs/router';
import type { JSX } from '@solidjs/web';
import { createEffect, createMemo, For, Match, Show, Switch, untrack } from 'solid-js';
import * as t from '#texts/discussion';
import type { Repo, Someone } from '../../api/shapes';
import type { TimelineData, TimelineEntry } from '../../api/shapes-issues';
import { withQuery } from '../../app/query';
import { useSession } from '../../app/session';
import { Icon } from '../../design/Icon';
import { EventLine } from './EventLine';
import { grouped, stretches, withPart, type Stretch } from './grouping';
import { TextCard } from './TextCard';
import './discussion.css';

/**
 * What happened to an issue or merge request, in its order: comments as they are, everything else
 * in quiet lines. Of a long one the first and the last part are there, and links to those between.
 * The address of a comment (`#issuecomment-12`) leads to it, also when its part was missing.
 */
export function Timeline(props: {
  repo: Repo;
  timeline: TimelineData;
  merge?: boolean;
  may: {
    react: boolean;
    /** Change and delete the comments of others. */
    manage: boolean;
  };
  onQuote?: (said: string) => void;
  people?: Someone[];
  /**
   * Shows a review with all that it says, if `has` finds it. Without this it is a line. `show` runs
   * once for each and gets the entry as a function: what somebody types in there has to stay when
   * the data is asked for again.
   */
  review?: {
    has: (entry: TimelineEntry) => boolean;
    show: (entry: () => TimelineEntry) => JSX.Element;
  };
}) {
  const location = useLocation();
  const navigate = useNavigate();
  const { session } = useSession();
  let place!: HTMLElement;
  const all = createMemo(() => stretches(props.timeline.parts, props.timeline.size));
  const last = () => props.timeline.parts.at(-1)?.part ?? 1;

  // The entry of the address. What comes later must not move whoever reads on.
  let asked = '';
  let reached = '';
  createEffect(
    () => ({ hash: location.hash, timeline: props.timeline }),
    ({ hash }) => {
      const found = /^#(issuecomment|event)-(\d+)$/.exec(hash);
      if (!found || reached === hash) return;
      const there = document.getElementById(hash.slice(1));
      if (there && place.contains(there)) {
        reached = hash;
        there.scrollIntoView();
        there.focus({ preventScroll: true });
      } else if (asked !== hash) {
        asked = hash;
        const to = untrack(() => withQuery(location, { comment: found[2], parts: undefined }));
        navigate(to + hash, { replace: true, scroll: false });
      }
    },
  );

  /** With more of the timeline, the focus goes to the first entry that is new. */
  let after: number | undefined;
  createEffect(
    () => props.timeline,
    (timeline) => {
      if (after === undefined) return;
      const first = timeline.parts.find(({ part }) => part === after)?.items[0];
      if (!first) return;
      after = undefined;
      place
        .querySelector<HTMLElement>(`#issuecomment-${first.id}, #event-${first.id}`)
        ?.focus({ preventScroll: true });
    },
  );
  const more = (part: number) => {
    const shown = props.timeline.parts.map(({ part }) => part);
    return withQuery(location, { parts: withPart(shown, part, last()), comment: undefined });
  };
  const mine = ({ actor }: TimelineEntry) =>
    actor.account !== null && actor.account === session().person?.name;

  return (
    <section class="timeline" aria-label={t.timeline} ref={(element) => (place = element)}>
      <For each={all()} keyed={(one) => `${one.kind}-${one.kind === 'gap' ? one.from : one.first}`}>
        {(one) => (
          <Switch>
            <Match when={asGap(one())}>
              {(gap) => (
                <nav class="timeline-gap" aria-label={t.missing({ count: gap().count })}>
                  <span class="muted">{t.missing({ count: gap().count })}</span>
                  <a
                    class="button quiet"
                    href={more(gap().from)}
                    onClick={() => (after = gap().from)}
                  >
                    <Icon name="unfold-down" />
                    {t.showNext({ count: props.timeline.size })}
                  </a>
                  <Show when={gap().to > gap().from}>
                    <a
                      class="button quiet"
                      href={more(gap().to)}
                      onClick={() => (after = gap().to)}
                    >
                      <Icon name="unfold-up" />
                      {t.showLast({ count: props.timeline.size })}
                    </a>
                  </Show>
                </nav>
              )}
            </Match>
            <Match when={asEntries(one())}>
              {(entries) => (
                <For each={grouped(entries())} keyed={(group) => group[0]!.id}>
                  {(group) => (
                    <Show
                      when={group()[0]?.text}
                      fallback={
                        <Show
                          when={
                            group()[0]?.kind === 'review' &&
                            props.review?.has(group()[0]!) &&
                            props.review
                          }
                          fallback={
                            <EventLine group={group()} repo={props.repo} merge={props.merge} />
                          }
                        >
                          {(review) => {
                            const entry = () => group()[0]!;
                            return review().show(entry);
                          }}
                        </Show>
                      }
                    >
                      {(text) => {
                        const entry = () => group()[0]!;
                        return (
                          <TextCard
                            id={`issuecomment-${entry().id}`}
                            place={{ repo: props.repo, comment: entry().id }}
                            author={entry().actor}
                            at={entry().at}
                            text={text()}
                            may={{
                              react: props.may.react,
                              change: text().body !== null,
                              delete: props.may.manage || (props.may.react && mine(entry())),
                            }}
                            onQuote={props.onQuote}
                            people={props.people}
                          />
                        );
                      }}
                    </Show>
                  )}
                </For>
              )}
            </Match>
          </Switch>
        )}
      </For>
    </section>
  );
}

const asGap = (one: Stretch) => (one.kind === 'gap' ? one : undefined);
const asEntries = (one: Stretch) => (one.kind === 'entries' ? one.items : undefined);

/** Those who take part, for suggestions: whoever wrote or did something last comes first. */
export function peopleIn(timeline: TimelineData, author: Someone): Someone[] {
  const all = timeline.parts.flatMap(({ items }) => items.map(({ actor }) => actor)).reverse();
  return [...new Map([...all, author].map((one) => [one.account, one])).values()].filter(
    ({ account }) => account !== null,
  );
}
