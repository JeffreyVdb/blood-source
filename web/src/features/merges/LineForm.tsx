import { onSettled, Show, untrack } from 'solid-js';
import * as d from '#texts/discussion';
import * as fields from '#texts/fields';
import * as t from '#texts/one-merge';
import { createForm } from '../../app/form';
import { FormError, SendButton } from '../../design/Field';
import { createDraft } from '../discussion/draft-form';
import { DraftNote } from '../discussion/DraftNote';
import { MarkdownEditor, type Writing } from '../discussion/MarkdownEditor';
import type { Here } from './here';

/**
 * The field for a comment at a line, or for an answer to one. It is sent at once, or it waits in the
 * review of whoever writes it. Once a review has begun, everything goes there unless they say
 * otherwise.
 */
export function LineForm(props: {
  here: Here;
  /** Names the draft and the field: `R12` of a file, or the conversation. */
  place: string;
  label: string;
  /** The words of the button that sends it at once. */
  action: string;
  send: (body: string, pending: boolean) => Promise<unknown>;
  onClose: () => void;
}) {
  let writing!: Writing;
  // It is an id, too, and those have no spaces in them.
  const name = untrack(() => `line-${props.place.replace(/[^A-Za-z0-9]+/g, '-')}`);
  const hasReview = () => props.here.talks().pending_review !== null;
  let waits: boolean | undefined;
  const draft = createDraft({
    place: () => `${props.here.repo().id}/pulls/${props.here.merge().number}/line/${props.place}`,
  });
  const { busy, at, submit } = createForm<string>({
    check: (values) => (values[name]?.trim() ? undefined : { at: name, text: d.writeSomething }),
    send: async (values) => {
      const { send, onClose } = untrack(() => ({ ...props }));
      const isPending = waits ?? hasReview();
      waits = undefined;
      await send(values[name] ?? '', isPending);
      draft.sent();
      onClose();
    },
    explain: (error) =>
      error.code === 'text-too-long' ? { at: name, text: error.message } : undefined,
  });
  onSettled(() => writing.focus());
  return (
    <form class="writing-form talk-form" ref={draft.keep} onSubmit={submit} novalidate>
      <DraftNote draft={draft} />
      <FormError text={at('form')} />
      <MarkdownEditor
        repo={props.here.repo()}
        name={name}
        label={props.label}
        people={props.here.people()}
        small
        busy={busy()}
        error={at(name)}
        ref={(it) => (writing = it)}
      />
      <div class="writing-end">
        <SendButton busy={busy()}>{hasReview() ? t.addToReview : props.action}</SendButton>
        <button
          class="button quiet"
          type="submit"
          disabled={busy()}
          onClick={() => (waits = !hasReview())}
        >
          {hasReview() ? t.sendAtOnce : t.beginReview}
        </button>
        <button class="button quiet" type="button" onClick={() => props.onClose()}>
          {fields.cancel}
        </button>
      </div>
      <Show when={!hasReview()}>
        <p class="muted small">{t.beginReviewAbout}</p>
      </Show>
    </form>
  );
}
