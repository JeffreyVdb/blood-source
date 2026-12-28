import { createSignal, For, Show } from 'solid-js';
import * as t from '#texts/large-files';
import type { Repo } from '../../api/shapes';
import type { LargeSetup } from '../../api/shapes-settings';
import { repoAddress } from '../../app/addresses';
import { sizeInWords } from '../../app/size';
import { CopyButton } from '../../design/CopyButton';
import { Choices, FormError, SendButton, TextField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { createSettingsForm } from '../settings/form';
import { NotOffered, Part } from '../settings/parts';
import { KINDS, setUpLargeFiles, type SetUp } from './large-setup';
import { Tick } from './Tick';

const INSTALL = 'git lfs install';
const FETCH = "git lfs pull --include='images/**' --exclude=''";

/** Sets Git LFS up with one commit, or with a merge request. */
export function LargeSetupForm(props: { repo: Repo; setup: LargeSetup }) {
  const [made, setMade] = createSignal<SetUp>();
  const now = () => props.setup;
  const kinds = () =>
    KINDS.flatMap(({ name, words }) => {
      const kind = now().kinds.find((one) => one.name === name);
      return kind ? [{ ...kind, words }] : [];
    });
  const isDone = () =>
    (now().left_out || now().own_left_out !== null) && now().kinds.every(({ on }) => on);
  const { busy, at, submit, keep } = createSettingsForm<string>({
    check: (values) =>
      kinds().some(({ name, on }) => !on && values[name] === 'on') ||
      values.patterns?.trim() ||
      values.leave_out === 'on'
        ? undefined
        : { at: 'form', text: t.chooseKind },
    send: async (values) => {
      const { repo, setup } = props;
      setMade(undefined);
      setMade(
        await setUpLargeFiles(repo, {
          kinds: kinds().flatMap(({ name, on }) => (!on && values[name] === 'on' ? [name] : [])),
          patterns: (values.patterns ?? '').split(/[\s,]+/).filter(Boolean),
          leave_out: values.leave_out === 'on',
          propose: !setup.empty && (!setup.may_push || values.how === 'propose'),
        }),
      );
    },
    adds: true,
    explain: (error) =>
      error.code === 'bad-file-kinds'
        ? { at: 'patterns', text: error.message }
        : error.code === 'nothing-changed'
          ? { at: 'form', text: t.nothingToSetUp }
          : undefined,
  });
  const about = (kind: LargeSetup['kinds'][number]) => {
    const patterns = [...new Set(kind.patterns.map((one) => one.toLowerCase()))].join(', ');
    if (kind.on) return t.kindOn({ patterns });
    if (kind.ordinary === 0) return patterns;
    return t.kindOrdinary({ patterns, count: kind.ordinary, size: sizeInWords(kind.bytes) });
  };
  return (
    <Part title={t.setup} about={t.setupAbout}>
      <Show when={!props.repo.archived} fallback={<NotOffered>{t.setupArchived}</NotOffered>}>
        <div role="status">
          <Show when={made()} keyed>
            {(done) => (
              <p class="set-up">
                <Icon name="check" />
                <Show
                  when={done.merge_request}
                  fallback={
                    <a href={`${repoAddress(props.repo)}/commit/${done.commit}`}>
                      {t.wasSetUp({ branch: done.branch })}
                    </a>
                  }
                >
                  {(number) => (
                    <a href={`${repoAddress(props.repo)}/pulls/${number()}`}>
                      {t.wasProposed({ number: number() })}
                    </a>
                  )}
                </Show>
              </p>
            )}
          </Show>
        </div>
        <form class="form" ref={keep} onSubmit={submit} novalidate>
          <FormError text={at('form')} />
          <fieldset class="ticks large-kinds">
            <legend>{t.kinds}</legend>
            <For each={kinds()} keyed={(kind) => kind.name}>
              {(kind) => (
                <label class="choice">
                  <input
                    type="checkbox"
                    name={kind().name}
                    checked={kind().on}
                    disabled={kind().on}
                  />
                  <span>
                    <strong>{kind().words}</strong>
                    <span class="hint">{about(kind())}</span>
                  </span>
                </label>
              )}
            </For>
          </fieldset>
          <TextField
            name="patterns"
            label={t.patterns}
            hint={t.patternsHint}
            error={at('patterns')}
          />
          <Show when={now().others.length > 0}>
            <p class="muted small">{t.othersOn({ patterns: now().others.join(', ') })}</p>
          </Show>
          <Show
            when={now().own_left_out}
            fallback={
              <Show when={!now().left_out} fallback={<p class="muted">{t.leftOutAlready}</p>}>
                <Tick name="leave_out" on={false} words={t.leaveOut} hint={t.leaveOutHint} />
              </Show>
            }
          >
            {(patterns) => <p class="muted">{t.ownLeftOut({ patterns: patterns() })}</p>}
          </Show>
          <Show when={!now().empty} fallback={<p>{t.isFirst({ branch: now().branch })}</p>}>
            <Show when={now().may_push} fallback={<p>{t.onlyPropose({ branch: now().branch })}</p>}>
              <Choices
                name="how"
                label={t.how}
                value="commit"
                options={[
                  { value: 'commit', words: t.commitTo({ branch: now().branch }) },
                  { value: 'propose', words: t.propose, hint: t.proposeHint },
                ]}
              />
            </Show>
          </Show>
          <Changes />
          <SendButton busy={busy()} quiet={isDone()}>
            {t.setUp}
          </SendButton>
        </form>
      </Show>
    </Part>
  );
}

/** What it means for people, before they decide. */
export function Changes() {
  return (
    <details class="more">
      <summary>{t.whatChanges}</summary>
      <div class="stack prose">
        <p>{t.changesNew}</p>
        <p>{t.changesWithout}</p>
        <p>{t.changesInstall}</p>
        <Command text={INSTALL} />
        <p>{t.changesFetch}</p>
        <Command text={FETCH} />
      </div>
    </details>
  );
}

/** Something to run in a terminal. */
export function Command(props: { text: string }) {
  return (
    <div class="command">
      <pre tabindex="0">{props.text}</pre>
      <CopyButton label={t.copyCommands} text={props.text} />
    </div>
  );
}
