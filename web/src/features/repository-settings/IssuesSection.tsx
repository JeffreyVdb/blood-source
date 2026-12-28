import { Show } from 'solid-js';
import * as t from '#texts/repository-settings';
import * as settings from '#texts/settings';
import type { PartsData } from '../../api/shapes-settings';
import { repoAddress } from '../../app/addresses';
import { FormError, SendButton } from '../../design/Field';
import { createSettingsForm } from '../settings/form';
import { NotOffered, Part } from '../settings/parts';
import { changeRepo } from './api';
import { Tick } from './Tick';

/** Whether a repository has issues, merge requests and a board. */
export default function IssuesSection(props: { data: PartsData }) {
  const repo = () => props.data.repo;
  const { busy, at, submit, keep } = createSettingsForm<
    'issues' | 'merges' | 'board' | 'dependencies' | 'time' | 'time-by-writers'
  >({
    send: (values) =>
      changeRepo(repo(), {
        has_issues: values.issues === 'on',
        has_pull_requests: values.merges === 'on',
        has_projects: values.board === 'on',
        internal_tracker: {
          enable_issue_dependencies: values.dependencies === 'on',
          enable_time_tracker: values.time === 'on',
          allow_only_contributors_to_track_time: values['time-by-writers'] === 'on',
        },
      }),
    saved: t.savedParts,
  });
  return (
    <>
      <Part title={t.parts} about={t.partsAbout}>
        <Show when={!repo().archived} fallback={<NotOffered>{t.archivedParts}</NotOffered>}>
          <form class="form" ref={keep} onSubmit={submit} novalidate>
            <FormError text={at('form')} />
            <label class="choice">
              <input type="checkbox" name="issues" checked={repo().has.issues} />
              <span>
                <strong>{t.issues}</strong>
                <span class="hint">{t.issuesHint}</span>
              </span>
            </label>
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
