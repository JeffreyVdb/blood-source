import { createSignal, For, Show } from 'solid-js';
import * as fields from '#texts/fields';
import * as t from '#texts/one-merge';
import type { TimelineEntry } from '../../api/shapes-issues';
import type { Review } from '../../api/shapes-merges';
import { createForm } from '../../app/form';
import { Dialog } from '../../design/Dialog';
import { FormError, SendButton, TextField } from '../../design/Field';
import { Icon, type IconName } from '../../design/Icon';
import { Time } from '../../design/Time';
import { changeIn, forgejo } from '../discussion/api';
import { nameOf } from '../discussion/AvatarRow';
import { Person } from '../discussion/Person';
import { TextCard } from '../discussion/TextCard';
import { createAct } from '../settings/act';
import { talksOf, type Here } from './here';
import { TalkCard } from './TalkCard';

const SAID: Record<Review['state'], { icon: IconName; words: typeof t.approvedBy }> = {
  approve: { icon: 'check', words: t.approvedBy },
  changes: { icon: 'close', words: t.askedForChanges },
  comment: { icon: 'comment', words: t.reviewedBy },
  pending: { icon: 'wait', words: t.reviewedBy },
};

/** A review in the timeline: what somebody decided, what they wrote, and what they said at lines. */
export function ReviewEntry(props: { here: Here; entry: TimelineEntry; review: Review }) {
  const [isDismissing, setDismissing] = createSignal(false);
  const { run, busy, error } = createAct();
  const said = () => SAID[props.review.state];
  const isVerdict = () => props.review.state === 'approve' || props.review.state === 'changes';
  const at = () =>
    `${forgejo(props.here.repo())}/pulls/${props.here.merge().number}/reviews/${props.review.id}`;
  const by = {
    person: () => <Person of={props.entry.actor} cell />,
    time: () => (
      <span class="muted">
        <Time at={props.entry.at} />
      </span>
    ),
  };
  return (
    <div class="review-entry">
      <div class="event" id={`event-${props.entry.id}`} tabindex="-1">
        <span
          class={['event-icon', isVerdict() && !props.review.dismissed_at && props.review.state]}
        >
          <Icon name={said().icon} />
        </span>
        <div class="review-said">
          <p>{said().words(by)}</p>
          <Show when={props.review.stale && isVerdict()}>
            <span class="label" title={t.staleAbout}>
              {t.stale}
            </span>
          </Show>
          <Show when={props.review.dismissed_at}>
            <span class="label" title={props.review.dismiss_reason}>
              {t.dismissedBy({ person: nameOf(props.here.who(props.review.dismissed_by)) })}
            </span>
          </Show>
          <Show when={isVerdict() && props.here.may().manage}>
            <button
              class="as-link small"
              type="button"
              aria-busy={busy('dismiss') ? 'true' : 'false'}
              onClick={() => {
                if (!props.review.dismissed_at) return setDismissing(true);
                void run('dismiss', () =>
                  changeIn(props.here.repo(), 'POST', `${at()}/undismissals`),
                );
              }}
            >
              {props.review.dismissed_at ? t.countAgain : t.dismiss}
            </button>
          </Show>
        </div>
      </div>
      <FormError text={error()} />
      <Show when={props.review.body}>
        <TextCard
          id={`review-${props.review.id}`}
          place={{
            repo: props.here.repo(),
            number: props.here.merge().number,
            review: props.review.id,
          }}
          author={props.entry.actor}
          at={props.entry.at}
          text={{
            html: props.review.html,
            body: props.review.body,
            version: props.review.version,
            edited_at: props.review.edited_at,
            reactions: [],
          }}
          may={{
            react: false,
            change: props.here.may().react && props.review.author === props.here.me(),
            delete: false,
          }}
          people={props.here.people()}
        />
      </Show>
      <For each={talksOf(props.here.talks(), props.review.id)} keyed={(talk) => talk.id}>
        {(talk) => <TalkCard here={props.here} talk={talk()} withLines />}
      </For>
      <Show when={isDismissing()}>
        <Dismiss
          act={(message) => changeIn(props.here.repo(), 'POST', `${at()}/dismissals`, { message })}
          onClose={() => setDismissing(false)}
        />
      </Show>
    </div>
  );
}

function Dismiss(props: { act: (reason: string) => Promise<unknown>; onClose: () => void }) {
  const { busy, at, submit } = createForm<'reason'>({
    send: async ({ reason }) => {
      const { act, onClose } = props;
      await act(reason.trim());
      onClose();
    },
  });
  return (
    <Dialog title={t.dismissTitle} onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <p>{t.dismissAbout}</p>
        <TextField name="reason" label={t.dismissReason} />
        <div class="choices">
          <SendButton busy={busy()}>{t.dismiss}</SendButton>
          <button class="button quiet" type="button" onClick={() => props.onClose()}>
            {fields.cancel}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
