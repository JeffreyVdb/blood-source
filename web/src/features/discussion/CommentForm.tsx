import type { JSX } from '@solidjs/web';
import { createSignal, onSettled, untrack } from 'solid-js';
import * as t from '#texts/discussion';
import * as writingTexts from '#texts/writing';
import { ApiError } from '../../api/client';
import type { Repo, Someone } from '../../api/shapes';
import { createForm } from '../../app/form';
import { FormError, SendButton } from '../../design/Field';
import { changeIn, forgejo } from './api';
import { createDraft } from './draft-form';
import { DraftNote } from './DraftNote';
import { MarkdownEditor, type Writing } from './MarkdownEditor';
import './discussion.css';

/** What other buttons beside this field may need: closing says first what was typed. */
export interface Commenting {
  hasText: () => boolean;
  /** Sends what was typed, if anything. Fails like any change. */
  send: () => Promise<void>;
}

/** The field for a new comment on an issue or merge request. */
export function CommentForm(props: {
  repo: Repo;
  number: number;
  people?: Someone[];
  /** Another button of the page is the filled one. */
  quiet?: boolean;
  ref?: (writing: Writing) => void;
  /** More buttons at the end, such as for closing. */
  children?: (commenting: Commenting) => JSX.Element;
}) {
  let writing!: Writing;
  const [hasText, setHasText] = createSignal(false);
  const look = () => {
    setHasText(writing.text().trim() !== '');
  };
  const draft = createDraft({
    place: () => `${props.repo.id}/issues/${props.number}/comment`,
    onRestore: look,
  });
  onSettled(look);

  const send = async (body = writing.text()) => {
    if (writing.isUploading()) throw new ApiError('status', writingTexts.stillUploading);
    if (!body.trim()) return;
    const { repo, number } = untrack(() => ({ ...props }));
    await changeIn(repo, 'POST', `${forgejo(repo)}/issues/${number}/comments`, { body });
    draft.sent();
    writing.set('');
    draft.sent();
  };
  const { busy, at, submit } = createForm<'comment'>({
    check: ({ comment }) =>
      comment.trim() ? undefined : { at: 'comment', text: t.writeSomething },
    send: ({ comment }) => send(comment),
    explain: (error) =>
      error.code === 'text-too-long' ? { at: 'comment', text: error.message } : undefined,
  });
  return (
    <form
      class="writing-form new-comment"
      ref={draft.keep}
      onSubmit={submit}
      onInput={look}
      novalidate
    >
      <h2 class="title">{t.newComment}</h2>
      <DraftNote draft={draft} />
      <FormError text={at('form')} />
      <MarkdownEditor
        repo={props.repo}
        name="comment"
        label={t.newComment}
        labelled="hidden"
        placeholder={t.commentPlaceholder}
        people={props.people}
        busy={busy()}
        error={at('comment')}
        ref={(it) => {
          writing = it;
          props.ref?.(it);
        }}
      />
      <div class="writing-end">
        <SendButton busy={busy()} quiet={props.quiet}>
          {t.comment}
        </SendButton>
        {props.children?.({ hasText, send: () => send() })}
      </div>
    </form>
  );
}
