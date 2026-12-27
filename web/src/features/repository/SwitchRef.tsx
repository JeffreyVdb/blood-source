import { useBeforeLeave, useNavigate } from '@solidjs/router';
import * as repository from '#texts/repository';
import * as t from '#texts/repository-switch';
import { createMemo, createSignal, onCleanup, untrack } from 'solid-js';
import { getJson } from '../../api/client';
import { BASE, fetchPage } from '../../api/page';
import type { PointKind } from '../../api/shapes';
import { encodePath, repoAddress } from '../../app/addresses';
import { Dialog } from '../../design/Dialog';
import { Icon } from '../../design/Icon';
import { Picker, type Choice, type ChoiceGroup } from '../../design/Picker';
import { createSearch } from '../../design/search';
import { toast } from '../../design/toast';
import { ICONS, type SwitcherProps } from './RefSwitcher';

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
export default function SwitchRef(props: { of: SwitcherProps; onClose: () => void }) {
  const navigate = useNavigate();
  const [text, setText] = createSignal('');
  const search = createSearch(
    () => text().trim(),
    async (words, signal) => {
      const ask = (kind: 'branch' | 'tag') =>
        getJson(
          `${BASE}/repos${repoAddress(props.of.repo)}/refs?kind=${kind}&q=${encodeURIComponent(words)}&limit=${SHOWN}`,
          { read: (json) => json as Names, signal },
        );
      const [branch, tag] = await Promise.all([ask('branch'), props.of.only ? NONE : ask('tag')]);
      return { branch, tag };
    },
  );
  const [looking, setLooking] = createSignal(false);

  // Whoever closes this, picks another one or goes elsewhere does not want the last one any more.
  let turn = 0;
  const forgo = () => void (turn += 1);
  onCleanup(forgo);
  useBeforeLeave(() => {
    forgo();
    setLooking(false);
  });

  /**
   * The same path if it exists there. The page is fetched either way. Until that is known this
   * stays open, so that nobody goes elsewhere below it and is taken away from there.
   */
  const go = async (to: string, picked: string) => {
    const { path, repo } = untrack(() => props.of);
    const { onClose } = props;
    forgo();
    const mine = turn;
    const [kind = '', ...rest] = picked.split('/');
    const name = rest.join('/');
    if (path) {
      setLooking(true);
      const isMissing = (await fetchPage(to)).error?.status === 404;
      if (mine !== turn) return;
      const top = `${repoAddress(repo)}/src/${kind}/${encodePath(name)}`;
      const isThere = isMissing && !(await fetchPage(top)).error;
      if (mine !== turn) return;
      if (isThere) {
        onClose();
        navigate(top);
        toast(t.notThere({ path, name }));
        return;
      }
    }
    onClose();
    navigate(to);
  };

  const choice = (kind: PointKind, name: string): Choice => {
    const isHere = props.of.point?.kind === kind && props.of.point.name === name;
    return {
      id: `${kind}/${name}`,
      to: props.of.to({ kind, name }),
      content: (
        <>
          <Icon name={isHere ? 'check' : ICONS[kind]} />
          <span class="picker-words">
            {kind === 'commit' ? t.commit({ id: name }) : name}
            {isHere ? <span class="sr"> {t.here}</span> : null}
          </span>
          {kind === 'branch' && name === props.of.repo.default_branch ? (
            <span class="label">{t.isDefault}</span>
          ) : null}
        </>
      ),
    };
  };
  const group = (kind: 'branch' | 'tag'): ChoiceGroup => {
    const { names, more } = search.found()?.[kind] ?? NONE;
    return {
      name: more ? TITLES[kind].first({ count: names.length }) : TITLES[kind].all,
      choices: names.map((name) => choice(kind, name)),
    };
  };
  const groups = createMemo(() => {
    const now = text().trim();
    if (props.of.only) return [group('branch')];
    const id = ID.test(now) ? [choice('commit', now.toLowerCase())] : [];
    return [group('branch'), group('tag'), { name: repository.commits, choices: id }];
  });

  return (
    <Dialog
      title={props.of.label ?? repository.switchRef}
      kind="top"
      onClose={() => props.onClose()}
    >
      <Picker
        label={props.of.label ?? repository.switchRef}
        placeholder={props.of.only ? t.branchPlaceholder : t.placeholder}
        text={text()}
        onText={setText}
        groups={groups()}
        busy={search.busy() || looking()}
        failed={search}
        none={<p>{props.of.only ? t.noBranch : t.none}</p>}
        onPick={(picked) => {
          if (picked.to) void go(picked.to, picked.id);
        }}
      />
    </Dialog>
  );
}
