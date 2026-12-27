import { useNavigate } from '@solidjs/router';
import { createEffect, createMemo, createSignal, Show } from 'solid-js';
import { getJson } from '../../api/client';
import { BASE } from '../../api/page';
import type { Point, PointKind, Repo } from '../../api/shapes';
import { useActions } from '../../app/actions';
import { pointName, repoAddress } from '../../app/addresses';
import { Dialog } from '../../design/Dialog';
import { Icon } from '../../design/Icon';
import { Picker, type Choice, type ChoiceGroup } from '../../design/Picker';

const ICONS = { branch: 'branch', tag: 'tag', commit: 'commit' } as const;
const TYPING_MS = 70;
const SHOWN = 30;
/** The start of an id: at least as long as Git asks for. */
const ID = /^[0-9a-f]{4,64}$/i;

interface Props {
  repo: Repo;
  /** Nothing if the page is not at one place. Then `words` says what it shows. */
  point?: Pick<Point, 'kind' | 'name'>;
  words?: string;
  /** For a page with two of them: what this one is for, such as 'Compare with'. */
  label?: string;
  /** The key that opens it, `w` without one. */
  keys?: string;
  to: (point: { kind: PointKind; name: string }) => string;
}

/**
 * The button that says at which branch, tag or commit the page is, and leads to the same page at
 * another one. `to` makes the address: for files it keeps the path. `w` opens it.
 */
export function RefSwitcher(props: Props) {
  const [open, setOpen] = createSignal(false);
  const from = () => (props.point ? `${props.point.kind} ${props.point.name}` : props.words);
  useActions(() => [
    {
      words: props.label ?? 'Switch branch or tag',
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
        title={props.label ?? `Switch from ${from()}`}
        onClick={() => setOpen(true)}
      >
        <Icon name={ICONS[props.point?.kind ?? 'branch']} />
        <span class="sr">
          {props.label ? `${props.label}: ` : 'Switch from '}
          {props.point?.kind}{' '}
        </span>
        <span class="ref-name">{props.point ? pointName(props.point) : props.words}</span>
        <Icon name="down" />
      </button>
      <Show when={open()}>
        <Switcher {...props} onClose={() => setOpen(false)} />
      </Show>
    </>
  );
}

interface Names {
  names: string[];
  more: boolean;
}
const NONE: Names = { names: [], more: false };

function Switcher(props: Props & { onClose: () => void }) {
  const navigate = useNavigate();
  const [text, setText] = createSignal('');
  const [found, setFound] = createSignal<{ branch: Names; tag: Names }>();
  const [busy, setBusy] = createSignal(true);
  let isFirst = true;

  createEffect(
    () => ({ now: text().trim(), at: `${BASE}/repos${repoAddress(props.repo)}/refs` }),
    ({ now, at }) => {
      const left = new AbortController();
      const ask = (kind: 'branch' | 'tag') =>
        getJson(`${at}?kind=${kind}&q=${encodeURIComponent(now)}&limit=${SHOWN}`, {
          read: (json) => json as Names,
          signal: left.signal,
        });
      const askBoth = async () => {
        setBusy(true);
        try {
          const [branch, tag] = await Promise.all([ask('branch'), ask('tag')]);
          setFound({ branch, tag });
        } catch {
          if (!left.signal.aborted) setFound({ branch: NONE, tag: NONE });
        }
        if (!left.signal.aborted) setBusy(false);
      };
      const timer = setTimeout(askBoth, isFirst ? 0 : TYPING_MS);
      isFirst = false;
      return () => {
        clearTimeout(timer);
        left.abort();
      };
    },
  );

  const choice = (kind: PointKind, name: string): Choice => {
    const isHere = props.point?.kind === kind && props.point.name === name;
    return {
      id: `${kind}/${name}`,
      to: props.to({ kind, name }),
      content: (
        <>
          <Icon name={isHere ? 'check' : ICONS[kind]} />
          <span class="picker-words">
            {kind === 'commit' ? `Commit ${name}` : name}
            {isHere ? <span class="sr"> (here)</span> : null}
          </span>
          {kind === 'branch' && name === props.repo.default_branch ? (
            <span class="label">Default</span>
          ) : null}
        </>
      ),
    };
  };
  const group = (title: string, kind: 'branch' | 'tag'): ChoiceGroup => {
    const { names, more } = found()?.[kind] ?? NONE;
    return {
      name: more ? `${title} (the first ${names.length}: type to find others)` : title,
      choices: names.map((name) => choice(kind, name)),
    };
  };
  const groups = createMemo(() => {
    const now = text().trim();
    const id = ID.test(now) ? [choice('commit', now.toLowerCase())] : [];
    return [group('Branches', 'branch'), group('Tags', 'tag'), { name: 'Commits', choices: id }];
  });

  return (
    <Dialog
      title={props.label ?? 'Switch branch or tag'}
      kind="top"
      onClose={() => props.onClose()}
    >
      <Picker
        label={props.label ?? 'Switch branch or tag'}
        placeholder="A branch, a tag or the id of a commit"
        text={text()}
        onText={setText}
        groups={groups()}
        busy={busy()}
        none={<p>No branch or tag has this in its name.</p>}
        onPick={(picked) => {
          props.onClose();
          if (picked.to) navigate(picked.to);
        }}
      />
    </Dialog>
  );
}
