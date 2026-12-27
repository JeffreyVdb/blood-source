import { Show } from 'solid-js';
import * as t from '#texts/hooks';
import type { HooksData } from '../../api/shapes-hooks';
import { NotOffered, Part } from '../settings/parts';
import { HookForm } from './HookForm';
import { Way } from './parts';
import { placeOf } from './place';

export default function NewHookSection(props: { data: HooksData }) {
  const place = () => placeOf(props.data);
  const isFull = () => (props.data.hooks.list?.length ?? 0) >= props.data.hooks.most;
  return (
    <>
      <Way place={place()} steps={[]} />
      <Part title={t.whereAndWhat} about={place().about}>
        <Show when={!place().isArchived} fallback={<NotOffered>{t.archived}</NotOffered>}>
          <Show
            when={!isFull()}
            fallback={<NotOffered>{t.most({ count: props.data.hooks.most })}</NotOffered>}
          >
            <HookForm place={place()} />
          </Show>
        </Show>
      </Part>
    </>
  );
}
