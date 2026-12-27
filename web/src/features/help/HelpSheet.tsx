import { createMemo, For } from 'solid-js';
import { allActions, keyCaps, setSingleKeys, singleKeys, type Action } from '../../app/actions';
import { Dialog } from '../../design/Dialog';
import { Keys } from './Keys';

/** What the keyboard can do on this page. It is made from the actions, so it can't be outdated. */
export default function HelpSheet(props: { onClose: () => void }) {
  const groups = createMemo(() => {
    const all = new Map<string, Action[]>();
    for (const action of allActions()) {
      if (action.keys) all.set(action.group, [...(all.get(action.group) ?? []), action]);
    }
    return [...all];
  });

  return (
    <Dialog title="Keyboard shortcuts" onClose={() => props.onClose()}>
      <div class="help">
        <For each={groups()}>
          {([name, list]) => (
            <section>
              <h3>{name}</h3>
              <dl class="help-keys">
                <For each={list}>
                  {(action) => (
                    <div>
                      <dt>{action.words}</dt>
                      <dd>
                        <Keys caps={keyCaps(action.keys ?? '')} />
                      </dd>
                    </div>
                  )}
                </For>
              </dl>
            </section>
          )}
        </For>
      </div>
      <label class="check">
        <input
          type="checkbox"
          checked={singleKeys()}
          onChange={(event) => setSingleKeys(event.currentTarget.checked)}
        />
        Shortcuts with a single key
      </label>
      <p class="hint">
        Turn them off if you use speech input, or press keys by accident. Those with{' '}
        {keyCaps('mod+k')[0]} stay.
      </p>
    </Dialog>
  );
}
