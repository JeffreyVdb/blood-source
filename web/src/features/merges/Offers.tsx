import { useNavigate } from '@solidjs/router';
import { For, Show } from 'solid-js';
import * as t from '#texts/waiting';
import * as list from '#texts/list';
import { change } from '../../api/page';
import type { Offer } from '../../api/shapes';
import { repoAddress } from '../../app/addresses';
import { dateInWords } from '../../app/language';
import { FormError } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { createAct } from '../settings/act';
import { ActButton } from '../settings/parts';

const fullName = ({ owner, name }: { owner: string; name: string }) => `${owner}/${name}`;

/** Repositories that somebody wants to give away. Until one is accepted, only its name is known here, so nothing leads to it. */
export function Offers(props: { offers: Offer[] }) {
  const navigate = useNavigate();
  const act = createAct();
  const answer = (offer: Offer, word: 'accept' | 'refuse') =>
    change('POST', `/api/blood-source/v1/transfers/${offer.id}/${word}`, undefined, {
      forget: [''],
    });
  const accept = (offer: Offer) => {
    const { name, receiver } = offer;
    return act.run(
      `accept ${offer.id}`,
      async () => {
        await answer(offer, 'accept');
        navigate(repoAddress({ owner: receiver, name }));
      },
      t.offerAccepted({ name: receiver }),
    );
  };
  const refuse = (offer: Offer) =>
    act.run(
      `refuse ${offer.id}`,
      () => answer(offer, 'refuse'),
      t.offerRefused({ repository: fullName(offer) }),
    );
  return (
    <section aria-label={t.offers}>
      <h2 class="title">
        {t.offers} <span class="count num">{props.offers.length}</span>
      </h2>
      <p class="muted">{t.offersAbout}</p>
      <FormError text={act.error()} />
      <ul class="sheet rows things">
        <For each={props.offers} keyed={(offer) => offer.id}>
          {(offer) => (
            <li>
              <Icon name="repo" />
              <div class="thing">
                <span class="thing-name">
                  <strong>{fullName(offer())}</strong>
                  <Show when={offer().private}>
                    <span class="label">{list.isPrivate}</span>
                  </Show>
                </span>
                <span class="muted">
                  {t.offeredBy({ person: offer().sender, name: offer().receiver })}{' '}
                  {t.offerEnds({ day: dateInWords(Date.parse(offer().ends_at)) })}
                </span>
              </div>
              <div class="thing-ends">
                <ActButton
                  label={t.acceptOne({ repository: fullName(offer()) })}
                  busy={act.busy(`accept ${offer().id}`)}
                  onClick={() => void accept(offer())}
                >
                  {t.accept}
                </ActButton>
                <ActButton
                  label={t.refuseOne({ repository: fullName(offer()) })}
                  busy={act.busy(`refuse ${offer().id}`)}
                  onClick={() => void refuse(offer())}
                >
                  {t.refuse}
                </ActButton>
              </div>
            </li>
          )}
        </For>
      </ul>
    </section>
  );
}
