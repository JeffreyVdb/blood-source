import { createMemo, createSignal, onSettled, untrack } from 'solid-js';
import * as names from '#texts/repository-switch';
import * as t from '#texts/one-merge';
import { getJson, inWords } from '../../api/client';
import type { Repo } from '../../api/shapes';
import { Dialog } from '../../design/Dialog';
import { FormError } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Picker } from '../../design/Picker';
import { createSearch } from '../../design/search';
import { toast } from '../../design/toast';
import { ours } from '../discussion/api';

const SHOWN = 30;

/** Chooses another branch to merge into. */
export function ChangeBase(props: {
  repo: Repo;
  base: string;
  act: (base: string) => Promise<unknown>;
  onClose: () => void;
}) {
  const [text, setText] = createSignal('');
  const [busy, setBusy] = createSignal(false);
  const [wrong, setWrong] = createSignal<string>();
  const search = createSearch(
    () => text().trim(),
    (words, signal) =>
      getJson(
        `${ours(props.repo)}/refs?kind=branch&q=${encodeURIComponent(words)}&limit=${SHOWN}`,
        { read: (json) => (json as { names: string[] }).names, signal },
      ),
  );
  let isGone = false;
  onSettled(() => () => void (isGone = true));
  const groups = createMemo(() => [
    {
      name: '',
      choices: (search.found() ?? [])
        .filter((name) => name !== props.base)
        .map((name) => ({
          id: name,
          content: (
            <>
              <Icon name="branch" />
              <span class="picker-words">{name}</span>
            </>
          ),
        })),
    },
  ]);
  const pick = async (base: string) => {
    if (busy()) return;
    const { act, onClose } = untrack(() => ({ ...props }));
    setBusy(true);
    setWrong(undefined);
    try {
      await act(base);
      if (!isGone) onClose();
      toast(t.baseChanged({ branch: base }));
    } catch (error) {
      setWrong(inWords(error));
    }
    setBusy(false);
  };
  return (
    <Dialog title={t.changeBase} onClose={() => props.onClose()}>
      <FormError text={wrong()} />
      <p>{t.changeBaseAbout({ branch: () => <code>{props.base}</code> })}</p>
      <Picker
        label={t.changeBase}
        placeholder={names.branchPlaceholder}
        text={text()}
        onText={setText}
        groups={groups()}
        busy={search.busy() || busy()}
        failed={search}
        none={<p>{names.noBranch}</p>}
        onPick={(choice) => void pick(choice.id)}
      />
    </Dialog>
  );
}
