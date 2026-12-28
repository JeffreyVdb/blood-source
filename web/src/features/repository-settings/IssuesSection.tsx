import { createSignal, For, Show, untrack } from 'solid-js';
import * as fields from '#texts/fields';
import * as repository from '#texts/repository';
import * as t from '#texts/repository-settings';
import * as settings from '#texts/settings';
import { inWords } from '../../api/client';
import type { PartsData, Switches } from '../../api/shapes-settings';
import { repoAddress } from '../../app/addresses';
import { Dialog } from '../../design/Dialog';
import { Choices, FormError, SendButton, TextField } from '../../design/Field';
import { createSettingsForm } from '../settings/form';
import { NotOffered, Part } from '../settings/parts';
import { changeRepo } from './api';
import { Tick } from './Tick';

type Switch = keyof Switches;

/** The parts of a repository, with the names of the API for switching each. */
const PARTS: { name: Switch; words: string; hint: string }[] = [
  { name: 'has_code', words: t.code, hint: t.codeHint },
  { name: 'has_issues', words: t.issues, hint: t.issuesHint },
  { name: 'has_pull_requests', words: t.mergeRequests, hint: t.mergeRequestsHint },
  { name: 'has_projects', words: t.board, hint: t.boardHint },
  { name: 'has_releases', words: t.releases, hint: t.releasesHint },
  { name: 'has_wiki', words: repository.wiki, hint: t.wikiHint },
  { name: 'has_actions', words: t.actions, hint: t.actionsHint },
];
const NEED_CODE: Switch[] = ['has_pull_requests', 'has_releases', 'has_actions'];

/** Which parts a repository has, and how its issues work. */
export default function IssuesSection(props: { data: PartsData }) {
  const repo = () => props.data.repo;
  return (
    <>
      <Show when={repo().archived}>
        <NotOffered>
          {t.archivedNotice({
            link: (words) => <a href={`${repoAddress(repo())}/settings/danger`}>{words}</a>,
          })}
        </NotOffered>
      </Show>
      <OnOrOff data={props.data} />
      <Where data={props.data} />
      <Working data={props.data} />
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

/**
 * The switches as they are saved. What a reader sees of it is in `repo.has`, and can be less: code
 * that is off hides others without changing what was chosen for them.
 */
function OnOrOff(props: { data: PartsData }) {
  const saved = () => props.data.switches;
  const [picked, setPicked] = createSignal<Partial<Switches>>({});
  const now = (): Switches => ({ ...saved(), ...picked() });
  const [isAsked, setAsked] = createSignal(false);
  let isSure = false;
  let form: HTMLFormElement | undefined;

  const { busy, at, submit, keep } = createSettingsForm<Switch>({
    // Only what differs: a wiki elsewhere, for example, loses its address when it is switched on twice.
    send: async (values) => {
      const wanted = PARTS.map(({ name }) => [name, values[name] === 'on'] as const);
      const changed = wanted.filter(([name, on]) => on !== untrack(saved)[name]);
      if (changed.length === 0) return;
      await changeRepo(repo(), Object.fromEntries(changed));
      // What is saved now is no longer a choice of this form: later it can change elsewhere.
      setPicked((picked) =>
        Object.fromEntries(PARTS.flatMap(({ name }) => left(name, picked, saved()))),
      );
    },
    saved: t.savedParts,
  });
  const repo = () => props.data.repo;
  const runs = (of: Switches) => of.has_code && of.has_actions;
  const waits = (name: Switch) => {
    const { has_code, has_issues, has_pull_requests } = now();
    if (!now()[name]) return undefined;
    if (NEED_CODE.includes(name) && !has_code) return t.waitsForCode;
    const hasCards = (has_issues && !props.data.tracker) || (has_pull_requests && has_code);
    return name === 'has_projects' && !hasCards ? t.waitsForCards : undefined;
  };

  return (
    <Part title={t.parts} about={t.partsAbout}>
      <form
        class="form"
        ref={(element) => {
          form = element;
          keep(element);
        }}
        onSubmit={(event) => {
          if (runs(saved()) && !runs(now()) && !isSure) {
            event.preventDefault();
            if (!busy()) setAsked(true);
            return;
          }
          isSure = false;
          void submit(event);
        }}
        novalidate
      >
        <fieldset class="ticks" aria-label={t.parts}>
          <For each={PARTS}>
            {(part) => (
              <Tick
                name={part.name}
                on={now()[part.name]}
                words={part.words}
                hint={part.hint}
                waits={waits(part.name)}
                isFixed={repo().archived}
                onChange={(on) => setPicked((before) => ({ ...before, [part.name]: on }))}
              />
            )}
          </For>
        </fieldset>
        {/* Beside the button and not above the switches, which are higher than a phone. */}
        <FormError text={at('form')} />
        <Show when={!repo().archived}>
          <SendButton busy={busy()}>{settings.save}</SendButton>
        </Show>
      </form>
      <Show when={isAsked()}>
        <Dialog title={t.stopTitle} onClose={() => setAsked(false)}>
          <p>{now().has_actions ? t.stopWithCode : t.stopAbout}</p>
          <div class="choices">
            <button
              class="button"
              type="button"
              onClick={() => {
                setAsked(false);
                isSure = true;
                form?.requestSubmit();
              }}
            >
              {t.stopIt}
            </button>
            <button class="button quiet" type="button" onClick={() => setAsked(false)}>
              {fields.cancel}
            </button>
          </div>
        </Dialog>
      </Show>
    </Part>
  );
}

/** What was picked for a part, unless that is what is saved. */
function left(name: Switch, picked: Partial<Switches>, saved: Switches): [Switch, boolean][] {
  const on = picked[name];
  return on === undefined || on === saved[name] ? [] : [[name, on]];
}

/** Which field an error is about. */
const FIELDS: Record<string, 'tracker-url' | 'tracker-format' | 'tracker-pattern'> = {
  'bad-tracker-url': 'tracker-url',
  'bad-tracker-format': 'tracker-format',
  'bad-tracker-pattern': 'tracker-pattern',
};

/** Tells which of some choices was picked. */
const pick = (event: Event, name: string, set: (value: string) => void) => {
  const field = event.target;
  if (field instanceof HTMLInputElement && field.name === name) set(field.value);
};

const PLACES = [
  { value: 'here', words: t.issuesHere },
  { value: 'elsewhere', words: t.issuesElsewhere, hint: t.issuesElsewhereHint },
];
const STYLES = [
  { value: 'numeric', words: t.trackerNumeric, hint: '#12' },
  { value: 'alphanumeric', words: t.trackerAlphanumeric, hint: 'ABC-12' },
  { value: 'regexp', words: t.trackerRegexp, hint: t.trackerRegexpHint },
];

/** Whether the issues are on this server or in another tracker. */
function Where(props: { data: PartsData }) {
  return (
    <Part title={t.issuesWhere}>
      <Show
        when={props.data.switches.has_issues}
        fallback={<p class="muted prose">{t.issuesAreOff}</p>}
      >
        <WhereForm data={props.data} />
      </Show>
    </Part>
  );
}

function WhereForm(props: { data: PartsData }) {
  const repo = () => props.data.repo;
  const tracker = () => props.data.tracker;
  const [where, setWhere] = createSignal(untrack(tracker) ? 'elsewhere' : 'here');
  const [style, setStyle] = createSignal<string>(untrack(tracker)?.style ?? 'numeric');
  // While nobody can choose, only what was chosen.
  const choices = <T extends { value: string }>(all: T[], chosen: string) =>
    repo().archived ? all.filter(({ value }) => value === chosen) : all;
  const { busy, at, submit, keep } = createSettingsForm<
    'where' | 'tracker-url' | 'tracker-format' | 'tracker-style' | 'tracker-pattern'
  >({
    send: (values) =>
      changeRepo(
        repo(),
        values.where === 'elsewhere'
          ? {
              external_tracker: {
                external_tracker_url: values['tracker-url'],
                external_tracker_format: values['tracker-format'],
                external_tracker_style: values['tracker-style'],
                external_tracker_regexp_pattern: values['tracker-pattern'] ?? '',
              },
            }
          : // Both together say that the issues on this server are meant.
            { has_issues: true, internal_tracker: {} },
      ),
    explain: (error) => {
      const field = FIELDS[error.code ?? ''];
      return field && { at: field, text: inWords(error) };
    },
    saved: t.savedParts,
  });
  return (
    <form class="form" ref={keep} onSubmit={submit} novalidate>
      <FormError text={at('form')} />
      <fieldset class="plain form" disabled={repo().archived}>
        <div onChange={(event) => pick(event, 'where', setWhere)}>
          <Choices
            name="where"
            label={t.issuesWhere}
            hideLabel
            value={where()}
            hint={tracker() && where() === 'here' ? t.issuesHereForgets : undefined}
            options={choices(PLACES, where())}
          />
        </div>
        <Show when={where() === 'elsewhere'}>
          <TextField
            name="tracker-url"
            label={t.trackerUrl}
            value={tracker()?.url}
            placeholder="https://tracker.example.org/engine"
            error={at('tracker-url')}
            exact
          />
          <TextField
            name="tracker-format"
            label={t.trackerFormat}
            hint={t.trackerFormatHint}
            value={tracker()?.format}
            placeholder="https://tracker.example.org/engine/{index}"
            error={at('tracker-format')}
            exact
          />
          <div onChange={(event) => pick(event, 'tracker-style', setStyle)}>
            <Choices
              name="tracker-style"
              label={t.trackerStyle}
              value={style()}
              options={choices(STYLES, style())}
            />
          </div>
          <Show when={style() === 'regexp'}>
            <TextField
              name="tracker-pattern"
              label={t.trackerPattern}
              hint={t.trackerPatternHint}
              value={tracker()?.pattern}
              placeholder="BUG-(\d+)"
              error={at('tracker-pattern')}
              exact
            />
          </Show>
        </Show>
      </fieldset>
      <Show when={!repo().archived}>
        <SendButton busy={busy()} quiet>
          {settings.save}
        </SendButton>
      </Show>
    </form>
  );
}

/** What issues and merge requests can do besides. */
function Working(props: { data: PartsData }) {
  const repo = () => props.data.repo;
  const { busy, at, submit, keep } = createSettingsForm<
    'dependencies' | 'time' | 'time-by-writers'
  >({
    send: (values) =>
      changeRepo(repo(), {
        internal_tracker: {
          enable_issue_dependencies: values.dependencies === 'on',
          enable_time_tracker: values.time === 'on',
          allow_only_contributors_to_track_time: values['time-by-writers'] === 'on',
        },
      }),
    saved: t.savedParts,
  });
  return (
    <Part title={t.working}>
      <form class="form" ref={keep} onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <fieldset class="ticks" aria-label={t.working}>
          <Tick
            name="dependencies"
            on={props.data.dependencies}
            words={t.dependencies}
            hint={t.dependenciesHint}
            isFixed={repo().archived}
          />
          <Tick
            name="time"
            on={props.data.time}
            words={t.time}
            hint={t.timeHint}
            isFixed={repo().archived}
          />
          <Tick
            name="time-by-writers"
            on={props.data.time_by_writers}
            words={t.timeByWriters}
            hint={t.timeByWritersHint}
            isFixed={repo().archived}
          />
        </fieldset>
        <Show when={!repo().archived}>
          <SendButton busy={busy()} quiet>
            {settings.save}
          </SendButton>
        </Show>
      </form>
    </Part>
  );
}
