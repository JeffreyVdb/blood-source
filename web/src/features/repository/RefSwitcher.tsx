import * as t from '#texts/repository';
import { createSignal, lazy, Loading, onSettled, Show } from 'solid-js';
import type { Point, PointKind, Repo } from '../../api/shapes';
import { useActions } from '../../app/actions';
import { pointName } from '../../app/addresses';
import { Icon } from '../../design/Icon';
import { ahead } from '../../design/ahead';
import { soon } from '../../design/near';

/** Not needed to draw a page, so it comes when the browser has time, or when it is opened. */
const loadSwitch = () => import('./SwitchRef');
const SwitchRef = lazy(loadSwitch);

export const ICONS = { branch: 'branch', tag: 'tag', commit: 'commit' } as const;

const SWITCH = {
  branch: t.switchFromBranch,
  tag: t.switchFromTag,
  commit: t.switchFromCommit,
};

export interface SwitcherProps {
  repo: Repo;
  /** Nothing if the page is not at one place. Then `words` says what it shows: all branches, if there is no `label`. */
  point?: Pick<Point, 'kind' | 'name'>;
  words?: string;
  /** For a page with two of them: what this one is for, such as 'Compare with'. */
  label?: string;
  /** With a `label`: the same with what is chosen, for a screen reader. 'other' if that is not known. */
  about?: Record<PointKind | 'other', (values: { name: string }) => string>;
  /** The key that opens it, `w` without one. */
  keys?: string;
  /** Where a tag or a commit makes no sense. */
  only?: 'branch';
  to: (point: { kind: PointKind; name: string }) => string;
  /** Where there is nothing at this path, it leads to the files at the top, and says so. */
  path?: string;
}

/**
 * The button that says at which branch, tag or commit the page is, and leads to the same page at
 * another one. `to` makes the address: for files it keeps the path. `w` opens it.
 */
export function RefSwitcher(props: SwitcherProps) {
  const [open, setOpen] = createSignal(false);
  /** What it does, for those who cannot see where it stands. */
  const about = () => {
    const { point, words = '' } = props;
    const name = point ? pointName(point) : words;
    if (props.about) return props.about[point?.kind ?? 'other']({ name });
    return point ? SWITCH[point.kind]({ name }) : t.switchFromAll;
  };
  onSettled(() => soon(() => ahead(loadSwitch)));
  useActions(() => [
    {
      words: props.label ?? t.switchRef,
      group: `${props.repo.owner}/${props.repo.name}`,
      icon: 'branch',
      keys: props.keys ?? 'w',
      run: () => setOpen(true),
    },
  ]);
  return (
    <>
      <button
        class="button quiet ref-button"
        type="button"
        aria-haspopup="dialog"
        aria-label={about()}
        title={props.label ?? about()}
        onClick={() => setOpen(true)}
      >
        <Icon name={ICONS[props.point?.kind ?? 'branch']} />
        <span class="ref-name">{props.point ? pointName(props.point) : props.words}</span>
        <Icon name="down" />
      </button>
      <Loading fallback={null}>
        <Show when={open()}>
          {/* Not spread: the code for that alone is 2 KB on the first page. */}
          <SwitchRef of={props} onClose={() => setOpen(false)} />
        </Show>
      </Loading>
    </>
  );
}
