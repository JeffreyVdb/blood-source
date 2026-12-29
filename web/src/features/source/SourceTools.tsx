import type { JSX } from '@solidjs/web';
import * as t from '#texts/repository';
import type { Point, Repo } from '../../api/shapes';
import { placeAddress, type View } from '../../app/addresses';
import { useRepo } from '../../app/repo';
import { Icon } from '../../design/Icon';
import { Crumbs } from '../repository/Crumbs';
import { RefSwitcher } from '../repository/RefSwitcher';

/** The line above files: where in the history they are, going to one of them, and what is added. */
export function SourceTools(props: {
  repo: Repo;
  point: Point;
  path: string;
  /** Only when the path is not UTF-8. */
  link?: string;
  /** The page that the switcher leads to at another branch. */
  view?: View;
  /** Before everything else. */
  start?: JSX.Element;
  /** Between the switcher and the search. Without it, the path stands there: the page's heading. */
  middle?: JSX.Element;
  /** At the end. */
  children?: JSX.Element;
}) {
  const { findFile } = useRepo();
  return (
    <div class="source-tools">
      {props.start}
      <RefSwitcher
        repo={props.repo}
        point={props.point}
        path={props.path}
        to={(point) => placeAddress(props.repo, point, props, props.view)}
      />
      {props.middle ?? (
        <Crumbs repo={props.repo} point={props.point} path={props.path} link={props.link} />
      )}
      <div class="source-tools-end">
        <button class="button quiet" type="button" title={t.goToFile} onClick={findFile}>
          <Icon name="find-file" />
          <span class="wide-words">{t.goToFile}</span>
          <span class="sr narrow-words">{t.goToFile}</span>
        </button>
        {props.children}
      </div>
    </div>
  );
}
