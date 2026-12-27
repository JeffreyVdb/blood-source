import { useNavigate } from '@solidjs/router';
import { createSignal, Show } from 'solid-js';
import * as fields from '#texts/fields';
import * as t from '#texts/members';
import { inWords } from '../../api/client';
import { change, forgetOnLeaving } from '../../api/page';
import { useSession } from '../../app/session';
import { Dialog } from '../../design/Dialog';
import { FormError } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { toast } from '../../design/toast';

/** Asks before somebody leaves an organisation, and says what that means. */
export function LeaveOrganisation(props: { organisation: string; onClose: () => void }) {
  const { session } = useSession();
  const navigate = useNavigate();
  const [busy, setBusy] = createSignal(false);
  const [wrong, setWrong] = createSignal<string>();
  const leave = async () => {
    const me = session().person?.name;
    if (busy() || !me) return;
    setBusy(true);
    setWrong(undefined);
    try {
      await change(
        'DELETE',
        `/api/blood-source/v1/organisations/${encodeURIComponent(props.organisation)}/members/${encodeURIComponent(me)}`,
        undefined,
        { forget: [] },
      );
      toast(t.left({ organisation: props.organisation }));
      // Private repositories of it can be in every list, so nothing from before stays.
      forgetOnLeaving();
      navigate('/');
    } catch (error) {
      setWrong(inWords(error));
      setBusy(false);
    }
  };
  return (
    <Dialog
      title={t.leaveOrganisation({ organisation: props.organisation })}
      onClose={() => props.onClose()}
    >
      <FormError text={wrong()} />
      <p>{t.leaveHint}</p>
      <div class="choices">
        <button class="button" type="button" aria-busy={busy() ? 'true' : 'false'} onClick={leave}>
          <Show when={busy()}>
            <Icon name="wait" />
          </Show>
          {t.leave}
        </button>
        <button class="button quiet" type="button" onClick={() => props.onClose()}>
          {fields.cancel}
        </button>
      </div>
    </Dialog>
  );
}
