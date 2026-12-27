import { useNavigate } from '@solidjs/router';
import * as repository from '#texts/repository';
import * as t from '#texts/repository-switch';
import { createEffect, createMemo, createSignal } from 'solid-js';
import { getJson } from '../../api/client';
import { BASE, fetchPage } from '../../api/page';
import type { PointKind } from '../../api/shapes';
import { encodePath, repoAddress } from '../../app/addresses';
import { Dialog } from '../../design/Dialog';
import { Icon } from '../../design/Icon';
import { Picker, type Choice, type ChoiceGroup } from '../../design/Picker';
import { toast } from '../../design/toast';
import { ICONS, type SwitcherProps } from './RefSwitcher';

const TYPING_MS = 70;
const SHOWN = 30;
/** The start of an id: at least as long as Git asks for. */
const ID = /^[0-9a-f]{4,64}$/i;

const TITLES = {
  branch: { all: repository.branches, first: t.firstBranches },
  tag: { all: repository.tags, first: t.firstTags },
};

interface Names {
  names: string[];
  more: boolean;
}
const NONE: Names = { names: [], more: false };

/** What [RefSwitcher] opens: a list of branches and tags to choose from. */
export default function SwitchRef(props: SwitcherProps & { onClose: () => void }) {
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
        toast(t.notThere({ path, name }));
        return;
      }
    }
    navigate(to);
  };

  const choice = (kind: PointKind, name: string): Choice => {
    const isHere = props.point?.kind === kind && props.point.name === name;
    return {
      id: `${kind}/${name}`,
      to: props.to({ kind, name }),
      content: (
        <>
          <Icon name={isHere ? 'check' : ICONS[kind]} />
          <span class="picker-words">
            {kind === 'commit' ? t.commit({ id: name }) : name}
            {isHere ? <span class="sr"> {t.here}</span> : null}
          </span>
          {kind === 'branch' && name === props.repo.default_branch ? (
            <span class="label">{t.isDefault}</span>
          ) : null}
        </>
      ),
    };
  };
  const group = (kind: 'branch' | 'tag'): ChoiceGroup => {
    const { names, more } = found()?.[kind] ?? NONE;
    return {
      name: more ? TITLES[kind].first({ count: names.length }) : TITLES[kind].all,
      choices: names.map((name) => choice(kind, name)),
    };
  };
  const groups = createMemo(() => {
    const now = text().trim();
    const id = ID.test(now) ? [choice('commit', now.toLowerCase())] : [];
    return [group('branch'), group('tag'), { name: repository.commits, choices: id }];
  });

  return (
    <Dialog title={props.label ?? repository.switchRef} kind="top" onClose={() => props.onClose()}>
      <Picker
        label={props.label ?? repository.switchRef}
        placeholder={t.placeholder}
        text={text()}
        onText={setText}
        groups={groups()}
        busy={busy()}
        none={<p>{t.none}</p>}
        onPick={(picked) => {
          if (picked.to) void go(picked.to, picked.id);
        }}
      />
    </Dialog>
  );
}
