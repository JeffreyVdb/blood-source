import { createEffect, createMemo, createSignal } from 'solid-js';
import * as common from '#texts/common';
import * as browse from '#texts/browse';
import * as t from '#texts/keys';
import { getJson } from '../../api/client';
import { BASE } from '../../api/page';
import { allActions, keyCaps, type Action } from '../../app/actions';
import { repoAddress } from '../../app/addresses';
import { Dialog } from '../../design/Dialog';
import { Icon } from '../../design/Icon';
import { Picker, type Choice, type ChoiceGroup } from '../../design/Picker';
import { Keys } from '../help/Keys';

interface Found {
  owner: string;
  name: string;
  description: string;
  private: boolean;
}

/** Between two letters of somebody who types, so that not each of them is a question. */
const TYPING_MS = 70;

/** Search and go to: repositories by name, the pages of this one, and everything one can do. */
export default function Palette(props: { onClose: () => void; perform: (action: Action) => void }) {
  const [text, setText] = createSignal('');
  const { found, busy } = createSearch(() => text().trim());
  const actions = createMemo(allActions);

  const groups = createMemo<ChoiceGroup[]>(() => {
    const words = text().trim().toLowerCase().split(/\s+/);
    const fits = (action: Action) => {
      return !action.unlisted && words.every((word) => action.words.toLowerCase().includes(word));
    };
    const byName = new Map<string, Action[]>();
    for (const action of actions().filter(fits)) {
      byName.set(action.group, [...(byName.get(action.group) ?? []), action]);
    }
    const own = [...byName].map(([name, list]) => ({ name, choices: list.map(choiceOf) }));
    const repositories = { name: t.repositories, choices: found().map(repositoryChoice) };
    // Nothing typed yet: what one can do here comes first. A name is more likely a repository.
    return text().trim() ? [repositories, ...own] : [...own, repositories];
  });

  const pick = (choice: Choice) => {
    props.onClose();
    props.perform({ words: '', group: '', to: choice.to, run: choice.run });
  };

  return (
    <Dialog title={common.search} kind="top" onClose={() => props.onClose()}>
      <Picker
        label={common.search}
        placeholder={t.placeholder}
        text={text()}
        onText={setText}
        groups={groups()}
        onPick={pick}
        busy={busy()}
        none={<p>{t.none({ words: () => <strong class="address">{text().trim()}</strong> })}</p>}
      />
    </Dialog>
  );
}

const choiceOf = (action: Action): Choice => ({
  id: `${action.group}/${action.words}`,
  to: action.to,
  run: action.run,
  content: (
    <>
      <Icon name={action.icon ?? 'arrow'} />
      <span class="picker-words">{action.words}</span>
      {action.keys ? <Keys caps={keyCaps(action.keys)} /> : null}
    </>
  ),
});

const repositoryChoice = (found: Found): Choice => ({
  id: `repository/${found.owner}/${found.name}`,
  to: repoAddress(found),
  content: (
    <>
      <Icon name={found.private ? 'lock' : 'repo'} />
      <span class="picker-words">
        {found.owner}/<strong>{found.name}</strong>
        {found.private ? <span class="sr"> {browse.aloudPrivate}</span> : null}
      </span>
      <span class="picker-more">{found.description}</span>
    </>
  ),
});

/** Asks the server for repositories as somebody types. An old answer never replaces a newer one. */
function createSearch(text: () => string) {
  const [found, setFound] = createSignal<Found[]>([]);
  const [busy, setBusy] = createSignal(true);
  let isFirst = true;
  createEffect(text, (now) => {
    const left = new AbortController();
    const ask = async () => {
      setBusy(true);
      try {
        const repositories = await getJson(
          `${BASE}/find/repositories?q=${encodeURIComponent(now)}`,
          {
            read: (json) => (json as { repositories: Found[] }).repositories,
            signal: left.signal,
          },
        );
        setFound(repositories);
      } catch {
        // Without an answer the palette still has everything else.
        if (!left.signal.aborted) setFound([]);
      }
      if (!left.signal.aborted) setBusy(false);
    };
    const timer = setTimeout(ask, isFirst ? 0 : TYPING_MS);
    isFirst = false;
    return () => {
      clearTimeout(timer);
      left.abort();
    };
  });
  return { found, busy };
}
