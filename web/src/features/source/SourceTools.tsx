import type { JSX } from '@solidjs/web';
import type { Point, Repo } from '../../api/shapes';
import { pointAddress } from '../../app/addresses';
import { useRepo } from '../../app/repo';
import { Icon } from '../../design/Icon';
import { Crumbs } from '../repository/Crumbs';
import { RefSwitcher } from '../repository/RefSwitcher';

/** The line above files: where in the history they are, going to one of them, and what is added. */
export function SourceTools(props: {
  repo: Repo;
  point: Point;
  path: string;
  /** Between the switcher and the search. Without it, the path stands there: the page's heading. */
  middle?: JSX.Element;
  /** At the end. */
  children?: JSX.Element;
}) {
  const { findFile } = useRepo();
  return (
    <div class="source-tools">
      <RefSwitcher
        repo={props.repo}
        point={props.point}
        to={(point) => pointAddress(props.repo, point, props.path)}
      />
      {props.middle ?? <Crumbs repo={props.repo} point={props.point} path={props.path} />}
      <div class="source-tools-end">
        <button class="button quiet" type="button" title="Go to file" onClick={findFile}>
          <Icon name="file" />
          <span class="wide-words">Go to file</span>
          <span class="sr narrow-words">Go to file</span>
        </button>
        {props.children}
      </div>
    </div>
  );
}
