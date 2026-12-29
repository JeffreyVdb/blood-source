import { createSignal, createUniqueId, For, Show } from 'solid-js';
import * as fields from '#texts/fields';
import * as t from '#texts/facts';
import type { Repo } from '../../api/shapes';
import type { IssueLine, Links } from '../../api/shapes-issues';
import { repoAddress } from '../../app/addresses';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { createAct, finishPanel } from '../settings/act';
import { changeIn, findIssues, forgejo, type FoundIssue } from './api';
import { Fact } from './Facts';
import { type Named, readNamed } from './links';
import { StateIcon } from './State';

type Way = 'dependencies' | 'blocks';

/** What an issue or merge request waits for, and what waits for it. */
export function Dependencies(props: {
  repo: Repo;
  number: number;
  links: Links | null;
  /** Whether somebody may change what this one waits for. */
  may: boolean;
}) {
  const { attempt, busy, pending, error } = createAct();
  const [panel, setPanel] = createSignal<string>();
  const [at, setAt] = createSignal<Way>();
  const change = (way: Way, method: 'POST' | 'DELETE', other: Named) => {
    setAt(way);
    const { repo, number } = props;
    return attempt(way, () =>
      changeIn(repo, method, `${forgejo(repo)}/issues/${number}/${way}`, other),
    );
  };
  const isHere = (one: IssueLine) =>
    one.owner === props.repo.owner && one.repository === props.repo.name;

  const list = (way: Way, name: string, label: string, all: IssueLine[]) => (
    <Fact
      name={name}
      shown={props.may || all.length > 0}
      busy={busy(way)}
      error={panel() !== way && at() === way ? error() : undefined}
      chooser={
        <Show when={props.may}>
          <Adder
            repo={props.repo}
            number={props.number}
            way={way}
            label={label}
            pending={pending()}
            error={panel() === way && at() === way ? error() : undefined}
            onToggle={(open) => setPanel(open ? way : undefined)}
            onAdd={(other) => change(way, 'POST', other)}
          />
        </Show>
      }
    >
      <Show when={all.length > 0} fallback={<span class="muted">{t.none}</span>}>
        <ul class="fact-links">
          <For each={all} keyed={(one) => `${one.owner}/${one.repository}#${one.number}`}>
            {(one) => (
              <li>
                <StateIcon of={one()} />
                <a
                  href={`${repoAddress({ owner: one().owner, name: one().repository })}/${one().merge ? 'pulls' : 'issues'}/${one().number}`}
                >
                  <bdi>{one().title}</bdi>{' '}
                  <span class="muted num">
                    <Show when={!isHere(one())}>
                      {one().owner}/{one().repository}
                    </Show>
                    #{one().number}
                  </span>
                </a>
                {/* What waits elsewhere is changed there, by those who may. */}
                <Show when={props.may && (way === 'dependencies' || isHere(one()))}>
                  <button
                    class="icon-button"
                    type="button"
                    disabled={pending()}
                    aria-label={t.removeLink({ title: one().title })}
                    title={t.removeLink({ title: one().title })}
                    onClick={() =>
                      void change(way, 'DELETE', {
                        index: one().number,
                        owner: one().owner,
                        repo: one().repository,
                      })
                    }
                  >
                    <Icon name="close" />
                  </button>
                </Show>
              </li>
            )}
          </For>
        </ul>
      </Show>
    </Fact>
  );

  return (
    <Show when={props.links}>
      {(links) => (
        <dl class="issue-facts more-facts">
          {list('dependencies', t.waitsFor, t.addWaitsFor, links().waits_for)}
          {list('blocks', t.blocks, t.addBlocks, links().blocks)}
        </dl>
      )}
    </Show>
  );
}

/** A small form for one more. What is typed is looked for in this repository. */
function Adder(props: {
  repo: Repo;
  number: number;
  way: Way;
  label: string;
  pending: boolean;
  error?: string;
  onToggle: (open: boolean) => void;
  onAdd: (other: Named) => Promise<boolean>;
}) {
  const list = createUniqueId();
  const id = () => `link-${props.way}`;
  const [found, setFound] = createSignal<FoundIssue[]>([]);
  const [wrong, setWrong] = createSignal(false);
  let asking: AbortController | undefined;
  const look = async (words: string) => {
    asking?.abort();
    const mine = (asking = new AbortController());
    try {
      const all = await findIssues(props.repo, words.replace(/^#/, ''), mine.signal);
      if (!mine.signal.aborted) setFound(all.filter(({ number }) => number !== props.number));
    } catch {
      // Without help the number can still be typed.
    }
  };
  return (
    <Menu
      kind="panel"
      disabled={props.pending}
      class="icon-button"
      align="end"
      label={props.label}
      title={props.label}
      button={<Icon name="plus" />}
      onToggle={(open) => {
        props.onToggle(open);
        setWrong(false);
        if (open) void look('');
      }}
    >
      {(close) => (
        <form
          class="form"
          novalidate
          onSubmit={(event) => {
            event.preventDefault();
            if (props.pending) return;
            const form = event.currentTarget;
            const typed = new FormData(form).get(id());
            const other = readNamed(typeof typed === 'string' ? typed : '', location.origin);
            setWrong(!other);
            if (!other) return;
            void finishPanel(form, close, props.onAdd(other));
          }}
        >
          <div class="field">
            <label for={id()}>{t.whichOne}</label>
            <input
              class="input"
              id={id()}
              name={id()}
              type="text"
              readonly={props.pending}
              list={list}
              autocomplete="off"
              autocapitalize="none"
              spellcheck="false"
              aria-invalid={wrong() || props.error ? 'true' : undefined}
              aria-describedby={`${id()}-note`}
              onInput={(event) => void look(event.currentTarget.value)}
            />
            <datalist id={list}>
              <For each={found()}>{(one) => <option value={`#${one.number} ${one.title}`} />}</For>
            </datalist>
            <p
              role={wrong() || props.error ? 'alert' : undefined}
              class={wrong() || props.error ? 'error' : 'hint'}
              id={`${id()}-note`}
            >
              {wrong()
                ? t.noNumber
                : (props.error ?? t.whichOneHint({ code: (words) => <code>{words}</code> }))}
            </p>
          </div>
          <div class="choices">
            <button class="button" type="submit" disabled={props.pending}>
              {t.add}
            </button>
            <button class="button quiet" type="button" disabled={props.pending} onClick={close}>
              {fields.cancel}
            </button>
          </div>
        </form>
      )}
    </Menu>
  );
}
