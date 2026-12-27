import { createSignal, For, Show, untrack } from 'solid-js';
import * as fields from '#texts/fields';
import * as t from '#texts/board';
import type { Card } from '../../api/shapes-board';
import { Dialog } from '../../design/Dialog';
import { SendButton } from '../../design/Field';
import { Icon } from '../../design/Icon';
import type { Board } from './model';
import { closes, OFF, placeAt, positionOf } from './moves';

/** Moves a card without dragging and without special keys: a column, a place in it, and a button. */
export function MoveDialog(props: {
  board: Board;
  card: Card;
  onClose: () => void;
  onDone: () => void;
}) {
  const { board, card } = untrack(() => ({ board: props.board, card: props.card }));
  const [column, setColumn] = createSignal(positionOf(board.lists, card.number)?.list.id ?? OFF);
  const [place, setPlace] = createSignal('first');
  const [busy, setBusy] = createSignal(false);
  const columns = () => board.view().lists.filter((list) => list.id !== OFF);
  const target = () => columns().find((list) => list.id === column());
  const others = () => target()?.cards.filter((other) => other.number !== card.number) ?? [];

  const move = async (event: SubmitEvent) => {
    event.preventDefault();
    if (busy()) return;
    // The end of a long column is further down than what is loaded.
    if (place() === 'last' && target()?.more) {
      setBusy(true);
      await board.loadAll(column());
    }
    const list = board.lists.find((one) => one.id === column());
    const behind = others().findIndex((other) => `${other.number}` === place()) + 1;
    const at = place() === 'last' ? Infinity : behind;
    const to = list
      ? placeAt(list, at, card.number)
      : { column: column(), after: null, before: null };
    props.onClose();
    board.move({ ...to, card });
    props.onDone();
  };

  return (
    <Dialog title={t.moveCard({ number: `${card.number}` })} onClose={() => props.onClose()}>
      <form class="form" onSubmit={move} novalidate>
        <p class="muted" dir="auto">
          {card.title}
        </p>
        <div class="field">
          <label for="move-column">{t.column}</label>
          <select
            class="input"
            id="move-column"
            onChange={(event) => {
              setColumn(Number(event.currentTarget.value));
              setPlace('first');
            }}
          >
            <For each={columns()}>
              {(list) => (
                <option value={`${list.id}`} selected={list.id === column()}>
                  {list.name}
                </option>
              )}
            </For>
            <option value={`${OFF}`} selected={column() === OFF}>
              {t.off}
            </option>
          </select>
        </div>
        <Show when={target()}>
          <div class="field">
            <label for="move-place">{t.place}</label>
            <select
              class="input"
              id="move-place"
              onChange={(event) => setPlace(event.currentTarget.value)}
            >
              <option value="first" selected={place() === 'first'}>
                {t.atTop}
              </option>
              <For each={others()}>
                {(other) => (
                  <option value={`${other.number}`} selected={place() === `${other.number}`}>
                    {t.below({ number: `${other.number}`, title: other.title })}
                  </option>
                )}
              </For>
              <option value="last" selected={place() === 'last'}>
                {t.atEnd}
              </option>
            </select>
          </div>
        </Show>
        <div role="status">
          <Show when={consequence(card, target())}>
            {(words) => (
              <div class="notice wait">
                <Icon name="issue" />
                <p>{words()}</p>
              </div>
            )}
          </Show>
        </div>
        <div class="choices">
          <SendButton busy={busy()}>{t.moveIt}</SendButton>
          <button class="button quiet" type="button" onClick={() => props.onClose()}>
            {fields.cancel}
          </button>
        </div>
      </form>
    </Dialog>
  );
}

/** What happens beside moving, if anything. */
function consequence(card: Card, target: { done: boolean } | undefined): string | undefined {
  if (!target) return undefined;
  if (closes(card, target)) return t.willClose;
  if (target.done && card.kind === 'merge' && card.state === 'open') return t.mergeStaysOpen;
  if (!target.done && card.kind === 'issue' && card.state === 'closed') return t.staysClosed;
  return undefined;
}
