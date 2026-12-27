import { createSignal, For, flush, Show } from 'solid-js';
import * as t from '#texts/one-merge';
import type { Said, Talk } from '../../api/shapes-merges';
import { FormError } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { nameOf } from '../discussion/AvatarRow';
import { changeIn } from '../discussion/api';
import { TextCard } from '../discussion/TextCard';
import { writePlace } from '../diff/place';
import { ActButton } from '../settings/parts';
import { createAct } from '../settings/act';
import { letterOf, mergeAddress } from './addresses';
import { textOf, type Here } from './here';
import { Hunk } from './Hunk';
import { LineForm } from './LineForm';

export const linesInWords = ({ first, last, side }: Pick<Talk, 'first' | 'last' | 'side'>) => {
  const [from, to] = [String(first), String(last)];
  if (side === 'old') return first === last ? t.oldLine({ line: from }) : t.oldLines({ from, to });
  return first === last ? t.line({ line: from }) : t.lines({ from, to });
};

/**
 * A conversation at some lines: the comments in their order, a way to answer, and whether it is
 * settled. A settled one is one line until somebody opens it.
 */
export function TalkCard(props: {
  here: Here;
  talk: Talk;
  /** Shows the file and the lines, where they are not above it already. */
  withLines?: boolean;
}) {
  const [wantsOpen, setOpen] = createSignal<boolean>();
  const [isAnswering, setAnswering] = createSignal(false);
  const { run, busy, error } = createAct();
  let card!: HTMLElement;
  /** Something is left that can be answered. */
  const isLiving = () => props.talk.comments.some((said) => !said.deleted);
  const isOpen = () => wantsOpen() ?? !props.talk.resolved;
  const at = () => `${props.here.api()}/conversations/${props.talk.id}`;
  /** Where these lines are now, or where they were. */
  const spot = () => props.talk.now ?? props.talk;
  const link = () => {
    const { path, first: from, last: to } = spot();
    const files = `${mergeAddress(props.here.repo(), props.here.merge().number)}/files`;
    return files + writePlace({ path, side: letterOf(props.talk.side), from, to });
  };
  const place = () => linesInWords({ ...spot(), side: props.talk.side });
  const settle = () => {
    const { here, talk } = props;
    const to = `${at()}/${talk.resolved ? 'unresolve' : 'resolve'}`;
    return run('settle', async () => {
      await changeIn(here.repo(), 'POST', to);
      setOpen(undefined);
    });
  };
  const answer = (body: string, pending: boolean) =>
    changeIn(props.here.repo(), 'POST', `${at()}/replies`, { body, pending });
  const stopAnswering = () => {
    setAnswering(false);
    flush();
    card.querySelector<HTMLElement>('.talk-end button')?.focus({ preventScroll: true });
  };

  return (
    <section
      class="sheet talk"
      id={`conversation-${props.talk.id}`}
      tabindex="-1"
      aria-label={t.conversationAt({ path: spot().path, lines: place() })}
      ref={(element) => (card = element)}
    >
      <Show when={props.withLines || props.talk.outdated || props.talk.resolved}>
        <header class="talk-head">
          <Show
            when={props.withLines}
            fallback={
              <Show when={props.talk.outdated}>
                <span class="muted">{place()}</span>
              </Show>
            }
          >
            <p class="talk-place">
              <Show when={!props.talk.outdated} fallback={<bdi>{props.talk.path}</bdi>}>
                <a href={link()}>
                  <bdi>{spot().path}</bdi>
                </a>
              </Show>{' '}
              <span class="muted">{place()}</span>
            </p>
          </Show>
          <Show when={props.talk.outdated}>
            <span class="label" title={t.outdatedAbout}>
              {t.outdated}
            </span>
          </Show>
          <Show when={props.talk.resolved}>
            <button
              class="as-link talk-settled"
              type="button"
              aria-expanded={isOpen() ? 'true' : 'false'}
              onClick={() => setOpen(!isOpen())}
            >
              <Icon name="check" />
              {t.settledBy({
                person: nameOf(props.here.who(props.talk.resolved_by)),
                count: props.talk.comments.length,
              })}
            </button>
          </Show>
        </header>
      </Show>
      <Show when={isOpen()}>
        <Show when={props.withLines || props.talk.outdated}>
          <Hunk talk={props.talk} />
        </Show>
        <For each={props.talk.comments} keyed={(said) => said.id}>
          {(said) => <Comment here={props.here} said={said()} />}
        </For>
        <div class="talk-end">
          <FormError text={error()} />
          <Show
            when={isAnswering()}
            fallback={
              <>
                <Show when={props.here.may().review && !props.talk.pending && isLiving()}>
                  <button class="button quiet" type="button" onClick={() => setAnswering(true)}>
                    {t.answer}
                  </button>
                </Show>
                <Show when={props.talk.can_resolve}>
                  <ActButton busy={busy('settle')} onClick={() => void settle()}>
                    {props.talk.resolved ? t.unsettle : t.settle}
                  </ActButton>
                </Show>
              </>
            }
          >
            <LineForm
              here={props.here}
              place={`answer ${props.talk.id}`}
              label={t.yourAnswer}
              action={t.answer}
              send={answer}
              onClose={stopAnswering}
            />
          </Show>
        </div>
      </Show>
    </section>
  );
}

function Comment(props: { here: Here; said: Said }) {
  const { run, busy, error } = createAct();
  const place = () => ({
    repo: props.here.repo(),
    number: props.here.merge().number,
    line: props.said.id,
  });
  const restore = () => {
    const { here, said } = props;
    const to = `${here.api()}/line-comments/${said.id}/restore`;
    return run('restore', () => changeIn(here.repo(), 'POST', to));
  };
  return (
    <Show
      when={!props.said.deleted}
      fallback={
        <div class="talk-deleted muted">
          <p>{t.commentDeleted}</p>
          <Show when={props.said.can_restore}>
            <ActButton busy={busy('restore')} onClick={() => void restore()}>
              {t.bringBack}
            </ActButton>
          </Show>
          <FormError text={error()} />
        </div>
      }
    >
      <TextCard
        id={`linecomment-${props.said.id}`}
        place={place()}
        author={props.here.who(props.said.author)}
        at={props.said.created_at}
        text={textOf(props.said, props.here)}
        may={{
          react: props.here.may().react && !props.said.pending,
          change: props.said.can_edit,
          delete: props.said.can_delete,
        }}
        people={props.here.people()}
        note={
          <Show when={props.said.pending}>
            <span class="pill wait" title={t.notSentAbout}>
              <Icon name="wait" />
              {t.notSent}
            </span>
          </Show>
        }
      />
    </Show>
  );
}
