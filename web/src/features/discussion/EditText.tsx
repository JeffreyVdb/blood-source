import { createSignal, onSettled, Show, untrack } from 'solid-js';
import * as fields from '#texts/fields';
import * as settings from '#texts/settings';
import * as t from '#texts/discussion';
import { ApiError } from '../../api/client';
import type { Someone } from '../../api/shapes';
import type { Text } from '../../api/shapes-issues';
import { createForm } from '../../app/form';
import { Dialog } from '../../design/Dialog';
import { FormError, SendButton } from '../../design/Field';
import { changedText, changeIn, draftOf, getText, oursOf, type TextPlace } from './api';
import { Conflict } from './Conflict';
import { createDraft } from './draft-form';
import { DraftNote } from './DraftNote';
import { MarkdownEditor, type Writing } from './MarkdownEditor';

/** Changes a text that is there. If somebody else did so meanwhile, it shows both. */
export function EditText(props: {
  place: TextPlace;
  text: Text;
  label: string;
  people?: Someone[];
  /** A comment has to say something. The text of an issue need not. */
  required?: boolean;
  onClose: () => void;
}) {
  let writing!: Writing;
  // Several texts of a page can be changed at once, and each field needs a name of its own.
  const name = untrack(() => {
    const { comment, line, review } = props.place;
    const id = comment ?? line ?? review;
    return id === undefined ? 'body' : `body-${id}`;
  });
  const body = untrack(() => props.text.body ?? '');
  /** What the server had when the writing began, or when somebody saw that it had changed. */
  let base = untrack(() => ({ body, version: props.text.version }));
  const [conflict, setConflict] = createSignal<{ saved: string; mine: string }>();
  const draft = createDraft({
    place: () => draftOf(props.place),
    version: () => base.version,
    onRestore: ({ version }) => {
      // It began with an older text, which is not known any more. The server will say so.
      if (version !== undefined && version !== base.version) base = { body: '\0', version };
    },
  });
  onSettled(() => writing.focus());

  const [isLeaving, setLeaving] = createSignal(false);
  const leave = () => {
    draft.sent();
    props.onClose();
  };

  const save = async (text: string): Promise<void> => {
    const { place, onClose } = untrack(() => ({ ...props }));
    try {
      await changeIn(place.repo, 'PATCH', oursOf(place), changedText(place, text, base.version));
    } catch (error) {
      if (!(error instanceof ApiError) || error.code !== 'outdated') throw error;
      const now = await getText(place);
      const isSame = now.body === base.body || now.body === text;
      base = { body: now.body, version: now.version };
      // Only its title was changed, or somebody had the same idea.
      if (isSame) return save(text);
      setConflict({ saved: now.body, mine: text });
      return;
    }
    draft.sent();
    onClose();
  };
  const { busy, at, submit } = createForm<string>({
    check: (values) =>
      props.required && !values[name]?.trim() ? { at: name, text: t.writeSomething } : undefined,
    send: (values) => save(values[name] ?? ''),
    explain: (error) =>
      error.code === 'text-too-long' ? { at: name, text: error.message } : undefined,
  });
  return (
    <form class="writing-form" ref={draft.keep} onSubmit={submit} novalidate>
      <DraftNote draft={draft} />
      <FormError text={at('form')} />
      <Show when={conflict()}>
        {(both) => (
          <Conflict
            saved={both().saved}
            mine={both().mine}
            onTake={() => {
              writing.set(both().saved);
              setConflict(undefined);
              writing.focus();
            }}
          />
        )}
      </Show>
      <MarkdownEditor
        repo={props.place.repo}
        name={name}
        label={props.label}
        labelled="hidden"
        value={body}
        hint={body ? t.staysVisible : undefined}
        people={props.people}
        busy={busy()}
        error={at(name)}
        ref={(it) => (writing = it)}
      />
      <div class="writing-end">
        <SendButton busy={busy()}>{conflict() ? t.saveMine : settings.save}</SendButton>
        <button
          class="button quiet"
          type="button"
          onClick={() => (writing.text() === body ? leave() : setLeaving(true))}
        >
          {fields.cancel}
        </button>
      </div>
      <Show when={isLeaving()}>
        <Dialog title={t.throwAwayTitle} onClose={() => setLeaving(false)}>
          <p>{t.throwAwayAbout}</p>
          <div class="choices">
            <button class="button" type="button" onClick={leave}>
              {t.throwAway}
            </button>
            <button class="button quiet" type="button" onClick={() => setLeaving(false)}>
              {t.writeOn}
            </button>
          </div>
        </Dialog>
      </Show>
    </form>
  );
}
