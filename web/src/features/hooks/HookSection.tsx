import { useNavigate } from '@solidjs/router';
import { createSignal, createUniqueId, For, Show } from 'solid-js';
import * as t from '#texts/hooks';
import { change, forgetOnLeaving } from '../../api/page';
import type { DeliveryLine, Hook, HooksData } from '../../api/shapes-hooks';
import { FormError } from '../../design/Field';
import { Pages } from '../../design/Pages';
import { createAct } from '../settings/act';
import { ActButton, Confirm, NotOffered, Part } from '../settings/parts';
import { eventInWords, wantedInWords } from './events';
import { HookForm } from './HookForm';
import { DeliveryState, LookAgain, send, Way } from './parts';
import { deliveryAddress, hookAddress, nameOf, placeOf, type Place } from './place';

/** One webhook: what it sent, what it is, and deleting it. */
export default function HookSection(props: { data: HooksData }) {
  return (
    <Show when={props.data.hooks.hook}>
      {(hook) => <One data={props.data} hook={hook()} place={placeOf(props.data)} />}
    </Show>
  );
}

function One(props: { data: HooksData; hook: Hook; place: Place }) {
  const navigate = useNavigate();
  const act = createAct();
  const [isAsking, setAsking] = createSignal(false);
  const view = () => props.data.hooks;
  const lines = () => view().deliveries ?? [];
  const api = () => `${props.place.api}/${props.hook.id}`;

  /** Sends a test, or something once more. `key` says which button turns. */
  const begin = (key: string, path: string, done: string) => {
    const { place, hook } = props;
    void act.run(key, () => send(place, `${hook.id}/${path}`), done);
  };

  const remove = async () => {
    const { here } = props.place;
    await change('DELETE', api(), undefined, { forget: [] });
    forgetOnLeaving();
    navigate(here);
  };

  return (
    <>
      <LookAgain address={hookAddress(props.place, props.hook)} facts={lines()} />
      <Way place={props.place} steps={[{ words: nameOf(props.hook) }]} />
      <Part title={t.deliveries} about={t.deliveriesAbout}>
        <p class="hook-about">
          <code class="hook-url">{props.hook.url}</code>
          <span class="muted">{wantedInWords(props.hook.events)}</span>
        </p>
        <Show when={!props.hook.is_active}>
          <p class="notice">
            {props.hook.off_because === 'maker'
              ? props.hook.maker
                ? t.offForMaker({ name: props.hook.maker })
                : t.offForSomebody
              : t.isOff}
          </p>
        </Show>
        <FormError text={act.error()} />
        <Show when={!props.place.isArchived}>
          <div class="hook-test">
            <ActButton busy={act.busy('test')} onClick={() => begin('test', 'tests', t.testSent)}>
              {t.sendTest}
            </ActButton>
            <span class="muted">{t.testAbout}</span>
          </div>
        </Show>
        <Show
          when={lines().length > 0}
          fallback={<p class="muted">{view().total > 0 ? t.pastTheEnd : t.noDeliveries}</p>}
        >
          <ul class="sheet rows things">
            <For each={lines()} keyed={(line) => line.uuid}>
              {(line) => (
                <Line
                  line={line()}
                  to={deliveryAddress(props.place, props.hook, line().uuid)}
                  busy={act.busy(line().uuid)}
                  repeat={
                    props.place.isArchived
                      ? undefined
                      : () => begin(line().uuid, `deliveries/${line().uuid}/repeat`, t.repeatSent)
                  }
                />
              )}
            </For>
          </ul>
        </Show>
        <Pages page={view().at} more={view().at * view().size < view().total} />
      </Part>
      <Part title={t.settings}>
        <Show when={!props.place.isArchived} fallback={<NotOffered>{t.archived}</NotOffered>}>
          <HookForm place={props.place} hook={props.hook} />
        </Show>
      </Part>
      <Show when={!props.place.isArchived}>
        <Part title={t.deleteTitle} about={t.deleteAbout}>
          <button class="button quiet" type="button" onClick={() => setAsking(true)}>
            {t.deleteOne}
          </button>
        </Part>
      </Show>
      <Show when={isAsking()}>
        <Confirm
          title={t.deleteQuestion}
          action={t.deleteOne}
          act={remove}
          done={t.deleted}
          onClose={() => setAsking(false)}
        >
          <p>{t.deleteQuestionAbout({ name: () => <strong>{nameOf(props.hook)}</strong> })}</p>
        </Confirm>
      </Show>
    </>
  );
}

function Line(props: { line: DeliveryLine; to: string; busy: boolean; repeat?: () => void }) {
  const [name, about] = [createUniqueId(), createUniqueId()];
  return (
    <li>
      <div class="thing">
        <span class="thing-name">
          <a id={name} href={props.to}>
            {eventInWords(props.line.event)}
          </a>
          <Show when={props.line.repeats}>
            <span class="label">{t.repeated}</span>
          </Show>
        </span>
        <span id={about}>
          <DeliveryState of={props.line} />
        </span>
        <Show when={props.line.problem} fallback={<Quick line={props.line} />}>
          <span class="muted" dir="auto">
            {props.line.problem}
          </span>
        </Show>
      </div>
      <Show when={props.line.state === 'failed' && props.repeat}>
        {(repeat) => (
          <ActButton about={`${name} ${about}`} busy={props.busy} onClick={() => repeat()()}>
            {t.repeat}
          </ActButton>
        )}
      </Show>
    </li>
  );
}

/** What came back, when all is well. */
function Quick(props: { line: DeliveryLine }) {
  const words = () => {
    const { status, took_ms } = props.line;
    return status === null ? '' : t.answered({ status: String(status), number: took_ms ?? 0 });
  };
  return (
    <Show when={words()}>
      <span class="muted num">{words()}</span>
    </Show>
  );
}
