import type { JSX } from '@solidjs/web';
import { createEffect, createMemo, createSignal, flush, Show, untrack } from 'solid-js';
import * as t from '#texts/discussion';
import { ApiError } from '../../api/client';
import { forget } from '../../api/page';
import type { Someone } from '../../api/shapes';
import type { Text } from '../../api/shapes-issues';
import { repoAddress } from '../../app/addresses';
import { useSession } from '../../app/session';
import { copyText } from '../../design/copy';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { Time } from '../../design/Time';
import { toast } from '../../design/toast';
import { Confirm } from '../settings/parts';
import { changeIn, draftOf, forgejoOf, getText, oursOf, type TextPlace } from './api';
import { AttachedFiles, picturesOf } from './AttachedFiles';
import { nameOf } from './AvatarRow';
import { readDraft } from './drafts';
import { EditText } from './EditText';
import { Person } from './Person';
import { Reactions } from './Reactions';
import { RenderedText } from './RenderedText';
import { Versions } from './Versions';
import { WritingIcon } from './WritingIcon';
import './discussion.css';

/**
 * What somebody wrote: the text of an issue or merge request, or a comment. It can be changed,
 * deleted and quoted by those who may, right where it is.
 */
export function TextCard(props: {
  /** Where a link to it leads: `issuecomment-12`. */
  id: string;
  place: TextPlace;
  author: Someone;
  at: string;
  text: Text;
  may: { react: boolean; change: boolean; delete: boolean };
  /** Puts it into the field for a new comment. Without it, nobody can answer here. */
  onQuote?: (said: string) => void;
  people?: Someone[];
  /** At the end of the first line, such as that nobody else sees it yet. */
  note?: JSX.Element;
  /** Between the first line and the text. */
  end?: JSX.Element;
  /** More things to do with it, in its menu. */
  more?: (close: () => void) => JSX.Element;
}) {
  const { session } = useSession();
  const [isEditing, setEditing] = createSignal(false);
  const [isDeleting, setDeleting] = createSignal(false);
  const [showsVersions, setVersions] = createSignal(false);
  let card!: HTMLElement;
  const isComment = () => {
    const { comment, line, review } = props.place;
    return (comment ?? line ?? review) !== undefined;
  };
  /** Only the server knows how to tick a box, and it does so for texts of issues and comments. */
  const mayTick = () =>
    props.may.change && props.place.line === undefined && props.place.review === undefined;
  const pictures = createMemo(() => picturesOf(props.text.files ?? []));
  const label = () =>
    isComment()
      ? t.commentBy({ person: nameOf(props.author) })
      : t.textBy({ person: nameOf(props.author) });

  // Whoever left in the middle of a change goes on with it.
  createEffect(
    () => ({ account: session().person?.name, may: props.may.change, place: draftOf(props.place) }),
    ({ account, may, place }) => {
      if (account && may && readDraft(account, place)) setEditing(true);
    },
  );
  const stop = () => {
    setEditing(false);
    flush();
    card.focus({ preventScroll: true });
  };
  const quote = async () => {
    const chosen = document.getSelection();
    const isInside = chosen?.anchorNode && card.contains(chosen.anchorNode);
    const words = isInside ? chosen.toString().trim() : '';
    props.onQuote?.(words || props.text.body || (await getText(props.place)).body);
  };
  const copyLink = async () => {
    const link = `${window.location.origin}${window.location.pathname}#${props.id}`;
    if (await copyText(link)) toast(t.linkCopied);
  };
  const tick = async (task: number, done: boolean) => {
    const { place, text } = untrack(() => ({ ...props }));
    try {
      const body = { task, done, content_version: text.version };
      await changeIn(place.repo, 'POST', `${oursOf(place)}/tick`, body);
    } catch (error) {
      // Somebody else changed the text. It is shown beside the words that say so.
      if (error instanceof ApiError && error.code === 'outdated')
        await forget(repoAddress(place.repo));
      throw error;
    }
  };

  return (
    <article
      class="sheet text-card"
      id={props.id}
      aria-label={label()}
      tabindex="-1"
      ref={(it) => (card = it)}
    >
      <header>
        <p class="text-card-who">
          {(isComment() ? t.wrote : t.opened)({
            person: () => <Person of={props.author} cell />,
            time: () => (
              <a class="muted" href={`#${props.id}`}>
                <Time at={props.at} />
              </a>
            ),
          })}
          <Show when={props.author.agent}>
            <span class="agent">{t.agent}</span>
          </Show>
          <Show when={props.text.edited_at}>
            <button class="as-link small" type="button" onClick={() => setVersions(true)}>
              {t.changed}
            </button>
          </Show>
          {props.note}
        </p>
        <Menu
          align="end"
          class="icon-button"
          label={isComment() ? t.moreForComment({ person: nameOf(props.author) }) : t.moreForText}
          button={<Icon name="more" />}
        >
          {(close) => {
            const item = (act: () => unknown) => () => {
              close();
              void act();
            };
            return (
              <>
                <Show when={props.may.change}>
                  <button type="button" onClick={item(() => setEditing(true))}>
                    <WritingIcon name="pencil" />
                    {isComment() ? t.changeComment : t.changeText}
                  </button>
                </Show>
                <Show when={props.onQuote}>
                  <button type="button" onClick={item(quote)}>
                    <WritingIcon name="quote" />
                    {t.quote}
                  </button>
                </Show>
                <button type="button" onClick={item(copyLink)}>
                  <Icon name="link" />
                  {t.copyLink}
                </button>
                {props.more?.(close)}
                <Show when={props.may.delete}>
                  <button type="button" onClick={item(() => setDeleting(true))}>
                    <Icon name="bin" />
                    {t.deleteComment}
                  </button>
                </Show>
              </>
            );
          }}
        </Menu>
      </header>
      <div class="text-card-body">
        <Show
          when={isEditing()}
          fallback={
            <>
              <Show when={props.text.html.trim()} fallback={<p class="muted">{t.noText}</p>}>
                <RenderedText
                  html={props.text.html}
                  images={pictures()}
                  onTick={mayTick() ? tick : undefined}
                />
              </Show>
              <AttachedFiles
                place={props.place}
                files={props.text.files ?? []}
                mayDelete={props.may.change}
              />
              {props.end}
              <Reactions
                place={props.place}
                reactions={props.text.reactions}
                may={props.may.react}
              />
            </>
          }
        >
          <EditText
            place={props.place}
            text={props.text}
            label={isComment() ? t.changeComment : t.changeText}
            required={isComment()}
            people={props.people}
            onClose={stop}
          />
        </Show>
      </div>
      <Show when={showsVersions()}>
        <Versions place={props.place} onClose={() => setVersions(false)} />
      </Show>
      <Show when={isDeleting()}>
        <Confirm
          title={t.deleteCommentTitle}
          action={t.deleteComment}
          done={t.commentDeleted}
          act={() => changeIn(props.place.repo, 'DELETE', forgejoOf(props.place))}
          onClose={() => setDeleting(false)}
        >
          <p>{t.deleteCommentAbout}</p>
        </Confirm>
      </Show>
    </article>
  );
}
