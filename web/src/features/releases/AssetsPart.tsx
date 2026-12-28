import { createSignal, For, Show, untrack } from 'solid-js';
import * as t from '#texts/releases';
import * as fields from '#texts/fields';
import { change, forget as forgetPages } from '../../api/page';
import type { Asset, WriteReleaseData } from '../../api/shapes-releases';
import { repoAddress } from '../../app/addresses';
import { createForm } from '../../app/form';
import { sizeInWords } from '../../app/size';
import { Dialog } from '../../design/Dialog';
import { FormError, SendButton, TextField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { forgejo, ours } from '../discussion/api';
import { UploadList } from '../discussion/UploadList';
import { createUploads } from '../discussion/uploads';
import { WritingIcon } from '../discussion/WritingIcon';
import { createAct } from '../settings/act';
import { ActButton } from '../settings/parts';
import { assetAddress } from './addresses';

/** The files of a release that is there. Each change is made at once, apart from what the form above says. */
export function AssetsPart(props: { data: WriteReleaseData }) {
  const { repo, release } = untrack(() => props.data);
  const api = `${forgejo(repo)}/releases/${release.id}/assets`;
  const forget = [`${repoAddress(repo)}/releases`];
  const [renaming, setRenaming] = createSignal<Asset>();
  const [isOver, setOver] = createSignal(false);
  const { run, busy, error } = createAct();
  const uploads = createUploads({
    repo: () => repo,
    path: (file) => `${api}?name=${encodeURIComponent(file.name)}`,
    onDone: () => void refresh(),
  });
  let picker!: HTMLInputElement;
  const refresh = () => Promise.all(forget.map((below) => forgetPages(below)));
  const remove = (file: Asset) =>
    run(`-${file.id}`, () => change('DELETE', `${api}/${file.id}`, undefined, { forget }));
  const bringBack = (file: Asset) =>
    run(`+${file.id}`, () =>
      change('POST', `${ours(repo)}/releases/${release.id}/assets/${file.id}/undelete`, undefined, {
        forget,
      }),
    );
  const hasFiles = (event: DragEvent) => event.dataTransfer?.types.includes('Files') ?? false;

  return (
    <section class="release-assets" aria-labelledby="release-assets">
      <h2 class="title" id="release-assets" tabindex="-1">
        {t.files}
      </h2>
      <p class="prose muted">{t.filesAbout({ size: sizeInWords(props.data.file_most) })}</p>
      <FormError text={error()} />
      <Show when={props.data.assets.length + props.data.deleted_assets.length > 0}>
        <ul class="rows sheet asset-rows">
          <For each={props.data.assets} keyed={(file) => file.id}>
            {(file) => (
              <li>
                <WritingIcon name="attach" />
                <span class="asset-name">
                  <a
                    class="file-name"
                    href={assetAddress(repo, props.data.release.tag, file().name)}
                    rel="external"
                    download=""
                  >
                    <bdi>{file().name}</bdi>
                  </a>
                  <span class="muted small num">{sizeInWords(file().size)}</span>
                </span>
                <span class="end">
                  <button
                    class="as-link"
                    type="button"
                    aria-label={t.renameThis({ file: file().name })}
                    onClick={() => setRenaming(file())}
                  >
                    {t.rename}
                  </button>
                  <button
                    class="icon-button"
                    type="button"
                    aria-label={t.deleteFile({ file: file().name })}
                    title={t.deleteFile({ file: file().name })}
                    disabled={busy(`-${file().id}`)}
                    onClick={() => void remove(file())}
                  >
                    <Icon name="bin" />
                  </button>
                </span>
              </li>
            )}
          </For>
          <For each={props.data.deleted_assets} keyed={(file) => file.id}>
            {(file) => (
              <li>
                <Icon name="bin" />
                <span class="asset-name">
                  <span class="file-name muted">
                    <bdi>{file().name}</bdi>
                  </span>
                  <span class="muted small">{t.fileDeleted}</span>
                </span>
                <span class="end">
                  <ActButton
                    busy={busy(`+${file().id}`)}
                    label={t.bringBackThis({ name: file().name })}
                    onClick={() => void bringBack(file())}
                  >
                    {t.bringBack}
                  </ActButton>
                </span>
              </li>
            )}
          </For>
        </ul>
      </Show>
      <UploadList of={uploads} />
      <div
        class={['asset-drop', { over: isOver() }]}
        onDragOver={(event) => {
          if (!hasFiles(event)) return;
          event.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(event) => {
          if (!hasFiles(event)) return;
          event.preventDefault();
          setOver(false);
          uploads.add(event.dataTransfer?.files ?? []);
        }}
      >
        <input
          class="sr"
          type="file"
          multiple
          tabindex="-1"
          aria-hidden="true"
          ref={(element) => (picker = element)}
          onChange={() => {
            uploads.add(picker.files ?? []);
            picker.value = '';
          }}
        />
        <button class="button quiet" type="button" onClick={() => picker.click()}>
          <WritingIcon name="attach" />
          {t.addFiles}
        </button>
        <span class="muted small">{t.orDrop}</span>
      </div>
      <Show when={renaming()} keyed>
        {(file) => (
          <Rename
            file={file}
            save={(name) => change('PATCH', `${api}/${file.id}`, { name }, { forget })}
            onClose={() => setRenaming(undefined)}
          />
        )}
      </Show>
    </section>
  );
}

function Rename(props: {
  file: Asset;
  save: (name: string) => Promise<unknown>;
  onClose: () => void;
}) {
  const { busy, at, submit } = createForm<'file-name'>({
    check: (values) =>
      values['file-name'].trim() ? undefined : { at: 'file-name', text: fields.enterName },
    send: async (values) => {
      const { save, onClose } = untrack(() => ({ ...props }));
      await save(values['file-name'].trim());
      onClose();
    },
    explain: ({ code, message: text }) =>
      code === 'asset-exists' || code === 'bad-file-name' ? { at: 'file-name', text } : undefined,
  });
  return (
    <Dialog title={t.renameThis({ file: props.file.name })} onClose={() => props.onClose()}>
      <form class="form" onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <TextField
          name="file-name"
          label={fields.name}
          exact
          value={props.file.name}
          error={at('file-name')}
        />
        <div class="choices">
          <SendButton busy={busy()}>{t.rename}</SendButton>
          <button class="button quiet" type="button" onClick={() => props.onClose()}>
            {fields.cancel}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
