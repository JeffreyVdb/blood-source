import type { JSX } from '@solidjs/web';
import { createEffect, createMemo, createSignal, createUniqueId, For, Show } from 'solid-js';
import * as common from '#texts/common';
import * as t from '#texts/chooser';
import { inWords } from '../../api/client';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import './discussion.css';

export interface Option {
  key: string;
  /** What is looked for, and shown unless there is `look`. */
  words: string;
  look?: JSX.Element;
  /** A second line. */
  about?: string;
  /** Of those with the same one, only one can be chosen: `priority` of `priority/high`. */
  group?: string;
  /** Stands above all others and is always there: 'No milestone'. */
  first?: boolean;
}

/** More than this are not drawn. The search finds the others. */
const MOST = 200;

/**
 * A button with a list of what can be chosen, and a search in it. With `many`, several can be, and
 * they are given back when the list closes. Without, a click on one is the choice.
 */
export function Chooser(props: {
  /** What is chosen here: 'Labels'. */
  label: string;
  /** The button. Its name is `label` if it has only an icon. */
  button: JSX.Element;
  class?: string;
  named?: 'by-label';
  align?: 'start' | 'end';
  /** Asked when it opens, and before, when somebody points at the button. */
  load: () => Promise<Option[]>;
  chosen: string[];
  many?: boolean;
  onChoose?: (keys: string[]) => void;
  /** In place of `onChoose`: each choice is a link. */
  to?: (key: string) => string;
  /** When there is nothing to choose: what to do about it. */
  none: JSX.Element;
  /** Below the list. */
  end?: JSX.Element;
}) {
  const id = createUniqueId();
  const [options, setOptions] = createSignal<Option[]>();
  const [wrong, setWrong] = createSignal<string>();
  const [words, setWords] = createSignal('');
  const [now, setNow] = createSignal<string[]>([]);
  const [isOpen, setOpen] = createSignal(false);
  let panel!: HTMLDivElement;
  let search: HTMLInputElement | undefined;

  const load = async () => {
    setWrong(undefined);
    try {
      setOptions(await props.load());
    } catch (error) {
      setWrong(inWords(error));
    }
  };
  const toggled = (open: boolean) => {
    setOpen(open);
    if (open) {
      setNow(props.chosen);
      setWords('');
      if (search) search.value = '';
      void load();
    } else if (props.many && !props.to) {
      const same =
        now().length === props.chosen.length && now().every((key) => props.chosen.includes(key));
      if (!same) props.onChoose?.(now());
    }
  };
  const fitting = createMemo(() => {
    const start = words().trim().toLowerCase();
    const all = (options() ?? []).filter(
      (one) => !start || `${one.words} ${one.about ?? ''}`.toLowerCase().includes(start),
    );
    // What is chosen stands first, as it was when the list opened.
    const { chosen } = props;
    const rank = (one: Option) => (one.first ? 0 : chosen.includes(one.key) ? 1 : 2);
    return all.sort((a, b) => rank(a) - rank(b));
  });
  const choose = (one: Option, close: () => void) => {
    if (!props.many) {
      close();
      props.onChoose?.([one.key]);
      return;
    }
    setNow((before) => {
      if (before.includes(one.key)) return before.filter((key) => key !== one.key);
      const others = one.group
        ? (options() ?? []).filter(({ group }) => group === one.group).map(({ key }) => key)
        : [];
      return [...before.filter((key) => !others.includes(key)), one.key];
    });
  };
  // A list that was opened while its options were on their way: still below its button.
  createEffect(
    () => options()?.length,
    () => void window.dispatchEvent(new Event('resize')),
  );

  const step = (event: KeyboardEvent) => {
    const by = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    const all = [...panel.querySelectorAll<HTMLElement>('.option')];
    if (event.key === 'Enter' && event.target === search) {
      event.preventDefault();
      if (words().trim()) all[0]?.click();
      return;
    }
    if (!by || all.length === 0) return;
    event.preventDefault();
    const at = all.indexOf(document.activeElement as HTMLElement) + by;
    if (at < 0) search?.focus();
    else all[Math.min(at, all.length - 1)]?.focus();
  };

  return (
    // The menu is told about a pointer or the focus here, to have its options when it opens.
    <span class="chooser" onPointerEnter={() => options() || void load()}>
      <Menu
        kind="panel"
        align={props.align}
        class={props.class}
        label={props.named === 'by-label' ? props.label : undefined}
        title={props.named === 'by-label' ? props.label : undefined}
        button={props.button}
        onToggle={toggled}
      >
        {(close) => (
          <div class="choose" ref={(element) => (panel = element)} onKeyDown={step}>
            <p class="choose-title" id={id}>
              {props.label}
            </p>
            <input
              ref={(element) => (search = element)}
              // The list is still hidden when we hear of it, so the browser gives this the focus.
              autofocus
              class="input"
              type="search"
              aria-label={t.search}
              placeholder={t.search}
              autocomplete="off"
              autocapitalize="none"
              spellcheck="false"
              onInput={(event) => setWords(event.currentTarget.value)}
            />
            <Show when={wrong()}>
              {(words) => (
                <p class="error" role="alert">
                  <Icon name="issue" />
                  <span>
                    {words()}{' '}
                    <button class="as-link" type="button" onClick={() => void load()}>
                      {common.tryAgain}
                    </button>
                  </span>
                </p>
              )}
            </Show>
            <Show
              when={options()}
              fallback={
                <Show when={isOpen() && !wrong()}>
                  <p class="muted late">{common.loading}</p>
                </Show>
              }
            >
              {(all) => (
                <Show when={all().length > 0} fallback={<div class="muted">{props.none}</div>}>
                  <div class="choose-list" role="group" aria-labelledby={id}>
                    <For each={fitting().slice(0, MOST)} keyed={(one) => one.key}>
                      {(one) => (
                        <OptionRow
                          option={one()}
                          many={props.many ?? false}
                          to={props.to?.(one().key)}
                          chosen={(props.to ? props.chosen : now()).includes(one().key)}
                          onChoose={() => choose(one(), close)}
                        />
                      )}
                    </For>
                  </div>
                  <Show when={fitting().length === 0}>
                    <p class="muted">{t.nothingFits}</p>
                  </Show>
                  <Show when={fitting().length > MOST}>
                    <p class="muted small">{t.searchForMore({ count: fitting().length - MOST })}</p>
                  </Show>
                </Show>
              )}
            </Show>
            <p class="sr" role="status">
              {words().trim() && options() ? t.found({ count: fitting().length }) : ''}
            </p>
            <Show when={props.end}>
              <div class="choose-end small">{props.end}</div>
            </Show>
          </div>
        )}
      </Menu>
    </span>
  );
}

function OptionRow(props: {
  option: Option;
  many: boolean;
  to?: string;
  chosen: boolean;
  onChoose: () => void;
}) {
  const content = () => (
    <>
      <span class="option-mark">{props.chosen ? <Icon name="check" /> : null}</span>
      <span class="option-words">
        {props.option.look ?? <span dir="auto">{props.option.words}</span>}
        <Show when={props.option.about}>
          <span class="muted small" dir="auto">
            {props.option.about}
          </span>
        </Show>
      </span>
    </>
  );
  return (
    <Show
      when={props.to}
      fallback={
        <button
          class="option"
          type="button"
          role={props.many ? 'checkbox' : 'radio'}
          aria-checked={props.chosen ? 'true' : 'false'}
          onClick={() => props.onChoose()}
        >
          {content()}
        </button>
      }
    >
      {(to) => (
        <a class="option" href={to()} aria-current={props.chosen ? 'true' : undefined}>
          {content()}
        </a>
      )}
    </Show>
  );
}
