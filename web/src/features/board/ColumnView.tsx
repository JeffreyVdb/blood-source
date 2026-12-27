import { createEffect, createUniqueId, For, onSettled, Show } from 'solid-js';
import * as common from '#texts/common';
import * as t from '#texts/board';
import type { Card } from '../../api/shapes-board';
import { isRightToLeft, number } from '../../app/language';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { Swatch } from '../../design/Swatch';
import { CardItem } from './CardItem';
import type { Board, Kind } from './model';
import { closes, OFF, type List } from './moves';

/** How far below what one sees the next cards are loaded. */
const NEAR = '600px 0px';

/** A column with its cards, or the list "Not on the board". It scrolls in itself. */
export function ColumnView(props: {
  board: Board;
  list: List;
  home: string;
  /** Issues, merge requests or both: what "Not on the board" can show. */
  kinds: Kind[];
  isFirst: boolean;
  isLast: boolean;
  /** Whether there is a card that one could move here. */
  canFill: boolean;
  /** The card that the Tab key comes to, if it is still here. */
  current: number | undefined;
  help: string;
  onMove: (card: Card) => void;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const id = createUniqueId();
  const view = () => props.board.view();
  const isOff = () => props.list.id === OFF;
  const held = () => view().held;
  const stop = () => {
    const { cards } = props.list;
    return (cards.find((card) => card.number === props.current) ?? cards[0])?.number;
  };
  const over = () => {
    const { count, limit } = props.list;
    return limit === null ? 0 : Math.max(0, count - limit);
  };
  const warning = () => {
    const now = held();
    // The card as it was: the one in the list is shown as closed already.
    return now && closes(now.move.card, props.list) ? t.closesIt : undefined;
  };

  return (
    <section
      class={['column', { off: isOff(), held: view().heldColumn === props.list.id }]}
      data-column={props.list.id}
      aria-labelledby={id}
    >
      <header class="column-head">
        <Show when={!isOff()}>
          <Swatch color={props.list.color} />
        </Show>
        <h2 class="column-name" id={id} tabindex="-1" dir="auto">
          {props.list.name}
        </h2>
        <span class={['count', { over: over() > 0 }]}>
          <span aria-hidden="true">
            {props.list.limit === null
              ? number(props.list.count)
              : t.countOfLimit({
                  total: number(props.list.count),
                  limit: number(props.list.limit),
                })}
          </span>
          <span class="sr">{t.cards({ count: props.list.count })}</span>
        </span>
        <Show when={!isOff() && props.board.isEditable}>
          <Menu
            class="icon-button column-menu"
            button={<Icon name="more" />}
            label={t.moreAboutColumn({ column: props.list.name })}
            align="end"
          >
            {(close) => (
              <ColumnMenu
                {...props}
                then={(act) => {
                  close();
                  act();
                }}
              />
            )}
          </Menu>
        </Show>
        <Show when={isOff()}>
          <button
            class="icon-button column-menu"
            type="button"
            aria-label={t.hideOff}
            onClick={() => props.board.showOff(false)}
          >
            <Icon name="close" />
          </button>
        </Show>
      </header>
      <Show when={props.list.done && props.board.isEditable}>
        <p class={['column-note', { now: Boolean(warning()) }]}>
          <Icon name="check" />
          {t.doneNote}
        </p>
      </Show>
      <Show when={over() > 0}>
        <p class="column-note">
          <Icon name="issue" />
          {t.overLimit({ count: over(), limit: number(props.list.limit ?? 0) })}
        </p>
      </Show>
      <Show when={isOff()}>
        <OffTools board={props.board} kinds={props.kinds} />
      </Show>
      <ul class="column-cards" aria-labelledby={id}>
        <For each={props.list.cards} keyed={(card) => card.number}>
          {(card) => (
            <CardItem
              card={card()}
              home={props.home}
              isEditable={props.board.isEditable}
              isDone={props.list.done}
              isStop={card().number === stop()}
              held={held()?.move.card.number === card().number ? held()?.by : undefined}
              warning={warning()}
              help={props.help}
              onMove={() => props.onMove(card())}
            />
          )}
        </For>
        <Show when={props.list.more}>
          <More board={props.board} id={props.list.id} />
        </Show>
      </ul>
      <Show when={props.list.cards.length === 0 && !props.list.more}>
        <p class="column-empty">
          <Show when={isOff()} fallback={props.canFill ? t.emptyEditable : t.empty}>
            <NoneOff board={props.board} />
          </Show>
        </p>
      </Show>
    </section>
  );
}

function ColumnMenu(props: {
  board: Board;
  list: List;
  isFirst: boolean;
  isLast: boolean;
  onEdit: () => void;
  onDelete: () => void;
  then: (act: () => void) => void;
}) {
  const shift = (by: 1 | -1) => props.then(() => props.board.shiftColumn(props.list.id, by));
  return (
    <>
      <button type="button" onClick={() => props.then(props.onEdit)}>
        <Icon name="gear" />
        {t.editColumn}
      </button>
      <Show when={!props.isFirst}>
        <button class="turn" type="button" onClick={() => shift(-1)}>
          <Icon name="arrow" />
          {t.earlier}
        </button>
      </Show>
      <Show when={!props.isLast}>
        <button type="button" onClick={() => shift(1)}>
          <Icon name="arrow" />
          {t.later}
        </button>
      </Show>
      <Show when={!(props.isFirst && props.isLast)}>
        <button type="button" onClick={() => props.then(props.onDelete)}>
          <Icon name="bin" />
          {t.deleteColumn}
        </button>
      </Show>
    </>
  );
}

/** At the end of a long column: loads the next cards as it comes near, or says why not. */
function More(props: { board: Board; id: number }) {
  let end: HTMLElement | undefined;
  let isNear = false;
  const wrong = () => props.board.view().failed.get(props.id);
  const isLoading = () => props.board.view().loading.has(props.id);
  const load = () => void props.board.loadMore(props.id);
  onSettled(() => {
    if (!end || typeof IntersectionObserver === 'undefined') return;
    const observer = new IntersectionObserver(
      ([seen]) => {
        isNear = seen?.isIntersecting ?? false;
        if (isNear && !wrong() && !isLoading()) load();
      },
      { root: end.parentElement, rootMargin: NEAR },
    );
    observer.observe(end);
    return () => observer.disconnect();
  });
  // Still near after an answer: the cards were few, or the screen is high.
  createEffect(
    () => props.board.view().lists.find((list) => list.id === props.id)?.cards.length,
    () => {
      if (isNear && !wrong() && !isLoading()) load();
    },
    { defer: true },
  );
  return (
    <li class="column-more" ref={(element) => (end = element)}>
      <Show when={wrong()}>{(reason) => <p role="alert">{reason()}</p>}</Show>
      <button
        class="button quiet"
        type="button"
        aria-busy={isLoading() ? 'true' : 'false'}
        onClick={load}
      >
        {wrong() ? common.tryAgain : t.showMore}
      </button>
    </li>
  );
}

/** What is looked for among the issues without a card. */
function OffTools(props: { board: Board; kinds: Kind[] }) {
  const off = () => props.board.view().off;
  return (
    <div class="off-tools">
      <input
        class="input"
        type="search"
        aria-label={t.findOff}
        placeholder={t.findOff}
        defaultValue={off().words}
        autocomplete="off"
        onInput={(event) => props.board.lookFor(event.currentTarget.value)}
      />
      <Show when={props.kinds.length > 1}>
        <div class="segments" role="group" aria-label={t.kinds}>
          <For each={props.kinds}>
            {(kind) => (
              <button
                type="button"
                aria-pressed={off().kind === kind ? 'true' : 'false'}
                onClick={() => props.board.lookFor(off().words, kind)}
              >
                {kind === 'issues' ? t.issues : t.merges}
              </button>
            )}
          </For>
        </div>
      </Show>
    </div>
  );
}

/** Why "Not on the board" is empty. */
function NoneOff(props: { board: Board }) {
  const off = () => props.board.view().off;
  return (
    <Show
      when={off().wrong}
      fallback={
        <Show when={!off().isWaiting} fallback={<span class="late">{common.loading}</span>}>
          {off().words.trim()
            ? t.noneFound({ words: off().words.trim() })
            : off().kind === 'issues'
              ? t.noneOff
              : t.noMergesOff}
        </Show>
      }
    >
      <span role="alert">{off().wrong}</span>{' '}
      <button class="as-link" type="button" onClick={() => void props.board.loadOff()}>
        {common.tryAgain}
      </button>
    </Show>
  );
}

/** Which arrow key goes to the column before. */
export const isBack = (key: string) => key === (isRightToLeft() ? 'ArrowRight' : 'ArrowLeft');
