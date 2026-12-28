import { useNavigate } from '@solidjs/router';
import { createUniqueId, Show } from 'solid-js';
import * as t from '#texts/hooks';
import type { Delivery, Hook, HooksData } from '../../api/shapes-hooks';
import { CopyButton } from '../../design/CopyButton';
import { FormError } from '../../design/Field';
import { createAct } from '../settings/act';
import { ActButton, Part } from '../settings/parts';
import { headerLines, readable } from './body';
import { eventInWords } from './events';
import { DeliveryState, LookAgain, send, Way } from './parts';
import { deliveryAddress, hookAddress, nameOf, placeOf, type Place } from './place';

/** The server reads this much of an answer, in bytes. */
const KEPT = 8192;

/** One delivery: what was sent, and what the other server said. */
export default function DeliverySection(props: { data: HooksData }) {
  return (
    <Show when={props.data.hooks.hook}>
      {(hook) => (
        <Show when={props.data.hooks.delivery}>
          {(delivery) => <One hook={hook()} delivery={delivery()} place={placeOf(props.data)} />}
        </Show>
      )}
    </Show>
  );
}

function One(props: { hook: Hook; delivery: Delivery; place: Place }) {
  const navigate = useNavigate();
  const act = createAct();
  const here = (uuid: string) => deliveryAddress(props.place, props.hook, uuid);
  const request = () => props.delivery.request;

  const repeat = async () => {
    const { place, hook, delivery } = props;
    const uuid = await send(place, `${hook.id}/deliveries/${delivery.uuid}/repeat`);
    navigate(deliveryAddress(place, hook, uuid));
  };

  return (
    <>
      <LookAgain address={here(props.delivery.uuid)} facts={[props.delivery]} />
      <Way
        place={props.place}
        steps={[
          { words: nameOf(props.hook), to: hookAddress(props.place, props.hook) },
          { words: eventInWords(props.delivery.event) },
        ]}
      />
      <Part title={t.howItWent}>
        <DeliveryState of={props.delivery} />
        <Show when={props.delivery.problem}>
          <p class="prose" dir="auto">
            {props.delivery.problem}
          </p>
        </Show>
        <dl class="facts sheet">
          <div>
            <dt>{t.id}</dt>
            <dd>
              <code>{props.delivery.uuid}</code>
            </dd>
          </div>
          <Show when={props.delivery.repeats}>
            {(first) => (
              <div>
                <dt>{t.repeats}</dt>
                <dd>
                  <a href={here(first())}>
                    <code>{first()}</code>
                  </a>
                </dd>
              </div>
            )}
          </Show>
          <div>
            <dt>{t.tries}</dt>
            <dd class="num">{props.delivery.attempts}</dd>
          </div>
          <Show when={props.delivery.took_ms !== null}>
            <div>
              <dt>{t.took}</dt>
              <dd class="num">{t.milliseconds({ number: props.delivery.took_ms ?? 0 })}</dd>
            </div>
          </Show>
        </dl>
        <FormError text={act.error()} />
        <Show when={!props.place.isArchived && props.delivery.state !== 'waiting'}>
          <div class="hook-test">
            <ActButton
              busy={act.busy('repeat')}
              onClick={() => void act.run('repeat', repeat, t.repeatSent)}
            >
              {t.repeat}
            </ActButton>
            <span class="muted">{t.repeatAbout}</span>
          </div>
        </Show>
      </Part>
      <Part title={t.request}>
        <p>
          <code class="hook-url">
            {request().http_method} {request().url}
          </code>
        </p>
        <Text label={t.headers} text={headerLines(request().headers)} wraps />
        <Text label={t.body} text={readable(request().body)} copy={request().body} />
      </Part>
      <Part title={t.answer}>
        <Show
          when={props.delivery.response}
          fallback={<p class="muted">{whyNoAnswer(props.delivery)}</p>}
        >
          {(response) => (
            <>
              <p>{t.status({ status: () => <strong>{response().status}</strong> })}</p>
              <Show
                when={!response().is_hidden}
                fallback={
                  <>
                    <p>
                      {response().size >= KEPT
                        ? t.answerLong
                        : t.answerSize({ count: response().size })}
                    </p>
                    <p class="muted">{t.answerHidden}</p>
                  </>
                }
              >
                <Text label={t.headers} text={headerLines(response().headers)} wraps />
                <Text label={t.body} text={response().body} wraps />
                <Show when={response().size >= KEPT}>
                  <p class="muted">{t.answerCut}</p>
                </Show>
              </Show>
            </>
          )}
        </Show>
      </Part>
    </>
  );
}

const whyNoAnswer = ({ state, tried_at }: Delivery) => {
  if (tried_at) return t.noAnswer;
  return state === 'waiting' ? t.notSentYet : t.neverSent;
};

/** Text of another program, always as text. A long one scrolls in itself, also by keyboard. */
function Text(props: { label: string; text: string; copy?: string; wraps?: boolean }) {
  const id = createUniqueId();
  return (
    <div class="hook-exchange">
      <div class="hook-exchange-head">
        <h3 id={id}>{props.label}</h3>
        <Show when={props.copy}>{(text) => <CopyButton text={text()} label={t.copyBody} />}</Show>
      </div>
      <Show when={props.text} fallback={<p class="muted">{t.empty}</p>}>
        <pre
          class={['hook-text', 'sheet', { wraps: props.wraps }]}
          role="group"
          aria-labelledby={id}
          tabindex="0"
        >
          {props.text}
        </pre>
      </Show>
    </div>
  );
}
