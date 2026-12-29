import * as t from '#texts/source';
import { createSignal, lazy, Loading, Show } from 'solid-js';
import type { Repo } from '../../api/shapes';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { ahead } from '../../design/ahead';

/** Not needed to draw a page, so it loads when somebody points at or opens the menu. */
const loadPanel = () => import('./ClonePanel');
const ClonePanel = lazy(loadPanel);

export function CloneMenu(props: { repo: Repo }) {
  const [opened, setOpened] = createSignal(false);
  return (
    <Menu
      class="button"
      kind="panel"
      align="end"
      onWarm={() => ahead(loadPanel)}
      onToggle={(open) => open && setOpened(true)}
      button={
        <>
          {t.clone}
          <Icon name="down" />
        </>
      }
    >
      <Show when={opened()}>
        <Loading fallback={null}>
          <ClonePanel repo={props.repo} />
        </Loading>
      </Show>
    </Menu>
  );
}
