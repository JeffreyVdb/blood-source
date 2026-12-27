import { useLocation } from '@solidjs/router';
import * as fields from '#texts/fields';
import * as t from '#texts/one-merge';
import { createUniqueId, createSignal, Show } from 'solid-js';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { readPlace } from '../diff/place';
import type { Lines } from './placing';

/**
 * Chooses the lines of a comment by their numbers: for a screen reader, and for everybody who does
 * not want to aim. It begins with the lines that the address names.
 */
export function ChooseLines(props: { path: string; onChoose: (lines: Lines) => void }) {
  const location = useLocation();
  const id = createUniqueId();
  const [wrong, setWrong] = createSignal(false);
  const [now, setNow] = createSignal<Partial<Lines>>({});
  const look = (open: boolean) => {
    if (!open) return;
    const place = readPlace(location.hash);
    setWrong(false);
    setNow(place?.path === props.path ? place : {});
  };
  return (
    <Menu
      kind="panel"
      align="end"
      class="icon-button choose-button"
      label={t.commentOnFile({ path: props.path })}
      title={t.commentOnLines}
      button={<Icon name="comment" />}
      onToggle={look}
    >
      {(close) => (
        <form
          class="form choose-lines"
          novalidate
          onSubmit={(event) => {
            event.preventDefault();
            const values = new FormData(event.currentTarget);
            const from = Number(values.get('from'));
            const to = Number(values.get('to')) || from;
            if (!Number.isInteger(from) || !Number.isInteger(to) || from < 1 || to < 1)
              return setWrong(true);
            close();
            props.onChoose({
              path: props.path,
              side: values.get('side') === 'L' ? 'L' : 'R',
              from: Math.min(from, to),
              to: Math.max(from, to),
            });
          }}
        >
          <p class="choose-title">{t.commentOnLines}</p>
          <div class="choose-numbers">
            <div class="field">
              <label for={`${id}-from`}>{t.fromLine}</label>
              <input
                class="input"
                id={`${id}-from`}
                name="from"
                type="number"
                min="1"
                value={now().from ?? ''}
                aria-invalid={wrong() ? 'true' : undefined}
                aria-describedby={`${id}-wrong`}
              />
            </div>
            <div class="field">
              <label for={`${id}-to`}>{t.toLine}</label>
              <input
                class="input"
                id={`${id}-to`}
                name="to"
                type="number"
                min="1"
                value={now().to ?? ''}
              />
            </div>
          </div>
          <div class="field">
            <label for={`${id}-side`}>{t.version}</label>
            <select class="input" id={`${id}-side`} name="side">
              <option value="R" selected={now().side !== 'L'}>
                {t.versionAfter}
              </option>
              <option value="L" selected={now().side === 'L'}>
                {t.versionBefore}
              </option>
            </select>
          </div>
          <div id={`${id}-wrong`} role="alert">
            <Show when={wrong()}>
              <p class="error">
                <Icon name="issue" />
                {t.enterLine}
              </p>
            </Show>
          </div>
          <div class="choices">
            <button class="button" type="submit">
              {t.writeComment}
            </button>
            <button class="button quiet" type="button" onClick={close}>
              {fields.cancel}
            </button>
          </div>
        </form>
      )}
    </Menu>
  );
}
