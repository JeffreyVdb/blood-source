import { For, Show } from 'solid-js';
import * as f from '#texts/facts';
import * as t from '#texts/one-merge';
import type { Someone } from '../../api/shapes';
import type { MergeData, Reviewer } from '../../api/shapes-merges';
import { Icon, State, type StateName } from '../../design/Icon';
import { changeIn, forgejo } from '../discussion/api';
import { nameOf } from '../discussion/AvatarRow';
import { Chooser } from '../discussion/Chooser';
import { optionsOf, personOption } from '../discussion/choices';
import { Fact } from '../discussion/Facts';
import { Person } from '../discussion/Person';
import { WritingIcon } from '../discussion/WritingIcon';
import { createAct } from '../settings/act';

const LOOKS: Record<Reviewer['state'], { look: StateName; words: string }> = {
  waiting: { look: 'running', words: t.isAsked },
  approved: { look: 'passed', words: t.hasApproved },
  changes: { look: 'failed', words: t.wantsChanges },
};

/** Who was asked for a review, and what those who gave one said. */
export function Reviewers(props: { data: MergeData }) {
  const { run, busy, error } = createAct();
  const waiting = () =>
    props.data.reviewers.flatMap(({ person, state }) =>
      state === 'waiting' && person.account ? [person.account] : [],
    );
  const load = () => {
    const { repo, reviewers, merge } = props.data;
    const asked = reviewers.flatMap(({ person, state }) => (state === 'waiting' ? [person] : []));
    const canBe = (one: Someone) => one.account !== merge.author.account;
    return optionsOf(repo, 'writers', personOption, asked, canBe, 'pulls');
  };
  const may = () => props.data.may.manage && props.data.merge.state === 'open';
  const at = () =>
    `${forgejo(props.data.repo)}/pulls/${props.data.merge.number}/requested_reviewers`;
  /** What changes is sent, and not the whole list: somebody else may be changing it too. */
  const choose = (names: string[]) => {
    const { repo } = props.data;
    const [to, before] = [at(), waiting()];
    return run('reviewers', async () => {
      const added = names.filter((name) => !before.includes(name));
      const gone = before.filter((name) => !names.includes(name));
      if (added.length > 0) await changeIn(repo, 'POST', to, { reviewers: added });
      if (gone.length > 0) await changeIn(repo, 'DELETE', to, { reviewers: gone });
    });
  };
  return (
    <dl class="issue-facts">
      <Fact
        name={t.reviewers}
        shown={may() || props.data.reviewers.length > 0}
        busy={busy('reviewers')}
        error={error()}
        chooser={
          <Show when={may()}>
            <Chooser
              label={t.chooseReviewers}
              named="by-label"
              class="icon-button"
              align="end"
              button={<WritingIcon name="pencil" />}
              many
              chosen={waiting()}
              load={load}
              onChoose={(names) => void choose(names)}
              none={t.nobodyToAsk}
              end={f.savedOnClose}
            />
          </Show>
        }
      >
        <Show
          when={props.data.reviewers.length > 0}
          fallback={<span class="muted">{f.nobody}</span>}
        >
          <ul class="fact-people reviewers">
            <For each={props.data.reviewers} keyed={(one) => one.person.account}>
              {(one) => (
                <li>
                  <Person of={one().person} cell />
                  <State
                    name={LOOKS[one().state].look}
                    word={
                      one().stale
                        ? t.wasEarlier({ said: LOOKS[one().state].words })
                        : LOOKS[one().state].words
                    }
                  />
                  <Show when={may() && one().state !== 'waiting' && one().person.account}>
                    {(account) => (
                      <button
                        class="icon-button"
                        type="button"
                        title={t.askAgain}
                        aria-label={t.askAgainThis({ person: nameOf(one().person) })}
                        onClick={() => void choose([...waiting(), account()])}
                      >
                        <Icon name="history" />
                      </button>
                    )}
                  </Show>
                </li>
              )}
            </For>
          </ul>
        </Show>
      </Fact>
    </dl>
  );
}
