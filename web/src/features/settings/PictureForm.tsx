import type { JSX } from '@solidjs/web';
import { Show } from 'solid-js';
import * as t from '#texts/settings';
import { change } from '../../api/page';
import { ApiError } from '../../api/client';
import { FormError } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { createAct } from './act';

/** As the server has it. A larger file is not worth sending. */
const MOST = 10_000_000;

/** The picture of an account or a repository, with buttons for another one and for none. Both act at once. */
export function PictureForm(props: {
  /** The picture as it is now. */
  children: JSX.Element;
  has: boolean;
  /** The address of the account or repository in the API of Forgejo. */
  api: string;
  /** What to load again when it has changed. */
  changed: () => Promise<unknown>;
  forget: string[];
}) {
  const { run, error, busy } = createAct();
  let chooser!: HTMLInputElement;

  /** Changes it with `act`, and shows what is there then. */
  const doing = (key: string, act: (address: string) => Promise<unknown>, done: string) => {
    const address = `${props.api}/avatar`;
    const { changed } = props;
    return run(key, () => act(address).then(changed), done);
  };
  const send = (file: File) => {
    const { forget } = props;
    return doing(
      'send',
      async (address) => {
        if (file.size > MOST) throw new ApiError('status', t.pictureTooLarge, 413);
        const image = await base64Of(file);
        await change('POST', address, { image }, { forget, timeout: 120_000 });
      },
      t.pictureSaved,
    );
  };
  const remove = () => {
    const { forget } = props;
    return doing(
      'remove',
      (address) => change('DELETE', address, undefined, { forget }),
      t.pictureRemoved,
    );
  };
  return (
    <div class="picture-form">
      {props.children}
      <div class="form">
        <FormError text={error()} />
        <div class="buttons">
          <button
            class="button quiet"
            type="button"
            aria-busy={busy('send') ? 'true' : 'false'}
            onClick={() => chooser.click()}
          >
            <Show when={busy('send')}>
              <Icon name="wait" />
            </Show>
            {t.choosePicture}
          </button>
          <Show when={props.has}>
            <button
              class="button quiet"
              type="button"
              aria-busy={busy('remove') ? 'true' : 'false'}
              onClick={remove}
            >
              {t.removePicture}
            </button>
          </Show>
        </div>
        <p class="hint">{t.pictureHint}</p>
      </div>
      <input
        ref={(element) => (chooser = element)}
        type="file"
        accept="image/png,image/jpeg,image/gif,image/webp"
        hidden
        aria-label={t.choosePicture}
        onChange={() => {
          const file = chooser.files?.[0];
          // So that the same one can be chosen again.
          chooser.value = '';
          if (file) void send(file);
        }}
      />
    </div>
  );
}

const base64Of = (file: File) =>
  new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).replace(/^[^,]*,/, ''));
    reader.onerror = () => reject(reader.error ?? new Error('no file'));
    reader.readAsDataURL(file);
  });
