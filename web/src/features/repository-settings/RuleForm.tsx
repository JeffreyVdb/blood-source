import type { JSX } from '@solidjs/web';
import { createSignal, For, Show } from 'solid-js';
import * as t from '#texts/branch-rules';
import * as fields from '#texts/fields';
import * as settings from '#texts/settings';
import { change } from '../../api/page';
import type { Repo } from '../../api/shapes';
import type { BranchRule } from '../../api/shapes-settings';
import {
  FormError,
  NameField,
  SelectField,
  SendButton,
  TextArea,
  TextField,
} from '../../design/Field';
import { createSettingsForm } from '../settings/form';
import { repoApi } from './api';
import { ListedField } from './ListedField';
import { doorBody, keysIn, linesOf, listedIn, whoOf, type Door, type Who } from './rules';
import { Tick } from './Tick';

/** What a new rule begins with, as the server does: pushes and merges by whoever may write. */
const FRESH: BranchRule = {
  id: 0,
  rule_name: '',
  enable_push: false,
  enable_push_whitelist: false,
  push_whitelist_usernames: [],
  push_whitelist_teams: [],
  push_whitelist_deploy_keys: false,
  enable_force_push: false,
  enable_force_push_allowlist: false,
  force_push_allowlist_usernames: [],
  force_push_allowlist_teams: [],
  force_push_allowlist_deploy_keys: false,
  enable_deletion: false,
  enable_deletion_allowlist: false,
  deletion_allowlist_usernames: [],
  deletion_allowlist_teams: [],
  enable_merge_whitelist: false,
  merge_whitelist_usernames: [],
  merge_whitelist_teams: [],
  enable_bypass_allowlist: false,
  bypass_allowlist_usernames: [],
  bypass_allowlist_teams: [],
  enable_approvals_whitelist: false,
  approvals_whitelist_username: [],
  approvals_whitelist_teams: [],
  required_approvals: 0,
  enable_status_check: false,
  status_check_contexts: [],
  block_on_rejected_reviews: false,
  block_on_official_review_requests: false,
  block_on_outdated_branch: false,
  dismiss_stale_approvals: false,
  ignore_stale_approvals: false,
  ignore_pusher_approvals: false,
  require_signed_commits: false,
  protected_file_patterns: '',
  unprotected_file_patterns: '',
  apply_to_admins: false,
};

const SWITCHES = [
  'block_on_rejected_reviews',
  'block_on_official_review_requests',
  'block_on_outdated_branch',
  'dismiss_stale_approvals',
  'ignore_stale_approvals',
  'ignore_pusher_approvals',
  'require_signed_commits',
  'enable_status_check',
  'apply_to_admins',
] as const;
const ALL_DOORS: Door[] = ['push', 'force', 'delete', 'merge', 'approve', 'bypass'];

type Field =
  | 'rule'
  | 'approvals'
  | 'checks'
  | 'files'
  | 'free-files'
  | `who-${Door}`
  | `listed-${Door}`
  | `keys-${Door}`
  | (typeof SWITCHES)[number];

/** A rule for one branch or for all whose names fit a pattern. */
export function RuleForm(props: {
  repo: Repo;
  /** Nothing for a new one. */
  rule?: BranchRule;
  suggested?: string;
  /** Checks that reported lately. */
  checks: string[];
  onClose: () => void;
}) {
  const rule = () => props.rule ?? FRESH;
  const listed = (values: Record<Field, string>, door: Door) =>
    JSON.parse(values[`listed-${door}`] ?? '[]') as string[];
  const { busy, at, submit, keep } = createSettingsForm<Field>({
    check: (values) => {
      if (!props.rule && !values.rule.trim()) return { at: 'rule', text: t.enterName };
      if (!/^\d{1,3}$/.test(values.approvals.trim() || '0'))
        return { at: 'approvals', text: t.enterNumber };
      const empty = ALL_DOORS.find(
        (door) =>
          values[`who-${door}`] === 'listed' &&
          listed(values, door).length === 0 &&
          values[`keys-${door}`] !== 'on',
      );
      return empty && { at: `who-${empty}`, text: t.enterSomebody };
    },
    send: (values) => {
      const body = {
        ...Object.assign(
          {},
          ...ALL_DOORS.map((door) =>
            doorBody(
              door,
              values[`who-${door}`] as Who,
              listed(values, door),
              values[`keys-${door}`] === 'on',
            ),
          ),
        ),
        ...Object.fromEntries(SWITCHES.map((name) => [name, values[name] === 'on'])),
        required_approvals: Number(values.approvals) || 0,
        status_check_contexts: linesOf(values.checks),
        protected_file_patterns: values.files.trim(),
        unprotected_file_patterns: values['free-files'].trim(),
      };
      const all = `${repoApi(props.repo)}/branch_protections`;
      return props.rule
        ? change('PATCH', `${all}/${encodeURIComponent(props.rule.rule_name)}`, body, {
            forget: [''],
          })
        : change('POST', all, { rule_name: values.rule.trim(), ...body }, { forget: [''] });
    },
    explain: (error) =>
      error.code?.includes('rule') || error.code?.includes('pattern')
        ? { at: 'rule', text: error.message }
        : undefined,
    saved: t.saved,
    leaves: () => props.onClose(),
  });
  const who = (door: Door, label: string, words: Partial<Record<Who, string>>, hint?: string) => (
    <WhoField
      repo={props.repo}
      door={door}
      label={label}
      words={words}
      hint={hint}
      rule={rule()}
      error={at(`who-${door}`)}
    />
  );
  const usual = { nobody: t.nobody, writers: t.writers, listed: t.onlyListed };

  return (
    <form class="form rule-form" ref={keep} onSubmit={submit} novalidate>
      <Show when={props.rule} fallback={<h3>{t.newRule}</h3>}>
        {(rule) => (
          <h3 tabindex="-1">{t.ruleFor({ name: () => <code>{rule().rule_name}</code> })}</h3>
        )}
      </Show>
      <FormError text={at('form')} />
      <Show when={!props.rule}>
        <NameField
          name="rule"
          label={t.name}
          hint={t.nameHint}
          value={props.suggested}
          error={at('rule')}
          autocomplete="off"
        />
      </Show>
      <Group title={t.pushing}>
        {who('push', t.mayPush, usual, t.mayPushHint)}
        {who('force', t.mayForce, usual, t.mayForceHint)}
        {who('delete', t.mayDelete, usual)}
      </Group>
      <Group title={t.merging}>
        {who('merge', t.mayMerge, { writers: t.writers, listed: t.onlyListed })}
        <TextField
          name="approvals"
          label={t.approvals}
          hint={t.approvalsHint}
          value={String(rule().required_approvals)}
          error={at('approvals')}
          exact
        />
        {who('approve', t.whoCounts, { writers: t.writers, listed: t.onlyListed })}
        <div class="ticks">
          <Tick
            name="block_on_rejected_reviews"
            on={rule().block_on_rejected_reviews}
            words={t.blockOnChanges}
          />
          <Tick
            name="block_on_official_review_requests"
            on={rule().block_on_official_review_requests}
            words={t.blockOnRequests}
          />
          <Tick
            name="dismiss_stale_approvals"
            on={rule().dismiss_stale_approvals}
            words={t.dismissStale}
            hint={t.dismissStaleHint}
          />
          <Tick
            name="ignore_stale_approvals"
            on={rule().ignore_stale_approvals}
            words={t.ignoreStale}
            hint={t.ignoreStaleHint}
          />
          <Tick
            name="ignore_pusher_approvals"
            on={rule().ignore_pusher_approvals}
            words={t.ignorePusher}
            hint={t.ignorePusherHint}
          />
          <Tick
            name="block_on_outdated_branch"
            on={rule().block_on_outdated_branch}
            words={t.blockOnOutdated}
          />
        </div>
      </Group>
      <Group title={t.checks}>
        <Tick
          name="enable_status_check"
          on={rule().enable_status_check}
          words={t.needChecks}
          hint={t.needChecksHint}
        />
        <Checks known={props.checks} value={rule().status_check_contexts.join('\n')} />
      </Group>
      <Group title={t.commits}>
        <Tick
          name="require_signed_commits"
          on={rule().require_signed_commits}
          words={t.requireSigned}
          hint={t.requireSignedHint}
        />
      </Group>
      <Group title={t.files}>
        <TextField
          name="files"
          label={t.guarded}
          hint={t.guardedHint}
          value={rule().protected_file_patterns}
          exact
        />
        <TextField
          name="free-files"
          label={t.free}
          hint={t.freeHint}
          value={rule().unprotected_file_patterns}
          exact
        />
      </Group>
      <Group title={t.exceptions}>
        <Tick
          name="apply_to_admins"
          on={rule().apply_to_admins}
          words={t.forAdmins}
          hint={t.forAdminsHint}
        />
        {who('bypass', t.mayBypass, { nobody: t.nobodyElse, listed: t.onlyListed })}
      </Group>
      <div class="choices">
        <SendButton busy={busy()}>{props.rule ? settings.save : t.protect}</SendButton>
        <button class="button quiet" type="button" onClick={() => props.onClose()}>
          {fields.cancel}
        </button>
      </div>
    </form>
  );
}

function Group(props: { title: string; children: JSX.Element }) {
  return (
    <fieldset class="rule-group">
      <legend>{props.title}</legend>
      {props.children}
    </fieldset>
  );
}

/** Nobody, everybody who may write, or some, whose names can be chosen then. */
function WhoField(props: {
  repo: Repo;
  door: Door;
  label: string;
  hint?: string;
  words: Partial<Record<Who, string>>;
  rule: BranchRule;
  error?: string;
}) {
  const [picked, setPicked] = createSignal<Who>();
  const now = () => picked() ?? whoOf(props.rule, props.door);
  return (
    <div
      class="who"
      onChange={(event) => {
        if (event.target instanceof HTMLSelectElement) setPicked(event.target.value as Who);
      }}
    >
      <SelectField
        name={`who-${props.door}`}
        label={props.label}
        hint={props.hint}
        value={now()}
        error={props.error}
        options={Object.entries(props.words).map(([value, words]) => ({ value, words }))}
      />
      <Show when={now() === 'listed'}>
        <ListedField
          repo={props.repo}
          name={`listed-${props.door}`}
          label={t.listOf({ what: props.label })}
          listed={listedIn(props.rule, props.door)}
        />
        <Show when={keysIn(props.rule, props.door) !== undefined}>
          <Tick
            name={`keys-${props.door}`}
            on={keysIn(props.rule, props.door) === true}
            words={t.alsoKeys}
          />
        </Show>
      </Show>
    </div>
  );
}

/** Names of checks, one in each line, and a button for each that reported lately. */
function Checks(props: { known: string[]; value: string }) {
  let box!: HTMLDivElement;
  const add = (name: string) => {
    const field = box.querySelector('textarea');
    if (!field) return;
    const lines = linesOf(field.value);
    if (!lines.includes(name)) lines.push(name);
    field.value = lines.join('\n');
    field.dispatchEvent(new Event('input', { bubbles: true }));
  };
  return (
    <div class="rule-checks" ref={(element) => (box = element)}>
      <TextArea
        name="checks"
        label={t.whichChecks}
        hint={t.whichChecksHint}
        value={props.value}
        rows={3}
        code
      />
      <Show when={props.known.length > 0}>
        <p class="hint" id="known-checks">
          {t.knownChecks}
        </p>
        <ul class="chips" aria-labelledby="known-checks">
          <For each={props.known}>
            {(name) => (
              <li>
                <button
                  class="chip"
                  type="button"
                  aria-label={t.addCheck({ name })}
                  onClick={() => add(name)}
                >
                  <span>{name}</span>
                </button>
              </li>
            )}
          </For>
        </ul>
      </Show>
    </div>
  );
}
