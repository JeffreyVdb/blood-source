import { Show } from 'solid-js';
import * as t from '#texts/mirrors';
import type { MirrorsData } from '../../api/shapes-mirrors';
import { NotOffered, Part } from '../settings/parts';
import { MirrorForm } from './MirrorForm';
import { MirrorWay } from './MirrorWay';

export default function NewMirrorSection(props: { data: MirrorsData }) {
  const view = () => props.data.mirrors;
  const isFull = () =>
    view().list.filter(({ direction }) => direction === 'push').length >= view().most;
  const refused = () => {
    if (props.data.repo.archived) return t.archived;
    if (!view().on) return t.serverOff;
    return isFull() ? t.most({ count: view().most }) : undefined;
  };
  return (
    <>
      <MirrorWay repo={props.data.repo} words={t.newMirror} />
      <Part title={t.whereTo} about={t.pushedToAbout}>
        <Show when={refused()} fallback={<MirrorForm repo={props.data.repo} />}>
          {(why) => <NotOffered>{why()}</NotOffered>}
        </Show>
      </Part>
    </>
  );
}
