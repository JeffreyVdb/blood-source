import { onSettled, Show } from 'solid-js';
import { otherReader } from '../../api/client';
import * as t from '#texts/unread';
import { unread, watchUnread } from './unread';

const MOST = 99;

/** The number on the bell. It says nothing by itself when it changes: that would be with each poll. */
export default function Unread() {
  onSettled(watchUnread);
  return (
    <Show when={!otherReader() && unread() > 0}>
      <span class="bell-count num">
        <span aria-hidden="true">{unread() > MOST ? t.many : unread()}</span>
        <span class="sr"> {t.count({ count: unread() })}</span>
      </span>
    </Show>
  );
}
