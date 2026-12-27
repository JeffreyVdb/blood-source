import { For, Show } from 'solid-js';
import * as m from '#texts/merging';
import * as t from '#texts/merging-settings';
import * as settings from '#texts/settings';
import type { MergeMethod, MergingData } from '../../api/shapes-settings';
import { FormError, SelectField, SendButton } from '../../design/Field';
import { createSettingsForm } from '../settings/form';
import { NotOffered, Part } from '../settings/parts';
import { changeRepo } from './api';
import { Tick } from './Tick';

/** The ways to merge, with the names of the API for allowing each. */
const WAYS = [
  { value: 'merge', name: 'allow_merge_commits', words: m.byMerge, about: m.byMergeAbout },
  { value: 'rebase', name: 'allow_rebase', words: m.byRebase, about: m.byRebaseAbout },
  {
    value: 'rebase-merge',
    name: 'allow_rebase_explicit',
    words: m.byRebaseMerge,
    about: m.byRebaseMergeAbout,
  },
  { value: 'squash', name: 'allow_squash_merge', words: m.bySquash, about: m.bySquashAbout },
  {
    value: 'fast-forward-only',
    name: 'allow_fast_forward_only_merge',
    words: m.byForward,
    about: m.byForwardAbout,
  },
] as const satisfies { value: MergeMethod; name: string; words: string; about: string }[];

type Switch =
  | (typeof WAYS)[number]['name']
  | 'allow_manual_merge'
  | 'autodetect_manual_merge'
  | 'allow_rebase_update'
  | 'default_delete_branch_after_merge'
  | 'default_allow_maintainer_edit'
  | 'ignore_whitespace_conflicts';
const OTHERS: Switch[] = [
  'allow_manual_merge',
  'autodetect_manual_merge',
  'allow_rebase_update',
  'default_delete_branch_after_merge',
  'default_allow_maintainer_edit',
  'ignore_whitespace_conflicts',
];
type Field = Switch | 'default_merge_style' | 'default_update_style';

/** How merge requests are merged in a repository. */
export default function MergingSection(props: { data: MergingData }) {
  const now = () => props.data.merging;
  const { busy, at, submit, keep } = createSettingsForm<Field>({
    check: (values) => {
      const allowed = WAYS.filter(({ name }) => values[name] === 'on');
      if (allowed.length === 0) return { at: 'allow_merge_commits', text: t.allowOne };
      return allowed.some(({ value }) => value === values.default_merge_style)
        ? undefined
        : { at: 'default_merge_style', text: t.defaultIsAllowed };
    },
    send: (values) =>
      changeRepo(props.data.repo, {
        ...Object.fromEntries(
          [...WAYS.map(({ name }) => name), ...OTHERS].map((name) => [name, values[name] === 'on']),
        ),
        default_merge_style: values.default_merge_style,
        default_update_style: values.default_update_style,
      }),
    saved: t.saved,
  });
  return (
    <Show
      when={!props.data.repo.archived}
      fallback={
        <Part title={t.ways}>
          <NotOffered>{t.archived}</NotOffered>
        </Part>
      }
    >
      <form class="form merging-settings" ref={keep} onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <Part title={t.ways} about={t.waysAbout}>
          <div class="ticks" role="group" aria-label={t.ways}>
            <For each={WAYS}>
              {(way) => (
                <Tick name={way.name} on={now()[way.name]} words={way.words} hint={way.about} />
              )}
            </For>
            <Tick
              name="allow_manual_merge"
              on={now().allow_manual_merge}
              words={t.byHand}
              hint={t.byHandAbout}
            />
            <Tick
              name="autodetect_manual_merge"
              on={now().autodetect_manual_merge}
              words={t.findByHand}
              hint={t.findByHandAbout}
            />
          </div>
          <FormError text={at('allow_merge_commits')} />
          <SelectField
            name="default_merge_style"
            label={t.defaultWay}
            hint={t.defaultWayAbout}
            value={now().default_merge_style}
            options={WAYS.map(({ value, words }) => ({ value, words }))}
            error={at('default_merge_style')}
          />
        </Part>
        <Part title={t.updating} about={t.updatingAbout}>
          <Tick
            name="allow_rebase_update"
            on={now().allow_rebase_update}
            words={t.rebaseUpdate}
            hint={t.rebaseUpdateAbout}
          />
          <SelectField
            name="default_update_style"
            label={t.defaultUpdate}
            value={now().default_update_style}
            options={[
              { value: 'merge', words: t.updateMerge },
              { value: 'rebase', words: t.updateRebase },
            ]}
          />
        </Part>
        <Part title={t.beginWith} about={t.beginWithAbout}>
          <div class="ticks">
            <Tick
              name="default_delete_branch_after_merge"
              on={now().default_delete_branch_after_merge}
              words={t.deleteBranch}
              hint={t.deleteBranchAbout}
            />
            <Tick
              name="default_allow_maintainer_edit"
              on={now().default_allow_maintainer_edit}
              words={t.maintainers}
              hint={t.maintainersAbout}
            />
            <Tick
              name="ignore_whitespace_conflicts"
              on={now().ignore_whitespace_conflicts}
              words={t.blanks}
              hint={t.blanksAbout}
            />
          </div>
        </Part>
        <SendButton busy={busy()}>{settings.save}</SendButton>
      </form>
    </Show>
  );
}
