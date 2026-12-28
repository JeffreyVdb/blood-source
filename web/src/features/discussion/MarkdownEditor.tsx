import type { JSX } from '@solidjs/web';
import {
  createEffect,
  createSignal,
  createUniqueId,
  For,
  onCleanup,
  onSettled,
  Show,
  untrack,
} from 'solid-js';
import * as common from '#texts/common';
import * as t from '#texts/writing';
import { inWords } from '../../api/client';
import type { Repo, Someone } from '../../api/shapes';
import { keyCaps } from '../../app/actions';
import { isRightToLeft } from '../../app/language';
import { Avatar } from '../../design/Avatar';
import { Icon } from '../../design/Icon';
import { Markdown } from '../source/Markdown';
import { getRendered } from './api';
import { caretAt } from './caret';
import {
  format,
  linkTo,
  mentionAt,
  moved,
  onEnter,
  onOwnLine,
  quoted,
  type Edit,
  type Format,
  type Mention,
} from './editing';
import { StateIcon } from './State';
import { UploadList } from './UploadList';
import { createUploads } from './uploads';
import { moreFor, peopleHere, type Suggestion } from './suggestions';
import { WritingIcon, type WritingIconName } from './WritingIcon';
import './discussion.css';

/** What the page around an editor can do with it. */
export interface Writing {
  text: () => string;
  /** Puts another text into it, as if somebody had typed it. */
  set: (text: string) => void;
  focus: () => void;
  /** Whether files are on their way into it. Its form cannot be sent then, and says so. */
  isUploading: () => boolean;
  /** Adds what somebody said as a quotation, and goes there. */
  quote: (said: string) => void;
}

const BUTTONS: { what: Format; words: string; icon?: WritingIconName; keys?: string }[] = [
  { what: 'heading', words: t.heading, icon: 'heading' },
  { what: 'bold', words: t.bold, icon: 'bold', keys: 'mod+b' },
  { what: 'italic', words: t.italic, icon: 'italic', keys: 'mod+i' },
  { what: 'code', words: t.code, icon: 'code' },
  { what: 'link', words: t.link },
  { what: 'quote', words: t.quotation, icon: 'quote' },
  { what: 'list', words: t.list, icon: 'list' },
  { what: 'numbers', words: t.numbers, icon: 'numbers' },
  { what: 'tasks', words: t.tasks, icon: 'tasks' },
];
const TYPING_MS = 90;

/**
 * A field for Markdown inside a form: with buttons, a preview, and suggestions after `@` and `#`.
 * Ctrl+Enter sends the form. The form reads the text by `name`, as it does from any other field.
 *
 *     <form onSubmit={submit}>
 *       <MarkdownEditor repo={repo} name="body" label="Your comment" ref={(it) => (writing = it)} />
 */
export function MarkdownEditor(props: {
  repo: Repo;
  name: string;
  label: string;
  /** `hidden` leaves the label to screen readers, where the place says what the field is for. */
  labelled?: 'hidden';
  /** What it begins with. */
  value?: string;
  placeholder?: string;
  hint?: JSX.Element;
  error?: string;
  /** The text is on its way: it can be read, and nothing can be typed. */
  busy?: boolean;
  /** Fewer lines at first, such as for a comment on a line of code. */
  small?: boolean;
  /** Those who take part here. They are suggested first. */
  people?: Someone[];
  /** No files can come into it: nothing would keep those of such a text. */
  noFiles?: boolean;
  /** Nobody is told of names in it, and `#1` is no link there: nothing is suggested. */
  noMentions?: boolean;
  /** What it will look like, where that is not what it would be in an issue. */
  render?: (text: string) => Promise<string>;
  ref?: (writing: Writing) => void;
}) {
  const id = createUniqueId();
  let field!: HTMLTextAreaElement;
  const [html, setHtml] = createSignal<string>();
  const [wrong, setWrong] = createSignal<string>();
  const [isLooking, setLooking] = createSignal(false);

  const edit = ({ from, to, put, select }: Edit) => {
    field.focus();
    field.setSelectionRange(from, to);
    // Only this way Ctrl+Z takes it back. It is old, and every browser has it.
    const isDone =
      from === to && !put
        ? true
        : put
          ? document.execCommand?.('insertText', false, put)
          : document.execCommand?.('delete');
    if (!isDone) {
      field.setRangeText(put, from, to);
      field.dispatchEvent(new Event('input', { bubbles: true }));
    }
    field.setSelectionRange(...select);
  };
  const selected = () => ({
    text: field.value,
    from: field.selectionStart,
    to: field.selectionEnd,
  });
  const write = () => {
    setLooking(false);
    // It can only get the focus once it is there again.
    queueMicrotask(() => field.focus());
  };
  const look = async () => {
    const text = field.value;
    setLooking(true);
    setWrong(undefined);
    setHtml(text.trim() ? undefined : '');
    if (!text.trim()) return;
    try {
      const rendered = await (props.render?.(text) ?? getRendered(props.repo, text));
      if (field.value === text) setHtml(rendered);
    } catch (error) {
      setWrong(inWords(error));
    }
  };
  // Files
  let chooser!: HTMLInputElement;
  const [isOver, setOver] = createSignal(false);
  const [waits, setWaits] = createSignal(false);
  /** Where each file comes into the text, while people go on typing in it. */
  const places = new Map<number, number>();
  let before = '';
  const follow = () => {
    if (places.size > 0)
      for (const [id, at] of places) places.set(id, moved(before, field.value, at));
    before = field.value;
  };
  const uploads = createUploads({
    repo: () => props.repo,
    onDone: ({ id }, file) => {
      follow();
      const at = Math.min(places.get(id) ?? field.value.length, field.value.length);
      places.delete(id);
      // Those that come after it, at the same place, stand behind it.
      const behind = [...places].filter(([, place]) => place === at).map(([other]) => other);
      const change = onOwnLine(field.value, at, linkTo(file));
      put(change);
      for (const other of behind) places.set(other, change.select[0]);
      if (!uploads.isBusy()) setWaits(false);
    },
  });
  /** Puts something into the text beside where somebody types, and leaves them there. */
  const put = ({ from, put, select: [end] }: Edit) => {
    const [start, stop, top] = [field.selectionStart, field.selectionEnd, field.scrollTop];
    const later = (at: number) => (at < from ? at : at === from ? end : at + put.length);
    const isHere = document.activeElement === field && !field.readOnly;
    field.setSelectionRange(from, from);
    if (!isHere || !document.execCommand?.('insertText', false, put)) {
      field.setRangeText(put, from, from);
      field.dispatchEvent(new Event('input', { bubbles: true }));
    }
    field.setSelectionRange(later(start), later(stop));
    field.scrollTop = top;
  };
  const attach = (files: Iterable<File>) => {
    if (props.busy) return;
    follow();
    const at = isLooking() ? field.value.length : field.selectionEnd;
    for (const { id } of uploads.add(files)) places.set(id, at);
  };
  const mayDrop = (event: DragEvent) =>
    !props.noFiles && !props.busy && event.dataTransfer?.types.includes('Files') === true;
  const over = (event: DragEvent) => {
    if (!mayDrop(event)) return;
    event.preventDefault();
    event.dataTransfer!.dropEffect = 'copy';
    setOver(true);
  };
  onSettled(() => {
    // Before the form itself hears of it: what is sent has to have its files.
    const { form } = field;
    const hold = (event: Event) => {
      if (!uploads.isBusy()) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      setWaits(true);
    };
    form?.addEventListener('submit', hold, true);
    return () => form?.removeEventListener('submit', hold, true);
  });

  untrack(() => props.ref)?.({
    isUploading: uploads.isBusy,
    text: () => field.value,
    set: (text) => {
      setLooking(false);
      field.value = text;
      field.dispatchEvent(new Event('input', { bubbles: true }));
    },
    focus: () => write(),
    quote: (said) => {
      setLooking(false);
      queueMicrotask(() => {
        edit(quoted(field.value, said));
        field.scrollIntoView({ block: 'center' });
      });
    },
  });

  // Suggestions
  const [mention, setMention] = createSignal<Mention>();
  const [found, setFound] = createSignal<Suggestion[]>([]);
  const [at, setAt] = createSignal(0);
  const isOpen = () => mention() !== undefined && found().length > 0;
  let list: HTMLUListElement | undefined;
  let left: AbortController | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const stopAsking = () => {
    clearTimeout(timer);
    left?.abort();
  };
  onCleanup(stopAsking);
  const close = () => {
    stopAsking();
    setMention(undefined);
    setFound([]);
  };
  const suggest = () => {
    if (props.noMentions) return;
    const now =
      field.selectionStart === field.selectionEnd
        ? mentionAt(field.value, field.selectionStart)
        : undefined;
    if (!now) return close();
    clearTimeout(timer);
    left?.abort();
    left = new AbortController();
    const { signal } = left;
    const here = now.sign === '@' ? peopleHere(props.people ?? [], now.words) : [];
    setMention(now);
    setAt(0);
    // What was found for one letter less stays until there is an answer.
    if (here.length > 0) setFound(here);
    timer = setTimeout(() => {
      moreFor(now, props.repo, here, signal).then(
        (all) => {
          if (!signal.aborted) setFound(all);
        },
        // Writing works without suggestions.
        () => signal.aborted || setFound(here),
      );
    }, TYPING_MS);
  };
  const take = (one: Suggestion | undefined) => {
    const now = mention();
    if (!one || !now) return;
    const end = now.from + one.put.length + 1;
    close();
    edit({ from: now.from, to: field.selectionStart, put: `${one.put} `, select: [end, end] });
    close();
  };
  createEffect(
    () => (isOpen() ? mention()?.from : undefined),
    (from) => {
      if (from === undefined || !list) return;
      const caret = caretAt(field, from);
      const across = isRightToLeft() ? field.clientWidth - caret.left : caret.left;
      const most = Math.max(0, field.clientWidth - list.offsetWidth);
      list.style.setProperty('inset-inline-start', `${Math.min(across, most)}px`);
      list.style.setProperty('top', `${field.offsetTop + caret.top + caret.height + 4}px`);
    },
  );
  createEffect(
    () => (isOpen() ? at() : -1),
    (at) => void list?.children[at]?.scrollIntoView?.({ block: 'nearest' }),
  );

  const onKeyDown = (event: KeyboardEvent) => {
    if (event.isComposing) return;
    const mod = event.ctrlKey || event.metaKey;
    if (mod && event.key === 'Enter') {
      event.preventDefault();
      close();
      field.form?.requestSubmit();
      return;
    }
    if (isOpen() && !mod) {
      const by = { ArrowDown: 1, ArrowUp: -1 }[event.key];
      if (by) {
        event.preventDefault();
        setAt((now) => (now + by + found().length) % found().length);
        return;
      }
      if (event.key === 'Enter' || event.key === 'Tab') {
        event.preventDefault();
        take(found()[at()]);
        return;
      }
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        close();
        return;
      }
    }
    const what =
      mod && !event.shiftKey && !event.altKey
        ? BUTTONS.find(({ keys }) => keys === `mod+${event.key.toLowerCase()}`)
        : undefined;
    const change = what
      ? format(selected(), what.what)
      : event.key === 'Enter' && !event.shiftKey && !mod
        ? onEnter(selected())
        : undefined;
    if (!change || props.busy) return;
    event.preventDefault();
    edit(change);
  };

  // One stop for the Tab key. The arrow keys go from one button to the next.
  const [button, setButton] = createSignal(0);
  const step = (event: KeyboardEvent & { currentTarget: HTMLElement }) => {
    const buttons = [...event.currentTarget.querySelectorAll('button')];
    const forth = isRightToLeft() ? 'ArrowLeft' : 'ArrowRight';
    const back = isRightToLeft() ? 'ArrowRight' : 'ArrowLeft';
    const { length } = buttons;
    const to = {
      [forth]: (button() + 1) % length,
      [back]: (button() + length - 1) % length,
      Home: 0,
      End: length - 1,
    }[event.key];
    if (to === undefined) return;
    event.preventDefault();
    setButton(to);
    buttons[to]?.focus();
  };

  const note = () => `${props.name}-note`;
  return (
    <div class="field writing">
      <label for={props.name} class={{ sr: props.labelled === 'hidden' }}>
        {props.label}
      </label>
      <div
        class={['writing-box', { dropping: isOver() }]}
        onDragEnter={over}
        onDragOver={over}
        onDragLeave={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setOver(false);
        }}
        onDrop={(event) => {
          setOver(false);
          if (!mayDrop(event)) return;
          event.preventDefault();
          attach(event.dataTransfer!.files);
        }}
      >
        <div class="writing-head">
          <div class="segments" role="group" aria-label={t.writeOrLook}>
            <button
              type="button"
              aria-pressed={isLooking() ? 'false' : 'true'}
              onClick={() => isLooking() && write()}
            >
              {t.writeText}
            </button>
            <button
              type="button"
              aria-pressed={isLooking() ? 'true' : 'false'}
              onClick={() => isLooking() || void look()}
            >
              {t.preview}
            </button>
          </div>
          <div
            class="writing-buttons"
            role="toolbar"
            aria-label={t.buttons}
            aria-controls={props.name}
            hidden={isLooking()}
            onKeyDown={step}
          >
            <For each={BUTTONS}>
              {(one, place) => (
                <button
                  class="icon-button"
                  type="button"
                  tabindex={button() === place() ? 0 : -1}
                  aria-label={one.words}
                  aria-keyshortcuts={one.keys
                    ?.replace('mod', 'Control')
                    .replace(/b|i$/, (key) => key.toUpperCase())}
                  title={one.keys ? `${one.words} (${keyCaps(one.keys).join('+')})` : one.words}
                  // The field keeps what is selected in it.
                  onMouseDown={(event) => event.preventDefault()}
                  onFocus={() => setButton(place())}
                  onClick={() => !props.busy && edit(format(selected(), one.what))}
                >
                  {one.icon ? <WritingIcon name={one.icon} /> : <Icon name="link" />}
                </button>
              )}
            </For>
            <Show when={!props.noFiles}>
              <button
                class="icon-button"
                type="button"
                tabindex={button() === BUTTONS.length ? 0 : -1}
                aria-label={t.attach}
                title={t.attachAbout}
                onMouseDown={(event) => event.preventDefault()}
                onFocus={() => setButton(BUTTONS.length)}
                onClick={() => !props.busy && chooser.click()}
              >
                <WritingIcon name="attach" />
              </button>
            </Show>
          </div>
          <input
            ref={(element) => (chooser = element)}
            type="file"
            multiple
            hidden
            aria-label={t.attach}
            onChange={() => {
              const files = [...(chooser.files ?? [])];
              // So that the same one can be chosen again.
              chooser.value = '';
              attach(files);
              field.focus();
            }}
          />
        </div>
        <textarea
          ref={(element) => (field = element)}
          class={['input', { short: props.small }]}
          id={props.name}
          name={props.name}
          dir="auto"
          placeholder={props.placeholder}
          defaultValue={props.value ?? ''}
          hidden={isLooking()}
          readonly={props.busy}
          aria-invalid={props.error ? 'true' : undefined}
          aria-describedby={note()}
          aria-autocomplete={props.noMentions ? undefined : 'list'}
          aria-controls={isOpen() ? id : undefined}
          aria-activedescendant={isOpen() ? `${id}-${at()}` : undefined}
          onInput={() => {
            follow();
            suggest();
          }}
          onPaste={(event) => {
            const from = event.clipboardData;
            // Words that come with a picture of themselves, as from a table, are words.
            if (props.noFiles || !from?.files.length || from.types.includes('text/plain')) return;
            event.preventDefault();
            attach(from.files);
          }}
          onKeyDown={onKeyDown}
          onClick={() => mention() && suggest()}
          onBlur={close}
        />
        <Show when={isLooking()}>
          <div class="writing-look" role="region" aria-label={t.preview} tabindex="0">
            <Show when={wrong()} fallback={<Looked html={html()} />}>
              {(words) => (
                <p class="error" role="alert">
                  <Icon name="issue" />
                  {words()}
                </p>
              )}
            </Show>
          </div>
        </Show>
        <ul
          ref={(element) => (list = element)}
          class="suggest-list writing-suggest sheet float"
          id={id}
          role="listbox"
          aria-label={mention()?.sign === '#' ? t.issuesThatFit : t.peopleThatFit}
          hidden={!isOpen()}
          onMouseDown={(event) => event.preventDefault()}
        >
          <For each={found()} keyed={(one) => one.put}>
            {(one, place) => (
              <li
                id={`${id}-${place()}`}
                role="option"
                aria-selected={at() === place() ? 'true' : 'false'}
                onPointerMove={() => setAt(place())}
                onClick={() => take(one())}
              >
                <Show when={one().issue}>
                  {(issue) => (
                    <>
                      <StateIcon of={{ ...issue(), draft: false }} />
                      <span class="cut" dir="auto">
                        {issue().title}
                      </span>
                      <span class="muted num">#{issue().number}</span>
                    </>
                  )}
                </Show>
                <Show when={one().person}>
                  {(person) => (
                    <>
                      <Avatar
                        account={person().account}
                        name={person().name}
                        agent={person().agent}
                      />
                      <strong class="cut">{person().account}</strong>
                      <span class="cut muted small" dir="auto">
                        {person().name === person().account ? '' : person().name}
                      </span>
                    </>
                  )}
                </Show>
              </li>
            )}
          </For>
        </ul>
        <p class="sr" role="status">
          {isOpen() ? t.suggestions({ count: found().length }) : ''}
        </p>
        <Show when={isOver()}>
          <p class="writing-drop" aria-hidden="true">
            {t.dropHere}
          </p>
        </Show>
      </div>
      <UploadList of={uploads} />
      <Show when={waits() && uploads.isBusy()}>
        <p class="error" role="alert">
          <Icon name="wait" />
          {t.stillUploading}
        </p>
      </Show>
      <div class="note" id={note()} role="alert">
        <Show when={props.error} fallback={<p class="hint">{props.hint}</p>}>
          <p class="error">
            <Icon name="issue" />
            {props.error}
          </p>
        </Show>
      </div>
    </div>
  );
}

function Looked(props: { html?: string }) {
  return (
    <Show
      when={props.html}
      fallback={
        <p class={['muted', { late: props.html === undefined }]}>
          {props.html === undefined ? common.loading : t.nothingToPreview}
        </p>
      }
    >
      {(html) => <Markdown html={html()} />}
    </Show>
  );
}
