import { For, Show } from 'solid-js';
import * as t from '#texts/discussion';
import type { Reaction } from '../../api/shapes-issues';
import { listInWords, number } from '../../app/language';
import { FormError } from '../../design/Field';
import { Menu } from '../../design/Menu';
import { createAct } from '../settings/act';
import { changeIn, forgejoOf, type TextPlace } from './api';
import { WritingIcon } from './WritingIcon';

/** Those that Forgejo has, by the names of its API. */
const KINDS = [
  { content: '+1', sign: '👍', words: t.thumbsUp },
  { content: '-1', sign: '👎', words: t.thumbsDown },
  { content: 'laugh', sign: '😄', words: t.laugh },
  { content: 'hooray', sign: '🎉', words: t.hooray },
  { content: 'confused', sign: '😕', words: t.confused },
  { content: 'heart', sign: '❤️', words: t.heart },
  { content: 'rocket', sign: '🚀', words: t.rocket },
  { content: 'eyes', sign: '👀', words: t.eyes },
];
const known = (content: string) =>
  KINDS.find((kind) => kind.content === content) ?? { content, sign: content, words: content };

/** Small signs below a text, and a menu to add one. Nothing for those who cannot, if there are none. */
export function Reactions(props: { place: TextPlace; reactions: Reaction[]; may: boolean }) {
  const { run, busy, error } = createAct();
  const react = (content: string, on: boolean) => {
    const { place } = props;
    const method = on ? 'POST' : 'DELETE';
    return run(content, () =>
      changeIn(place.repo, method, `${forgejoOf(place)}/reactions`, { content }),
    );
  };
  const isMine = (content: string) =>
    props.reactions.some((reaction) => reaction.content === content && reaction.mine);
  const names = ({ names, count }: Reaction) =>
    count > names.length
      ? t.andMore({ names: listInWords(names), count: count - names.length })
      : listInWords(names);
  return (
    <Show when={props.may || props.reactions.length > 0}>
      <div class="reactions">
        <For each={props.reactions} keyed={(reaction) => reaction.content}>
          {(reaction) => {
            const kind = () => known(reaction().content);
            const words = () => t.reactedWith({ reaction: kind().words, names: names(reaction()) });
            const content = () => (
              <>
                <span aria-hidden="true">{kind().sign}</span>
                <span class="num" aria-hidden="true">
                  {number(reaction().count)}
                </span>
              </>
            );
            return (
              <Show
                when={props.may}
                fallback={
                  <span class="reaction" title={words()}>
                    {content()}
                    <span class="sr">{words()}</span>
                  </span>
                }
              >
                <button
                  class="reaction"
                  type="button"
                  title={words()}
                  aria-label={words()}
                  aria-pressed={reaction().mine ? 'true' : 'false'}
                  aria-busy={busy(reaction().content) ? 'true' : 'false'}
                  onClick={() => void react(reaction().content, !reaction().mine)}
                >
                  {content()}
                </button>
              </Show>
            );
          }}
        </For>
        <Show when={props.may}>
          <Menu
            class="icon-button reaction-add"
            label={t.addReaction}
            title={t.addReaction}
            button={<WritingIcon name="face" />}
          >
            {(close) => (
              <div class="reaction-choices">
                <For each={KINDS}>
                  {(kind) => (
                    <button
                      type="button"
                      title={kind.words}
                      aria-label={kind.words}
                      aria-pressed={isMine(kind.content) ? 'true' : 'false'}
                      onClick={() => {
                        const on = !isMine(kind.content);
                        close();
                        void react(kind.content, on);
                      }}
                    >
                      <span aria-hidden="true">{kind.sign}</span>
                    </button>
                  )}
                </For>
              </div>
            )}
          </Menu>
        </Show>
        <FormError text={error()} />
      </div>
    </Show>
  );
}
