import { createSignal, For, Show, untrack } from 'solid-js';
import * as fields from '#texts/fields';
import * as t from '#texts/board';
import { badText } from '../../api/client';
import { createForm } from '../../app/form';
import { Dialog } from '../../design/Dialog';
import { FormError, SelectField, SendButton, TextField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Swatch } from '../../design/Swatch';
import type { Board } from './model';
import type { List } from './moves';

/** The inks of DESIGN.md that a column can have. Violet is not among them: it means a release. */
const INKS = [
  { color: '', words: t.noColour },
  { color: 'cf0f27', words: t.scarlet },
  { color: 'ff5257', words: t.coral },
  { color: 'ffc24d', words: t.yellow },
  { color: '1f6f63', words: t.teal },
  { color: '17568c', words: t.blue },
  { color: '7f4300', words: t.brown },
  { color: '3a0510', words: t.dark },
];
/** As on the server. */
const MOST_LIMIT = 100_000;

function Cancel(props: { onClose: () => void }) {
  return (
    <button class="button quiet" type="button" onClick={() => props.onClose()}>
      {fields.cancel}
    </button>
  );
}

/** Adds a column, or changes one: name, colour, limit, and whether it is for what is done. */
export function ColumnDialog(props: {
  board: Board;
  column?: List;
  onClose: () => void;
  onDone: (name: string) => void;
}) {
  const { board, column } = untrack(() => ({ board: props.board, column: props.column }));
  const color = column?.color ?? '';
  const isOther = !INKS.some((ink) => ink.color === color);
  const inks = isOther ? [...INKS, { color, words: t.presentColour }] : INKS;
  const { busy, at, submit } = createForm<'column-name' | 'limit' | 'color' | 'done'>({
    check: ({ 'column-name': name, limit }) => {
      if (!name.trim()) return { at: 'column-name', text: fields.enterName };
      const most = limit.trim();
      if (most && !(/^\d+$/.test(most) && Number(most) >= 1 && Number(most) <= MOST_LIMIT))
        return { at: 'limit', text: t.wrongLimit };
      return undefined;
    },
    send: async ({ 'column-name': name, limit, color, done }) => {
      const body = { name: name.trim(), color, limit: Number(limit), done: Boolean(done) };
      if (column) await board.edit('PATCH', `/columns/${column.id}`, body);
      else await board.edit('POST', '/columns', body);
      props.onClose();
      props.onDone(body.name);
    },
    explain: (error) => (badText(error) ? { at: 'column-name', text: error.message } : undefined),
  });
  return (
    <Dialog title={column ? t.editColumn : t.addColumn} onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <TextField
          name="column-name"
          label={fields.name}
          value={column?.name}
          error={at('column-name')}
        />
        <fieldset class="choices-field inks">
          <legend>{t.colour}</legend>
          <For each={inks}>
            {(ink) => (
              <label class="ink-choice">
                <input type="radio" name="color" value={ink.color} checked={ink.color === color} />
                <Swatch color={ink.color} />
                {ink.words}
              </label>
            )}
          </For>
        </fieldset>
        <TextField
          name="limit"
          label={t.limit}
          hint={t.limitHint}
          value={column?.limit ? `${column.limit}` : ''}
          error={at('limit')}
          exact
        />
        <label class="choice">
          <input type="checkbox" name="done" checked={column?.done ?? false} />
          <span>
            <strong>{t.isDone}</strong>
            <span class="hint">{t.isDoneHint}</span>
          </span>
        </label>
        <div class="choices">
          <SendButton busy={busy()}>{column ? t.saveIt : t.addIt}</SendButton>
          <Cancel onClose={() => props.onClose()} />
        </div>
      </form>
    </Dialog>
  );
}

/** Deletes a column. Its cards go to another one, and never away. */
export function DeleteColumn(props: {
  board: Board;
  column: List;
  others: List[];
  onClose: () => void;
  onDone: (to: number) => void;
}) {
  const { board, column, others } = untrack(() => ({
    board: props.board,
    column: props.column,
    others: props.others,
  }));
  const usual = others.find((other) => !other.done) ?? others[0];
  const [to, setTo] = createSignal(usual?.id ?? 0);
  const { busy, at, submit } = createForm<'to'>({
    send: async () => {
      await board.edit('DELETE', `/columns/${column.id}?to=${to()}`);
      props.onClose();
      props.onDone(to());
    },
  });
  return (
    <Dialog title={t.askDelete({ column: column.name })} onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <Show when={column.count > 0} fallback={<p>{t.deleteEmpty}</p>}>
          <p>{t.deleteCards({ count: column.count })}</p>
          <div onChange={(event) => setTo(Number((event.target as HTMLSelectElement).value))}>
            <SelectField
              name="to"
              label={t.cardsGoTo}
              value={`${usual?.id}`}
              options={others.map(({ id, name }) => ({ value: `${id}`, words: name }))}
            />
          </div>
          <Show when={others.find(({ id }) => id === to())?.done}>
            <div class="notice wait" role="status">
              <Icon name="issue" />
              <p>{t.deleteCloses}</p>
            </div>
          </Show>
        </Show>
        <div class="choices">
          <SendButton busy={busy()}>{t.deleteIt}</SendButton>
          <Cancel onClose={() => props.onClose()} />
        </div>
      </form>
    </Dialog>
  );
}
