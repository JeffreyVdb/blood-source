import { createSignal, Show, untrack } from 'solid-js';
import * as d from '#texts/discussion';
import * as fields from '#texts/fields';
import * as t from '#texts/one-merge';
import { createForm } from '../../app/form';
import { Dialog } from '../../design/Dialog';
import { Choices, FormError, SendButton } from '../../design/Field';
import { toast } from '../../design/toast';
import { changeIn } from '../discussion/api';
import { createDraft } from '../discussion/draft-form';
import { DraftNote } from '../discussion/DraftNote';
import { MarkdownEditor } from '../discussion/MarkdownEditor';
import { Confirm } from '../settings/parts';
import { waitingIn, type Here } from './here';

const SENT = { comment: t.sentComment, approve: t.sentApproval, changes: t.sentChanges };

/** Ends a review: what it says as a whole, and whether the merge request is good. */
export function GiveReview(props: { here: Here; onClose: () => void }) {
  const waiting = () => waitingIn(props.here.talks());
  const pending = () => props.here.talks().pending_review;
  const [isDiscarding, setDiscarding] = createSignal(false);
  const at = () => `${props.here.api()}/pending-review`;
  const draft = createDraft({
    place: () => `${props.here.repo().id}/pulls/${props.here.merge().number}/review`,
  });
  const form = createForm<'review' | 'verdict'>({
    check: ({ review, verdict }) =>
      !review.trim() && verdict !== 'approve' && waiting() === 0
        ? { at: 'review', text: d.writeSomething }
        : undefined,
    send: async ({ review, verdict }) => {
      const { here, onClose } = untrack(() => ({ ...props }));
      const said = (verdict || 'comment') as keyof typeof SENT;
      await changeIn(here.repo(), 'POST', at(), {
        verdict: said,
        body: review,
        // What was looked at. If somebody pushed since, the server says so.
        commit: here.talks().head,
      });
      draft.sent();
      onClose();
      toast(SENT[said]);
    },
    explain: (error) =>
      error.code === 'text-too-long' ? { at: 'review', text: error.message } : undefined,
  });
  return (
    <Show
      when={!isDiscarding()}
      fallback={
        <Confirm
          title={t.discardTitle}
          action={t.discardReview}
          done={t.discarded}
          act={() => changeIn(props.here.repo(), 'DELETE', at()).then(draft.sent)}
          onClose={() => props.onClose()}
        >
          <p>{t.discardAbout({ count: waiting() })}</p>
        </Confirm>
      }
    >
      <Dialog title={t.giveReview} onClose={() => props.onClose()}>
        <form class="form review-form" ref={draft.keep} onSubmit={form.submit} novalidate>
          <FormError text={form.at('form')} />
          <DraftNote draft={draft} />
          <Show when={waiting() > 0}>
            <p>{t.withComments({ count: waiting() })}</p>
          </Show>
          <MarkdownEditor
            repo={props.here.repo()}
            name="review"
            label={t.reviewText}
            value={pending()?.body}
            people={props.here.people()}
            small
            busy={form.busy()}
            error={form.at('review')}
          />
          <Show
            when={props.here.may().judge}
            fallback={
              <Show when={props.here.merge().author.account === props.here.me()}>
                <p class="muted">{t.notYourOwn}</p>
              </Show>
            }
          >
            <Choices
              name="verdict"
              label={t.verdict}
              value="comment"
              options={[
                { value: 'comment', words: t.justComment, hint: t.justCommentAbout },
                { value: 'approve', words: t.approve, hint: t.approveAbout },
                { value: 'changes', words: t.askForChanges, hint: t.askForChangesAbout },
              ]}
            />
          </Show>
          <div class="choices">
            <SendButton busy={form.busy()}>{t.sendReview}</SendButton>
            <button class="button quiet" type="button" onClick={() => props.onClose()}>
              {fields.cancel}
            </button>
            <Show when={pending()}>
              <button class="button quiet" type="button" onClick={() => setDiscarding(true)}>
                {t.discardReview}
              </button>
            </Show>
          </div>
        </form>
      </Dialog>
    </Show>
  );
}
