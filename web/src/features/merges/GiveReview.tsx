import { createSignal, Show, untrack } from 'solid-js';
import * as d from '#texts/discussion';
import * as fields from '#texts/fields';
import * as t from '#texts/one-merge';
import { ApiError, inWords } from '../../api/client';
import { forget } from '../../api/page';
import { repoAddress } from '../../app/addresses';
import { createForm } from '../../app/form';
import { Dialog } from '../../design/Dialog';
import { Choices, FormError, SendButton } from '../../design/Field';
import { toast } from '../../design/toast';
import { changeIn } from '../discussion/api';
import { Conflict } from '../discussion/Conflict';
import { createDraft } from '../discussion/draft-form';
import { DraftNote } from '../discussion/DraftNote';
import { MarkdownEditor, type Writing } from '../discussion/MarkdownEditor';
import { Confirm } from '../settings/parts';
import { waitingIn, type Here } from './here';

const SENT = { comment: t.sentComment, approve: t.sentApproval, changes: t.sentChanges };

/** Ends a review: what it says as a whole, and whether the merge request is good. */
export function GiveReview(props: { here: Here; onClose: () => void }) {
  const waiting = () => waitingIn(props.here.talks());
  const pending = () => props.here.talks().pending_review;
  const [isDiscarding, setDiscarding] = createSignal(false);
  let writing!: Writing;
  const now = () => ({
    id: pending()?.id ?? 0,
    version: pending()?.version ?? 0,
    body: pending()?.body ?? '',
  });
  /** What the server had when the writing began, or when somebody saw that it had changed. */
  let base = untrack(now);
  /** Why nothing was thrown away. */
  const [refused, setRefused] = createSignal<string>();
  const [conflict, setConflict] = createSignal<{ saved: string; mine: string }>();
  const at = () => `${props.here.api()}/pending-review?review=${base.id}&version=${base.version}`;
  /** Another window can have changed the review, sent it or thrown it away. Then this shows what is there now. */
  const lookAgain = async (error: unknown, mine?: string) => {
    if (!(error instanceof ApiError) || error.code !== 'outdated') throw error;
    const { here } = untrack(() => ({ ...props }));
    const before = base;
    await forget(repoAddress(here.repo()));
    base = untrack(now);
    // A push is outdated as well, and then the review is what it was.
    if (base.id === before.id && base.version === before.version) throw error;
    if (mine === undefined || base.body === before.body || base.body === mine)
      throw new ApiError('status', t.reviewChanged, 409);
    setConflict({ saved: base.body, mine });
  };
  const draft = createDraft({
    place: () => `${props.here.repo().id}/pulls/${props.here.merge().number}/review`,
    version: () => base.version,
    onRestore: ({ version }) => {
      // It began with an older text, which is not known any more. The server will say so.
      if (version !== undefined && version !== base.version)
        base = { ...base, version, body: '\0' };
    },
  });
  const form = createForm<'review' | 'verdict'>({
    check: ({ review, verdict }) =>
      !review.trim() && verdict !== 'approve' && waiting() === 0
        ? { at: 'review', text: d.writeSomething }
        : undefined,
    send: async ({ review, verdict }) => {
      const { here, onClose } = untrack(() => ({ ...props }));
      setRefused(undefined);
      const said = (verdict || 'comment') as keyof typeof SENT;
      try {
        await changeIn(here.repo(), 'POST', at(), {
          verdict: said,
          body: review,
          // What was looked at. If somebody pushed or changed the base since, the server says so.
          commit: here.talks().head,
          base: here.merge().base,
        });
      } catch (error) {
        return lookAgain(error, review);
      }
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
          act={() =>
            changeIn(props.here.repo(), 'DELETE', at()).then(draft.sent, (error) =>
              lookAgain(error).catch((error: unknown) => {
                // Before it asks once more, it shows what there is now.
                setRefused(inWords(error));
                setDiscarding(false);
                throw error;
              }),
            )
          }
          onClose={() => props.onClose()}
        >
          <p>{t.discardAbout({ count: waiting() })}</p>
        </Confirm>
      }
    >
      <Dialog title={t.giveReview} onClose={() => props.onClose()}>
        <form class="form review-form" ref={draft.keep} onSubmit={form.submit} novalidate>
          <FormError text={form.at('form') ?? refused()} />
          <DraftNote draft={draft} />
          <Show when={conflict()}>
            {(both) => (
              <Conflict
                title={t.reviewChangedTitle}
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
            ref={(it) => (writing = it)}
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
