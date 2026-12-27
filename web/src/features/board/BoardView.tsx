import { useNavigate } from '@solidjs/router';
import {
  createEffect,
  createSignal,
  createUniqueId,
  flush,
  For,
  onSettled,
  Show,
  untrack,
} from 'solid-js';
import * as common from '#texts/common';
import * as t from '#texts/board';
import type { Repo } from '../../api/shapes';
import type { Card } from '../../api/shapes-board';
import { useActions } from '../../app/actions';
import { repoAddress } from '../../app/addresses';
import { number } from '../../app/language';
import { Icon } from '../../design/Icon';
import { ColumnDialog, DeleteColumn } from './ColumnDialogs';
import { ColumnView, isBack } from './ColumnView';
import { countBefore, listenForDrags, type At } from './drag';
import { MoveDialog } from './MoveDialog';
import type { Board, Kind } from './model';
import { closes, OFF, placeAt, positionOf, step, type Step } from './moves';

/** Between the board and the lower edge of the window. */
const BELOW = 24;

type Open =
  { what: 'add' } | { what: 'edit' | 'delete'; column: number } | { what: 'move'; card: Card };

const cardAt = (number: number) => `[data-card="${number}"]`;

/** The board: its tools, its columns side by side, and all the ways to move something. */
export function BoardView(props: { board: Board; repo: Repo }) {
  // The board of one repository. Another one makes another view.
  const board = untrack(() => props.board);
  const navigate = useNavigate();
  const help = createUniqueId();
  const view = () => board.view();
  const home = () => repoAddress(props.repo);
  let root: HTMLElement | undefined;

  const [open, setOpen] = createSignal<Open>();
  const close = () => setOpen(undefined);
  /** For screen readers, what has just happened. */
  const [news, setNews] = createSignal('');
  /** In each list, the card that the Tab key comes to. */
  const [current, setCurrent] = createSignal<ReadonlyMap<number, number>>(new Map());

  const kinds = (): Kind[] => [
    ...(props.repo.has.issues ? (['issues'] as const) : []),
    ...(props.repo.has.merge_requests ? (['pulls'] as const) : []),
  ];

  // The focus. A card that goes to another column is a new element there, and the browser lets go of the old one.

  /** What has the focus, as a selector, and the column it was in. */
  let focus: { on: string; column: string } | undefined;
  const find = (selector: string) => root?.querySelector<HTMLElement>(selector) ?? undefined;
  const focusOn = (on: string, column = '') => {
    focus = { on, column };
    find(on)?.focus({ preventScroll: true });
    find(on)?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  };
  const noteFocus = (event: FocusEvent) => {
    const target = event.target as HTMLElement;
    const card = target.closest<HTMLElement>('[data-card]');
    const column = target.closest<HTMLElement>('[data-column]')?.dataset.column ?? '';
    const isHere = root?.contains(target) ?? false;
    if (view().held?.by === 'keys' && Number(target.dataset.card) !== view().held?.move.card.number)
      cancel();
    if (isHere && card) {
      const part = target.closest('.card-move') ? ' .card-move' : '';
      focus = { on: cardAt(Number(card.dataset.card)) + part, column };
      setCurrent((all) => new Map(all).set(Number(column), Number(card.dataset.card)));
    } else if (isHere && target.closest('.column-menu')) {
      focus = { on: `[data-column="${column}"] .column-menu`, column };
    } else {
      focus = undefined;
    }
  };
  const noteClick = (event: PointerEvent) => {
    const target = event.target as Element;
    if (!focus || find(focus.on)?.contains(target)) return;
    focus = undefined;
  };
  createEffect(view, () => {
    const now = document.activeElement;
    if (!focus || (now && now !== document.body)) return;
    const { on, column } = focus;
    if (find(on)) return focusOn(on, column);
    // Somebody else took it away. The name of its column is the nearest that is still there.
    find(`[data-column="${column}"] h2`)?.focus({ preventScroll: true });
  });

  // Saying where a card is

  const where = () => {
    const { held, lists } = board.now;
    const at = held && positionOf(lists, held.move.card.number);
    if (!held || !at || at.list.id === OFF) return t.nowOff;
    const said = { place: at.at + 1, total: at.list.count, column: at.list.name };
    return closes(held.move.card, at.list) ? t.nowAtCloses(said) : t.nowAt(said);
  };
  /** Says how a move ended, after it is made. */
  const sayPlaced = (card: Card) => {
    const at = positionOf(board.lists, card.number);
    const name = `${card.number}`;
    if (!at || at.list.id === OFF) return setNews(t.putOff({ number: name }));
    const said = { number: name, place: at.at + 1, total: at.list.count, column: at.list.name };
    setNews(closes(card, at.list) ? t.putDownCloses(said) : t.putDown(said));
  };

  const putDown = () => {
    const card = view().held?.move.card;
    board.putDown();
    if (card) sayPlaced(card);
  };
  function cancel() {
    const { held } = view();
    board.letGo();
    if (held) setNews(t.wentBack({ number: `${held.move.card.number}`, column: held.from }));
  }

  // Keys

  const wayOf = (key: string): Step | undefined => {
    if (key === 'ArrowLeft' || key === 'ArrowRight') return isBack(key) ? 'back' : 'on';
    const ways = { ArrowUp: 'up', ArrowDown: 'down', Home: 'first', End: 'last' } as const;
    return ways[key as keyof typeof ways];
  };
  const goTo = (number: number, way: Step) => {
    const now = positionOf(view().lists, number);
    if (!now) return;
    const { lists } = view();
    if (way === 'back' || way === 'on') {
      const next =
        way === 'on'
          ? lists.slice(lists.indexOf(now.list) + 1)
          : lists.slice(0, lists.indexOf(now.list)).reverse();
      const { cards } = next.find((list) => list.cards.length > 0) ?? now.list;
      const card = cards[Math.min(now.at, cards.length - 1)];
      if (card) focusOn(cardAt(card.number));
      return;
    }
    const { cards } = now.list;
    const last = cards.length - 1;
    const at = { up: now.at - 1, down: now.at + 1, first: 0, last }[way];
    const card = cards[Math.max(0, Math.min(at, last))];
    if (card) focusOn(cardAt(card.number));
  };
  const onKeyDown = (event: KeyboardEvent) => {
    const target = event.target as HTMLElement;
    // Only on the card itself: its button has keys of its own.
    const number = Number(target.dataset.card);
    if (!number || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    const { held, lists } = view();
    const way = wayOf(event.key);
    if (held?.by === 'pointer') return;
    if (held) {
      if (way) {
        const to = step(lists, number, way);
        if (to) board.carry(to);
        setNews(where());
      } else if (event.key === ' ' || event.key === 'Enter') putDown();
      else if (event.key === 'Escape') cancel();
      else return;
    } else if (way) goTo(number, way);
    else if (event.key === 'Enter') {
      const link = target.querySelector<HTMLAnchorElement>('.card-title');
      if (link) navigate(link.pathname);
    } else if (event.key === ' ' && board.isEditable) {
      if (board.pickUp(number, 'keys'))
        setNews(t.pickedUp({ number: `${number}`, where: where() }));
    } else return;
    event.preventDefault();
    event.stopPropagation();
  };

  // Pointers

  const columns = () => [...(root?.querySelectorAll('[data-column]') ?? [])];
  const columnAt = ({ x }: At) => {
    // Between two columns it is still the nearer one.
    const far = (element: Element) => {
      const { left, right } = element.getBoundingClientRect();
      return Math.max(left - x, x - right, 0);
    };
    return columns().sort((a, b) => far(a) - far(b))[0] as HTMLElement | undefined;
  };
  const overCard = (middle: At, pointer: At) => {
    const { held } = view();
    const column = columnAt(pointer);
    if (!held || !column) return;
    const list = view().lists.find(({ id }) => id === Number(column.dataset.column));
    if (!list) return;
    const others = [...column.querySelectorAll('[data-item]:not(.held)')];
    const at = countBefore(others, (box) => box.top + box.height / 2 < middle.y);
    board.carry(placeAt(list, at, held.move.card.number));
  };
  const overColumn = (id: number, pointer: At) => {
    const others = columns().filter((element) => {
      const other = Number((element as HTMLElement).dataset.column);
      return other !== id && other !== OFF;
    });
    const isRtl = document.documentElement.dir === 'rtl';
    const at = countBefore(others, (box) => {
      const middle = box.left + box.width / 2;
      return isRtl ? middle > pointer.x : middle < pointer.x;
    });
    board.carryColumn(at);
  };

  onSettled(() => {
    if (!root) return;
    const stage = root;
    // The rest of the window, so that the page itself does not scroll.
    const fit = () => {
      const top = stage.getBoundingClientRect().top + window.scrollY;
      stage.style.setProperty('--board-top', `${Math.round(top + BELOW)}px`);
    };
    const sizes = new ResizeObserver(fit);
    if (stage.parentElement) sizes.observe(stage.parentElement);
    fit();
    document.addEventListener('focusin', noteFocus);
    document.addEventListener('pointerdown', noteClick, true);
    const stop = listenForDrags(stage, {
      find: (target) => {
        if (!board.isEditable || view().held) return undefined;
        const card = target.closest<HTMLElement>('.card');
        if (card) return card;
        const column = target.closest('.column-head')?.closest<HTMLElement>('.column');
        return column && !column.classList.contains('off') ? column : undefined;
      },
      start: (element) => {
        const { card, column } = element.dataset;
        if (card) return board.pickUp(Number(card), 'pointer');
        board.pickUpColumn(Number(column));
        return true;
      },
      over: (middle, pointer) => {
        const { heldColumn } = view();
        if (heldColumn === undefined) overCard(middle, pointer);
        else overColumn(heldColumn, pointer);
      },
      drop: () => {
        const { held, heldColumn } = view();
        if (heldColumn !== undefined) board.putDownColumn();
        else putDown();
        return find(held ? cardAt(held.move.card.number) : `[data-column="${heldColumn}"]`);
      },
      cancel: () => {
        const { held, heldColumn } = view();
        if (heldColumn !== undefined) board.letGoOfColumn();
        else cancel();
        return find(held ? cardAt(held.move.card.number) : `[data-column="${heldColumn}"]`);
      },
      scrollers: (pointer) => {
        const list = view().held && columnAt(pointer)?.querySelector('.column-cards');
        return [
          { element: stage, way: 'x' as const },
          ...(list ? [{ element: list, way: 'y' as const }] : []),
        ];
      },
    });
    return () => {
      stop();
      sizes.disconnect();
      document.removeEventListener('focusin', noteFocus);
      document.removeEventListener('pointerdown', noteClick, true);
    };
  });

  // What there is to do

  const showOff = (isOpen: boolean) => {
    board.showOff(isOpen);
    // The browser keeps the column in view that was there, so this comes after the list is there.
    flush();
    if (isOpen) root?.scrollTo({ left: 0 });
  };
  useActions(() => {
    const group = `${props.repo.owner}/${props.repo.name}`;
    const isOpen = view().off.open;
    return [
      {
        words: isOpen ? t.hideOff : t.showOff,
        group,
        icon: 'issue' as const,
        run: () => showOff(!isOpen),
      },
      ...(board.isEditable
        ? [
            {
              words: t.addColumn,
              group,
              icon: 'plus' as const,
              keys: 'n',
              run: () => setOpen({ what: 'add' }),
            },
          ]
        : []),
    ];
  });
  const moving = () => {
    const now = open();
    return now?.what === 'move' ? now.card : undefined;
  };
  const columnFor = (what: 'edit' | 'delete') => {
    const now = open();
    if (now?.what !== what) return undefined;
    return view().lists.find((list) => list.id === now.column);
  };
  /** Nothing is on the board, and nothing could be. */
  const isBare = () =>
    view().unplaced === 0 && view().lists.every((list) => list.count === 0 && !list.more);
  const inColumns = () => view().lists.filter((list) => list.id !== OFF);

  return (
    <>
      <div class="board-tools">
        <button
          class="button quiet"
          type="button"
          aria-expanded={view().off.open ? 'true' : 'false'}
          onClick={() => showOff(!view().off.open)}
        >
          {t.off}
          <span class="count">{number(view().unplaced)}</span>
        </button>
        <Show when={board.isEditable}>
          <button class="button quiet" type="button" onClick={() => setOpen({ what: 'add' })}>
            <Icon name="plus" />
            {t.addColumn}
          </button>
        </Show>
      </div>
      <div role="alert" class="board-wrong">
        <Show when={view().wrong}>
          {(wrong) => (
            <div class="notice fail on-clot">
              <Icon name="issue" />
              <p>{wrong()}</p>
              <button
                class="icon-button"
                type="button"
                aria-label={common.close}
                onClick={() => board.dismiss()}
              >
                <Icon name="close" />
              </button>
            </div>
          )}
        </Show>
      </div>
      <Show when={isBare()}>
        <p class="muted prose">{board.isEditable ? t.bareEditable : t.bare}</p>
      </Show>
      <p class="sr" id={help}>
        {board.isEditable ? t.keys : t.keysToRead}
      </p>
      <div
        class={['board', { editable: board.isEditable, 'in-hand': Boolean(view().held) }]}
        ref={(element) => (root = element)}
        role="group"
        aria-label={t.title}
        onKeyDown={onKeyDown}
      >
        <For each={view().lists} keyed={(list) => list.id}>
          {(list) => (
            <ColumnView
              board={board}
              list={list()}
              home={home()}
              kinds={kinds()}
              isFirst={inColumns()[0]?.id === list().id}
              isLast={inColumns().at(-1)?.id === list().id}
              current={current().get(list().id)}
              canFill={board.isEditable && !isBare()}
              help={help}
              onMove={(card) => setOpen({ what: 'move', card })}
              onEdit={() => setOpen({ what: 'edit', column: list().id })}
              onDelete={() => setOpen({ what: 'delete', column: list().id })}
            />
          )}
        </For>
      </div>
      <p class="sr" aria-live="assertive">
        {news()}
      </p>
      <Show when={moving()} keyed>
        {(card) => (
          <MoveDialog
            board={board}
            card={card}
            onClose={close}
            onDone={() => {
              sayPlaced(card);
              // The dialog gives the focus back to a button that may be gone by now.
              focus = { on: `${cardAt(card.number)} .card-move`, column: '' };
            }}
          />
        )}
      </Show>
      <Show when={open()?.what === 'add'}>
        <ColumnDialog
          board={board}
          onClose={close}
          onDone={(name) => {
            setNews(t.columnAdded({ column: name }));
            root?.scrollTo({ left: root.scrollWidth * (document.dir === 'rtl' ? -1 : 1) });
          }}
        />
      </Show>
      <Show when={columnFor('edit')?.id} keyed>
        {(id) => (
          <ColumnDialog
            board={board}
            column={view().lists.find((list) => list.id === id)}
            onClose={close}
            onDone={(name) => setNews(t.columnSaved({ column: name }))}
          />
        )}
      </Show>
      <Show when={columnFor('delete')} keyed>
        {(column) => (
          <DeleteColumn
            board={board}
            column={column}
            others={inColumns().filter(({ id }) => id !== column.id)}
            onClose={close}
            onDone={(to) => {
              setNews(t.columnDeleted({ column: column.name }));
              focusOn(`[data-column="${to}"] h2`);
            }}
          />
        )}
      </Show>
    </>
  );
}
