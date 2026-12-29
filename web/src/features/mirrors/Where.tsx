import { Show } from 'solid-js';
import * as t from '#texts/mirrors';
import type { Mirror } from '../../api/shapes-mirrors';
import { PasswordField, TextField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { isSameAddress, isUnencrypted, waysIn, type Field } from './place';
import './mirrors.css';

/**
 * The address of the other repository and how to sign in there. The address decides which way that is,
 * so nobody has to choose it a second time.
 */
export function Where(props: {
  /** What is in the field of the address now. */
  address: string;
  at: (field: Field) => string | undefined;
  /** What is saved, when it is changed. */
  mirror?: Mirror;
  label: string;
}) {
  const way = () => waysIn(props.address);
  const hasMoved = () =>
    props.mirror !== undefined && !isSameAddress(props.address, props.mirror.address);
  const isKept = () => props.mirror?.has_secret === true && !hasMoved();
  return (
    <>
      <TextField
        name="mirror-address"
        label={props.label}
        hint={t.addressHint}
        placeholder="https://"
        exact
        value={props.mirror?.address}
        error={props.at('mirror-address')}
      />
      <Show when={way() !== 'key'}>
        <TextField
          name="mirror-login"
          label={t.login}
          hint={t.loginHint}
          exact
          value={props.mirror?.login}
          error={props.at('mirror-login')}
        />
        <div class="mirror-secret">
          <PasswordField
            name="mirror-secret"
            label={t.secret}
            hint={isKept() ? t.secretKept : t.secretHint}
            autocomplete="off"
            show={t.showSecret}
            error={props.at('mirror-secret')}
          />
          <Show when={isKept()}>
            <label class="check">
              <input type="checkbox" name="mirror-secret-drop" />
              {t.dropSecret}
            </label>
          </Show>
        </div>
      </Show>
      <div role="status">
        <Show when={way() === 'key' && !(props.mirror?.public_key && !hasMoved())}>
          <p class="notice">
            <Icon name="key" />
            <span>{props.mirror?.public_key ? t.keyGoesAlong : t.keyIsMade}</span>
          </p>
        </Show>
      </div>
      <div role="status">
        <Show when={isUnencrypted(props.address)}>
          <p class="notice wait">
            <Icon name="issue" />
            <span>{t.unencrypted}</span>
          </p>
        </Show>
      </div>
      <div role="status">
        <Show when={hasMoved()}>
          <p class="notice wait">
            <Icon name="issue" />
            <span>{props.mirror?.has_secret && way() !== 'key' ? t.movedWithSecret : t.moved}</span>
          </p>
        </Show>
      </div>
    </>
  );
}
