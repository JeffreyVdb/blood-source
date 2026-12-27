import { createSignal, For, onSettled, Show } from 'solid-js';
import * as common from '#texts/common';
import * as t from '#texts/discussion';
import { inWords } from '../../api/client';
import { Dialog } from '../../design/Dialog';
import { FormError } from '../../design/Field';
import { Time } from '../../design/Time';
import { getRevisions, getText, type Revision, type Saved, type TextPlace } from './api';
import { Differences } from './Differences';

/** Every change of a text, with what it changed. Loaded when somebody asks for it. */
export default function Versions(props: { place: TextPlace; onClose: () => void }) {
  const [all, setAll] = createSignal<{ revisions: Revision[]; now: Saved }>();
  const [wrong, setWrong] = createSignal<string>();
  const [at, setAt] = createSignal(0);
  onSettled(() => {
    Promise.all([getRevisions(props.place), getText(props.place)]).then(
      ([revisions, now]) => setAll({ revisions, now }),
      (error: unknown) => setWrong(inWords(error)),
    );
  });
  /** A revision is the text before the change. After it came the one that was replaced next. */
  const change = () => {
    const known = all();
    const before = known?.revisions[at()];
    if (!known || !before) return undefined;
    return { before, after: at() === 0 ? known.now : known.revisions[at() - 1]! };
  };
  return (
    <Dialog title={t.changesOfText} kind={undefined} onClose={() => props.onClose()}>
      <FormError text={wrong()} />
      <Show
        when={all()}
        fallback={
          <Show when={!wrong()}>
            <p class="muted late">{common.loading}</p>
          </Show>
        }
      >
        {(known) => (
          <div class="versions">
            <ul class="versions-list" aria-label={t.changes}>
              <For each={known().revisions} keyed={(revision) => revision.id}>
                {(revision, place) => (
                  <li>
                    <button
                      type="button"
                      aria-pressed={place() === at() ? 'true' : 'false'}
                      onClick={() => setAt(place())}
                    >
                      {t.changedBy({
                        person: () => (
                          <strong dir="auto">
                            {revision().edited_by.full_name || revision().edited_by.login}
                          </strong>
                        ),
                        time: () => <Time at={revision().edited_at} />,
                      })}
                    </button>
                  </li>
                )}
              </For>
            </ul>
            <Show when={change()} fallback={<p class="muted">{t.noChanges}</p>}>
              {(change) => (
                <>
                  <Show when={change().before.title !== change().after.title}>
                    <Differences
                      before={change().before.title}
                      after={change().after.title}
                      label={t.changesOfTitle}
                    />
                  </Show>
                  <Show
                    when={
                      change().before.title === change().after.title ||
                      change().before.body !== change().after.body
                    }
                  >
                    <Differences
                      before={change().before.body}
                      after={change().after.body}
                      label={t.changesOfText}
                    />
                  </Show>
                </>
              )}
            </Show>
          </div>
        )}
      </Show>
    </Dialog>
  );
}
