import { createSignal, For, Show, untrack } from 'solid-js';
import * as t from '#texts/discussion';
import { inWords } from '../../api/client';
import type { Attached } from '../../api/shapes-issues';
import { sizeInWords } from '../../app/size';
import { Icon } from '../../design/Icon';
import { changeIn, forgejoOf, ours, type TextPlace } from './api';
import { WritingIcon } from './WritingIcon';

const isPicture = (file: Attached) => file.format !== null;

/**
 * Files that belong to a text without being in it, as programs attach them. One that somebody
 * deletes stays here until the page is left, with the way to bring it back.
 */
export function AttachedFiles(props: { place: TextPlace; files: Attached[]; mayDelete: boolean }) {
  const [gone, setGone] = createSignal<readonly Attached[]>([]);
  const [busy, setBusy] = createSignal<number>();
  const [wrong, setWrong] = createSignal<string>();
  const isGone = (file: Attached) => gone().some(({ id }) => id === file.id);
  const all = () =>
    [...props.files.filter((file) => file.listed && !isGone(file)), ...gone()].sort(
      (a, b) => a.id - b.id,
    );

  const act = async (
    file: Attached,
    work: (place: TextPlace) => Promise<unknown>,
    after: () => void,
  ) => {
    if (busy() !== undefined) return;
    const place = untrack(() => props.place);
    setBusy(file.id);
    setWrong(undefined);
    try {
      await work(place);
      after();
    } catch (error) {
      setWrong(inWords(error));
    }
    setBusy(undefined);
  };
  const remove = (file: Attached) =>
    act(
      file,
      (place) => changeIn(place.repo, 'DELETE', `${forgejoOf(place)}/assets/${file.id}`),
      () => setGone((all) => [...all, file]),
    );
  const bringBack = (file: Attached) =>
    act(
      file,
      (place) =>
        changeIn(place.repo, 'POST', `${ours(place.repo)}/attachments/${file.uuid}/undelete`),
      () => setGone((all) => all.filter(({ id }) => id !== file.id)),
    );

  return (
    <Show when={all().length > 0}>
      <section class="attached" aria-label={t.attachedFiles}>
        <ul>
          <For each={all()} keyed={(file) => file.id}>
            {(file) => (
              <li>
                <Show
                  when={isPicture(file()) && !isGone(file())}
                  fallback={
                    <span class="attached-sign">
                      <WritingIcon name="attach" />
                    </span>
                  }
                >
                  <img
                    class="attached-sign"
                    src={`/attachments/${file().uuid}?preview=320`}
                    alt=""
                    loading="lazy"
                    decoding="async"
                  />
                </Show>
                <span class="upload-name">
                  <Show when={!isGone(file())} fallback={<bdi>{file().name}</bdi>}>
                    <a href={`/attachments/${file().uuid}`} rel="external">
                      <bdi>{file().name}</bdi>
                    </a>
                  </Show>{' '}
                  <span class="muted small">
                    {isGone(file()) ? t.fileDeleted : sizeInWords(file().size)}
                  </span>
                </span>
                <Show when={props.mayDelete}>
                  <Show
                    when={isGone(file())}
                    fallback={
                      <button
                        class="icon-button"
                        type="button"
                        aria-label={t.deleteFile({ file: file().name })}
                        title={t.deleteFile({ file: file().name })}
                        disabled={busy() === file().id}
                        onClick={() => void remove(file())}
                      >
                        <Icon name="bin" />
                      </button>
                    }
                  >
                    <button
                      class="as-link"
                      type="button"
                      disabled={busy() === file().id}
                      onClick={() => void bringBack(file())}
                    >
                      {t.bringFileBack}
                    </button>
                  </Show>
                </Show>
              </li>
            )}
          </For>
        </ul>
        <Show when={wrong()}>
          {(words) => (
            <p class="error" role="alert">
              <Icon name="issue" />
              {words()}
            </p>
          )}
        </Show>
      </section>
    </Show>
  );
}

/** What is known of the pictures in a text, so that they have their place before they come. */
export const picturesOf = (files: Attached[]) =>
  files.flatMap(({ uuid, width, height }) =>
    width && height ? [{ src: `/attachments/${uuid}`, width, height }] : [],
  );
