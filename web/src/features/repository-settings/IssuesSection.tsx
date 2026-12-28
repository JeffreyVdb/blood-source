import { createSignal, Show, untrack } from 'solid-js';
import * as t from '#texts/repository-settings';
import * as settings from '#texts/settings';
import { inWords } from '../../api/client';
import type { PartsData } from '../../api/shapes-settings';
import { repoAddress } from '../../app/addresses';
import { Choices, FormError, SendButton, TextField } from '../../design/Field';
import { createSettingsForm } from '../settings/form';
import { NotOffered, Part } from '../settings/parts';
import { changeRepo } from './api';
import { Tick } from './Tick';

type Where = 'here' | 'elsewhere' | 'none';
type Style = 'numeric' | 'alphanumeric' | 'regexp';

/** Tells which of some choices was picked. */
const pick = (event: Event, name: string, set: (value: string) => void) => {
  const field = event.target;
  if (field instanceof HTMLInputElement && field.name === name) set(field.value);
};

/** Which field an error is about. */
const FIELDS: Record<string, 'tracker-url' | 'tracker-format' | 'tracker-pattern'> = {
  'bad-tracker-url': 'tracker-url',
  'bad-tracker-format': 'tracker-format',
  'bad-tracker-pattern': 'tracker-pattern',
};

/** Whether a repository has issues, merge requests and a board. */
export default function IssuesSection(props: { data: PartsData }) {
  const repo = () => props.data.repo;
  const now = untrack(() => props.data);
  const [where, setWhere] = createSignal<Where>(
    now.tracker ? 'elsewhere' : now.repo.has.issues ? 'here' : 'none',
  );
  const [style, setStyle] = createSignal<Style>(now.tracker?.style ?? 'numeric');
  const { busy, at, submit, keep } = createSettingsForm<
    | 'issues'
    | 'tracker-url'
    | 'tracker-format'
    | 'tracker-style'
    | 'tracker-pattern'
    | 'merges'
    | 'board'
    | 'releases'
    | 'dependencies'
    | 'time'
    | 'time-by-writers'
  >({
    send: (values) =>
      changeRepo(repo(), {
        has_issues: values.issues !== 'none',
        external_tracker:
          values.issues === 'elsewhere'
            ? {
                external_tracker_url: values['tracker-url'],
                external_tracker_format: values['tracker-format'],
                external_tracker_style: values['tracker-style'],
                external_tracker_regexp_pattern: values['tracker-pattern'] ?? '',
              }
            : undefined,
        has_pull_requests: values.merges === 'on',
        has_releases: values.releases === 'on',
        has_projects: values.board === 'on',
        internal_tracker: {
          enable_issue_dependencies: values.dependencies === 'on',
          enable_time_tracker: values.time === 'on',
          allow_only_contributors_to_track_time: values['time-by-writers'] === 'on',
        },
      }),
    explain: (error) => {
      const field = FIELDS[error.code ?? ''];
      return field && { at: field, text: inWords(error) };
    },
    saved: t.savedParts,
  });
  return (
    <>
      <Part title={t.parts} about={t.partsAbout}>
        <Show when={!repo().archived} fallback={<NotOffered>{t.archivedParts}</NotOffered>}>
          <form class="form" ref={keep} onSubmit={submit} novalidate>
            <FormError text={at('form')} />
            <div onChange={(event) => pick(event, 'issues', (value) => setWhere(value as Where))}>
              <Choices
                name="issues"
                label={t.issues}
                value={where()}
                options={[
                  { value: 'here', words: t.issuesHere, hint: t.issuesHint },
                  { value: 'elsewhere', words: t.issuesElsewhere, hint: t.issuesElsewhereHint },
                  { value: 'none', words: t.issuesNone },
                ]}
              />
            </div>
            <Show when={where() === 'elsewhere'}>
              <TextField
                name="tracker-url"
                label={t.trackerUrl}
                value={props.data.tracker?.url}
                placeholder="https://tracker.example.org/engine"
                error={at('tracker-url')}
                exact
              />
              <TextField
                name="tracker-format"
                label={t.trackerFormat}
                hint={t.trackerFormatHint}
                value={props.data.tracker?.format}
                placeholder="https://tracker.example.org/engine/{index}"
                error={at('tracker-format')}
                exact
              />
              <div
                onChange={(event) =>
                  pick(event, 'tracker-style', (value) => setStyle(value as Style))
                }
              >
                <Choices
                  name="tracker-style"
                  label={t.trackerStyle}
                  value={style()}
                  options={[
                    { value: 'numeric', words: t.trackerNumeric, hint: '#12' },
                    { value: 'alphanumeric', words: t.trackerAlphanumeric, hint: 'ABC-12' },
                    { value: 'regexp', words: t.trackerRegexp, hint: t.trackerRegexpHint },
                  ]}
                />
              </div>
              <Show when={style() === 'regexp'}>
                <TextField
                  name="tracker-pattern"
                  label={t.trackerPattern}
                  hint={t.trackerPatternHint}
                  value={props.data.tracker?.pattern}
                  placeholder="BUG-(\d+)"
                  error={at('tracker-pattern')}
                  exact
                />
              </Show>
            </Show>
            <label class="choice">
              <input type="checkbox" name="merges" checked={repo().has.merge_requests} />
              <span>
                <strong>{t.mergeRequests}</strong>
                <span class="hint">{t.mergeRequestsHint}</span>
              </span>
            </label>
            <label class="choice">
              <input type="checkbox" name="board" checked={repo().has.board} />
              <span>
                <strong>{t.board}</strong>
                <span class="hint">{t.boardHint}</span>
              </span>
            </label>
            <Tick
              name="dependencies"
              on={props.data.dependencies}
              words={t.dependencies}
              hint={t.dependenciesHint}
            />
            <Tick name="time" on={props.data.time} words={t.time} hint={t.timeHint} />
            <Tick
              name="time-by-writers"
              on={props.data.time_by_writers}
              words={t.timeByWriters}
              hint={t.timeByWritersHint}
            />
            <label class="choice">
              <input type="checkbox" name="releases" checked={repo().has.releases} />
              <span>
                <strong>{t.releases}</strong>
                <span class="hint">{t.releasesHint}</span>
              </span>
            </label>
            <SendButton busy={busy()}>{settings.save}</SendButton>
          </form>
        </Show>
      </Part>
      <Show when={repo().has.issues}>
        <Part title={t.labelsAndMilestones} about={t.labelsAndMilestonesAbout}>
          <ul class="link-list">
            <li>
              <a href={`${repoAddress(repo())}/labels`}>{t.toLabels}</a>
            </li>
            <li>
              <a href={`${repoAddress(repo())}/milestones`}>{t.toMilestones}</a>
            </li>
          </ul>
        </Part>
      </Show>
    </>
  );
}
