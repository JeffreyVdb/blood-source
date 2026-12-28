import { Show, untrack } from 'solid-js';
import * as t from '#texts/runners';
import * as fields from '#texts/fields';
import type { Machine } from '../../api/shapes-actions';
import { createForm } from '../../app/form';
import { Dialog } from '../../design/Dialog';
import { FormError, NameField, SendButton, TextField } from '../../design/Field';
import { inText } from '../../design/Name';
import { toast } from '../../design/toast';
import type { Place } from '../actions/settings-place';
import { keepPlace } from '../settings/act';
import { labelsIn } from './labels';
import { changeRunner } from './RunnersSection';

/** Whether jobs of people from outside may come to it. They wait for an approval all the same. */
function TakesOutside(props: { of: Machine }) {
  return (
    <label class="choice">
      <input type="checkbox" name="takes-outside" checked={props.of.takes_outside} />
      <span>
        <strong>{t.outside}</strong>
        <span class="hint">{t.outsideHint}</span>
      </span>
    </label>
  );
}

/** Lets a machine in, after one look at what it is. */
export function LetIn(props: { of: Machine; place: Place; onClose: () => void }) {
  const back = keepPlace();
  const isServer = untrack(() => props.place.kind === 'admin');
  const { busy, at, submit } = createForm<'takes-outside' | 'only-for'>({
    send: async (values) => {
      const { of: one, place, onClose } = untrack(() => ({ ...props }));
      const path = `${place.runners}/${one.id}`;
      const whose = (values['only-for'] ?? '').trim();
      const takes_outside = values['takes-outside'] === 'on';
      // Before it is let in: then there is no moment in which it takes what it should not.
      if (takes_outside !== one.takes_outside) await changeRunner('PATCH', path, { takes_outside });
      const body = whose && { [whose.includes('/') ? 'repository' : 'account']: whose };
      await changeRunner('POST', `${path}/approve`, body || {});
      onClose();
      toast(t.isIn({ name: inText(one.name) }));
      setTimeout(back);
    },
    explain: (error) =>
      error.status === 404 ? { at: 'only-for', text: t.nobodyLikeThat } : undefined,
  });
  return (
    <Dialog title={t.letInTitle({ name: inText(props.of.name) })} onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <p>{t.letInAbout}</p>
        <Show when={isServer}>
          <NameField
            name="only-for"
            label={t.onlyFor}
            hint={t.onlyForHint}
            autocomplete="off"
            error={at('only-for')}
          />
        </Show>
        <TakesOutside of={props.of} />
        <div class="choices">
          <SendButton busy={busy()}>{t.letIn}</SendButton>
          <button class="button quiet" type="button" onClick={() => props.onClose()}>
            {fields.cancel}
          </button>
        </div>
      </form>
    </Dialog>
  );
}

/** What people call a machine, and which jobs it takes. */
export function ChangeRunner(props: { of: Machine; place: Place; onClose: () => void }) {
  const back = keepPlace();
  const { busy, at, submit } = createForm<
    'runner-name' | 'runner-description' | 'runner-labels' | 'takes-outside'
  >({
    check: (values) =>
      values['runner-name'].trim() ? undefined : { at: 'runner-name', text: t.enterName },
    send: async (values) => {
      const { of: one, place, onClose } = untrack(() => ({ ...props }));
      const name = values['runner-name'].trim();
      await changeRunner('PATCH', `${place.runners}/${one.id}`, {
        name,
        description: values['runner-description'].trim(),
        labels: labelsIn(values['runner-labels']),
        takes_outside: values['takes-outside'] === 'on',
      });
      onClose();
      toast(t.isSaved({ name: inText(name) }));
      setTimeout(back);
    },
  });
  return (
    <Dialog title={t.changeOne({ name: inText(props.of.name) })} onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <TextField
          name="runner-name"
          label={t.name}
          value={props.of.name}
          error={at('runner-name')}
          exact
        />
        <TextField
          name="runner-description"
          label={t.description}
          value={props.of.description}
          hint={t.descriptionHint}
        />
        <TextField
          name="runner-labels"
          label={t.labels}
          value={props.of.labels.join(', ')}
          hint={t.labelsHint}
          exact
        />
        <TakesOutside of={props.of} />
        <div class="choices">
          <SendButton busy={busy()}>{t.save}</SendButton>
          <button class="button quiet" type="button" onClick={() => props.onClose()}>
            {fields.cancel}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
