import { useNavigate } from '@solidjs/router';
import { createEffect, createMemo, createSignal, Show } from 'solid-js';
import { getJson } from '../../api/client';
import { BASE, fetchPage } from '../../api/page';
import type { Point, PointKind, Repo } from '../../api/shapes';
import { useActions } from '../../app/actions';
import { encodePath, pointName, repoAddress } from '../../app/addresses';
import { Dialog } from '../../design/Dialog';
import { Icon } from '../../design/Icon';
import { toast } from '../../design/toast';
import { Picker, type Choice, type ChoiceGroup } from '../../design/Picker';

const ICONS = { branch: 'branch', tag: 'tag', commit: 'commit' } as const;
const TYPING_MS = 70;
const SHOWN = 30;
/** The start of an id: at least as long as Git asks for. */
const ID = /^[0-9a-f]{4,64}$/i;

/**
 * The button that says at which branch, tag or commit the page is, and leads to the same page at
 * another one. `to` makes the address: for files it keeps the path. `w` opens it.
 */
export function RefSwitcher(props: {
  repo: Repo;
  point: Point;
  to: (point: { kind: PointKind; name: string }) => string;
  /** Where there is nothing at this path, it leads to the files at the top, and says so. */
  path?: string;
}) {
  const [open, setOpen] = createSignal(false);
  useActions(() => [
    {
      words: 'Switch branch or tag',
      group: `${props.repo.owner}/${props.repo.name}`,
      icon: 'branch',
      keys: 'w',
      run: () => setOpen(true),
    },
  ]);
  return (
    <>
      <button
        class="button quiet ref-button"
        type="button"
        aria-haspopup="dialog"
        title={`Switch from ${props.point.kind} ${props.point.name}`}
        onClick={() => setOpen(true)}
      >
        <Icon name={ICONS[props.point.kind]} />
        <span class="sr">Switch from {props.point.kind} </span>
        <span class="ref-name">{pointName(props.point)}</span>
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

function Switcher(props: {
  repo: Repo;
  point: Point;
  to: (point: { kind: PointKind; name: string }) => string;
  path?: string;
  onClose: () => void;
}) {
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

  /** The same path if it exists there. The page is fetched either way. */
  const go = async (to: string, picked: string) => {
    const path = props.path;
    const [kind = '', ...rest] = picked.split('/');
    const name = rest.join('/');
    props.onClose();
    if (path && (await fetchPage(to)).error?.status === 404) {
      const top = `${repoAddress(props.repo)}/src/${kind}/${encodePath(name)}`;
      if (!(await fetchPage(top)).error) {
        navigate(top);
        toast(`${path} does not exist at ${name}. These are the files there.`);
        return;
      }
    }
    navigate(to);
  };

  const choice = (kind: PointKind, name: string): Choice => {
    const isHere = props.point.kind === kind && props.point.name === name;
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
    <Dialog title="Switch branch or tag" kind="top" onClose={() => props.onClose()}>
      <Picker
        label="Switch branch or tag"
        placeholder="A branch, a tag or the id of a commit"
        text={text()}
        onText={setText}
        groups={groups()}
        busy={busy()}
        none={<p>No branch or tag has this in its name.</p>}
        onPick={(picked) => {
          if (picked.to) void go(picked.to, picked.id);
        }}
      />
    </Dialog>
  );
}
