import type { JSX } from '@solidjs/web';
import { createSignal, For, Show } from 'solid-js';
import * as fields from '#texts/fields';
import * as settings from '#texts/settings';
import * as t from '#texts/facts';
import type { Repo, Someone } from '../../api/shapes';
import type { LabelLine, MilestoneLine } from '../../api/shapes-issues';
import { repoAddress } from '../../app/addresses';
import { FormError } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { useSession } from '../../app/session';
import { createAct } from '../settings/act';
import { Chooser } from './Chooser';
import { labelOption, milestoneOption, optionsOf, personOption } from './choices';
import { LabelChips } from './LabelChip';
import { Person } from './Person';
import { DueDate } from './State';
import { WritingIcon } from './WritingIcon';
import './discussion.css';

/** What an issue or merge request has besides its text. */
export interface FactsOf {
  labels: LabelLine[];
  assignees: Someone[];
  milestone: MilestoneLine | null;
  due_at: string | null;
}

/** One change. The page sends it, or keeps it until there is an issue. */
export type FactChange =
  | { labels: LabelLine['id'][] }
  | { assignees: string[] }
  | { milestone: number | null }
  /** `2026-03-01` */
  | { due: string | null };

/**
 * Labels, people, milestone and due date, each with a list to choose from for those who may. Others
 * see what is there, and nothing of what is not.
 */
export function Facts(props: {
  repo: Repo;
  of: FactsOf;
  may: boolean;
  /** Fails with what to say. The list closes before, and the place shows that it is busy. */
  onChange: (change: FactChange) => Promise<unknown>;
  open?: boolean;
  /** Where the names lead: to the issues or the merge requests that have the same. */
  list?: 'issues' | 'pulls';
}) {
  const { session } = useSession();
  const { run, busy, error } = createAct();
  const [at, setAt] = createSignal('');
  const change = (key: string, what: FactChange) => {
    setAt(key);
    const { onChange } = props;
    return run(key, () => onChange(what));
  };
  const home = () => `${repoAddress(props.repo)}/${props.list ?? 'issues'}`;
  const manage = (to: string, words: string) => (
    <a href={`${repoAddress(props.repo)}/${to}`}>{words}</a>
  );
  const milestones = async () => {
    const all = await optionsOf(
      props.repo,
      'milestones',
      milestoneOption,
      props.of.milestone ? [props.of.milestone] : [],
      (one) => one.closed_at === null,
      props.list,
    );
    return all.length > 0 ? [{ key: '0', words: t.noMilestone, first: true }, ...all] : [];
  };
  const me = () => session().person?.name;
  const isMine = () => props.of.assignees.some(({ account }) => account === me());
  const accounts = () =>
    props.of.assignees.flatMap(({ account }) => (account === null ? [] : [account]));

  return (
    <dl class="issue-facts">
      <Fact
        name={t.labels}
        shown={props.may || props.of.labels.length > 0}
        error={at() === 'labels' ? error() : undefined}
        busy={busy('labels')}
        chooser={
          <Show when={props.may}>
            <Chooser
              label={t.chooseLabels}
              named="by-label"
              class="icon-button"
              align="end"
              button={<WritingIcon name="pencil" />}
              many
              chosen={props.of.labels.map(({ id }) => String(id))}
              load={() =>
                optionsOf(
                  props.repo,
                  'labels',
                  labelOption,
                  props.of.labels,
                  (one) => !one.archived,
                  props.list,
                )
              }
              onChoose={(keys) => void change('labels', { labels: keys.map(Number) })}
              none={t.noLabelsYet({ link: (words) => manage('labels', words) })}
              end={t.savedOnClose}
            />
          </Show>
        }
      >
        <Show when={props.of.labels.length > 0} fallback={<span class="muted">{t.none}</span>}>
          <LabelChips
            labels={props.of.labels}
            to={(label) => `${home()}?labels=${(label as LabelLine).id}`}
          />
        </Show>
      </Fact>

      <Fact
        name={t.assignees}
        shown={props.may || props.of.assignees.length > 0}
        error={at() === 'assignees' ? error() : undefined}
        busy={busy('assignees')}
        chooser={
          <Show when={props.may}>
            <Chooser
              label={t.chooseAssignees}
              named="by-label"
              class="icon-button"
              align="end"
              button={<WritingIcon name="pencil" />}
              many
              chosen={accounts()}
              load={() =>
                optionsOf(
                  props.repo,
                  'writers',
                  personOption,
                  props.of.assignees,
                  undefined,
                  props.list,
                )
              }
              onChoose={(assignees) => void change('assignees', { assignees })}
              none={t.nobodyToAssign}
              end={t.savedOnClose}
            />
          </Show>
        }
      >
        <Show
          when={props.of.assignees.length > 0}
          fallback={
            <span class="muted">
              {t.nobody}{' '}
              <Show when={props.may && me() && !isMine()}>
                <button
                  class="as-link"
                  type="button"
                  onClick={() => void change('assignees', { assignees: [...accounts(), me()!] })}
                >
                  {t.assignMe}
                </button>
              </Show>
            </span>
          }
        >
          <ul class="fact-people">
            <For each={props.of.assignees} keyed={(one) => one.account ?? one.name}>
              {(one) => (
                <li>
                  <Person of={one()} cell />
                </li>
              )}
            </For>
          </ul>
        </Show>
      </Fact>

      <Fact
        name={t.milestone}
        shown={props.may || props.of.milestone !== null}
        error={at() === 'milestone' ? error() : undefined}
        busy={busy('milestone')}
        chooser={
          <Show when={props.may}>
            <Chooser
              label={t.chooseMilestone}
              named="by-label"
              class="icon-button"
              align="end"
              button={<WritingIcon name="pencil" />}
              chosen={props.of.milestone ? [String(props.of.milestone.id)] : ['0']}
              load={milestones}
              onChoose={([key]) => void change('milestone', { milestone: Number(key) || null })}
              none={t.noMilestonesYet({ link: (words) => manage('milestones', words) })}
            />
          </Show>
        }
      >
        <Show when={props.of.milestone} fallback={<span class="muted">{t.none}</span>}>
          {(milestone) => (
            <a class="fact-milestone" href={`${home()}?milestone=${milestone().id}`}>
              <Icon name="milestone" />
              <span dir="auto">{milestone().title}</span>
            </a>
          )}
        </Show>
      </Fact>

      <Fact
        name={t.dueDate}
        shown={props.may || props.of.due_at !== null}
        error={at() === 'due' ? error() : undefined}
        busy={busy('due')}
        chooser={
          <Show when={props.may}>
            <Menu
              kind="panel"
              class="icon-button"
              align="end"
              label={t.chooseDueDate}
              title={t.chooseDueDate}
              button={<WritingIcon name="pencil" />}
            >
              {(close) => (
                <form
                  class="form"
                  onSubmit={(event) => {
                    event.preventDefault();
                    const due = new FormData(event.currentTarget).get('due-day');
                    close();
                    void change('due', { due: typeof due === 'string' && due ? due : null });
                  }}
                >
                  <div class="field">
                    <label for="due-day">{t.dueDate}</label>
                    <input
                      class="input"
                      id="due-day"
                      name="due-day"
                      type="date"
                      defaultValue={props.of.due_at?.slice(0, 10) ?? ''}
                    />
                  </div>
                  <div class="choices">
                    <button class="button" type="submit">
                      {settings.save}
                    </button>
                    <Show
                      when={props.of.due_at}
                      fallback={
                        <button class="button quiet" type="button" onClick={close}>
                          {fields.cancel}
                        </button>
                      }
                    >
                      <button
                        class="button quiet"
                        type="button"
                        onClick={() => {
                          close();
                          void change('due', { due: null });
                        }}
                      >
                        {t.noDueDate}
                      </button>
                    </Show>
                  </div>
                </form>
              )}
            </Menu>
          </Show>
        }
      >
        <Show when={props.of.due_at} fallback={<span class="muted">{t.none}</span>}>
          {(due) => <DueDate at={due()} open={props.open ?? true} plain />}
        </Show>
      </Fact>
    </dl>
  );
}

/** A name with what it has, and the way to change it at its end. */
export function Fact(props: {
  name: string;
  shown: boolean;
  busy: boolean;
  error?: string;
  chooser: JSX.Element;
  children: JSX.Element;
}) {
  return (
    <Show when={props.shown}>
      <div class="fact" aria-busy={props.busy ? 'true' : 'false'}>
        <dt>
          {props.name}
          <Show when={props.busy}>
            <Icon name="wait" />
          </Show>
        </dt>
        <dd class="fact-value">
          {props.children}
          <FormError text={props.error} />
        </dd>
        <dd class="fact-choose">{props.chooser}</dd>
      </div>
    </Show>
  );
}
