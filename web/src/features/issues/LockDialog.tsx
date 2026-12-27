import { untrack } from 'solid-js';
import * as fields from '#texts/fields';
import * as t from '#texts/one-issue';
import type { Repo } from '../../api/shapes';
import { createForm } from '../../app/form';
import { Dialog } from '../../design/Dialog';
import { FormError, SelectField, SendButton } from '../../design/Field';
import { changeIn, forgejo } from '../discussion/api';

/** Asks why a conversation is locked: that of an issue or of a merge request. */
export function LockDialog(props: { repo: Repo; number: number; onClose: () => void }) {
  const { busy, at, submit } = createForm<'reason'>({
    send: async ({ reason }) => {
      const { repo, number, onClose } = untrack(() => ({ ...props }));
      await changeIn(repo, 'PUT', `${forgejo(repo)}/issues/${number}/lock`, {
        lock_reason: reason,
      });
      onClose();
    },
  });
  return (
    <Dialog title={t.lockTitle} onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit}>
        <FormError text={at('form')} />
        <p>{t.lockAbout}</p>
        <SelectField
          name="reason"
          label={t.reason}
          options={[
            { value: '', words: t.noReason },
            { value: 'resolved', words: t.resolved },
            { value: 'off-topic', words: t.offTopic },
            { value: 'too heated', words: t.tooHeated },
            { value: 'spam', words: t.spam },
          ]}
        />
        <div class="choices">
          <SendButton busy={busy()}>{t.lock}</SendButton>
          <button class="button quiet" type="button" onClick={() => props.onClose()}>
            {fields.cancel}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
