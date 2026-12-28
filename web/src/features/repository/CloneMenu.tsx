import * as t from '#texts/source';
import { lazy, Loading, onSettled } from 'solid-js';
import type { Repo } from '../../api/shapes';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { ahead } from '../../design/ahead';
import { soon } from '../../design/near';

/** Not needed to draw a page, so it comes when the browser has time. */
const loadPanel = () => import('./ClonePanel');
const ClonePanel = lazy(loadPanel);

export function CloneMenu(props: { repo: Repo }) {
  onSettled(() => soon(() => ahead(loadPanel)));
  return (
    <Menu
      class="button"
      kind="panel"
      align="end"
      button={
        <>
          {t.clone}
          <Icon name="down" />
        </>
      }
    >
      <Loading fallback={null}>
        <ClonePanel repo={props.repo} />
      </Loading>
    </Menu>
  );
}
