import { Show } from 'solid-js';
import * as t from '#texts/mirrors';
import * as fields from '#texts/fields';
import { forget } from '../../api/page';
import type { Repo } from '../../api/shapes';
import type { HostKey, Mirror } from '../../api/shapes-mirrors';
import { createForm } from '../../app/form';
import { Dialog } from '../../design/Dialog';
import { FormError, SendButton } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { toast } from '../../design/toast';
import { changeMirror, mirrorAddress } from './place';

/** The two keys, one above the other. */
export function HostKeys(props: { mirror: Mirror; offered: HostKey }) {
  return (
    <dl class="mirror-keys">
      <Show when={props.mirror.host_key}>
        {(known) => (
          <div>
            <dt>{t.knownKey}</dt>
            <dd>
              <code>
                {known().kind} {known().fingerprint}
              </code>
            </dd>
          </div>
        )}
      </Show>
      <div>
        <dt>{t.offeredKey}</dt>
        <dd>
          <code>
            {props.offered.kind} {props.offered.fingerprint}
          </code>
        </dd>
      </div>
    </dl>
  );
}

/**
 * Asks whether the other server may have another key. Whoever says yes has to say that they compared it,
 * because this is what somebody in between would hope for.
 */
export function HostKeyQuestion(props: {
  repo: Repo;
  mirror: Mirror;
  offered: HostKey;
  onClose: () => void;
}) {
  let box: HTMLInputElement | undefined;
  const { busy, at, submit } = createForm<'compared'>({
    check: ({ compared }) =>
      compared === 'on' ? undefined : { at: 'compared', text: t.compareFirst },
    send: async () => {
      const { repo, mirror, offered, onClose } = props;
      try {
        await changeMirror(repo, 'POST', `/${mirror.id}/host-key`, { key: offered.key });
      } catch (error) {
        // It can be another key again by now. That one is not compared.
        if (box) box.checked = false;
        await forget(mirrorAddress(repo, mirror));
        throw error;
      }
      onClose();
      toast(t.keyConfirmed);
    },
  });
  return (
    <Dialog title={t.keyQuestion} onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <p>{t.keyQuestionAbout}</p>
        <HostKeys mirror={props.mirror} offered={props.offered} />
        <div>
          <label class="check">
            <input
              type="checkbox"
              name="compared"
              ref={(element) => (box = element)}
              aria-invalid={at('compared') ? 'true' : undefined}
              aria-describedby="compared-note"
            />
            {t.compared}
          </label>
          <div class="note" id="compared-note" role="alert">
            <Show when={at('compared')}>
              {(words) => (
                <p class="error">
                  <Icon name="issue" />
                  {words()}
                </p>
              )}
            </Show>
          </div>
        </div>
        <div class="choices">
          <SendButton busy={busy()}>{t.trustKey}</SendButton>
          <button class="button quiet" type="button" onClick={() => props.onClose()}>
            {fields.cancel}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
