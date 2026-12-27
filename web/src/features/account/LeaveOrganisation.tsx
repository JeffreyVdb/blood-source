import { useNavigate } from '@solidjs/router';
import { createSignal, Show } from 'solid-js';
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
      toast(`You have left ${props.organisation}.`);
      // Private repositories of it can be in every list, so nothing from before stays.
      forgetOnLeaving();
      navigate('/');
    } catch (error) {
      setWrong(inWords(error));
      setBusy(false);
    }
  };
  return (
    <Dialog title={`Leave ${props.organisation}`} onClose={() => props.onClose()}>
      <FormError text={wrong()} />
      <p>
        You and your agents lose what you may do here as members. Repositories, commits and all else
        that you made stay. To come back, an owner has to add you again.
      </p>
      <div class="choices">
        <button class="button" type="button" aria-busy={busy() ? 'true' : 'false'} onClick={leave}>
          <Show when={busy()}>
            <Icon name="wait" />
          </Show>
          Leave
        </button>
        <button class="button quiet" type="button" onClick={() => props.onClose()}>
          Cancel
        </button>
      </div>
    </Dialog>
  );
}
