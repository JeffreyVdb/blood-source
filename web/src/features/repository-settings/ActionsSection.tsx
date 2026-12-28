import { For, Show } from 'solid-js';
import * as t from '#texts/repository-settings';
import * as settings from '#texts/settings';
import type { ActionsSettingsData } from '../../api/shapes-actions';
import { repoAddress } from '../../app/addresses';
import { FormError, SendButton } from '../../design/Field';
import { nameOf } from '../discussion/AvatarRow';
import { Person } from '../discussion/Person';
import { changeRuns, ours } from '../actions/places';
import { createAct } from '../settings/act';
import { createSettingsForm } from '../settings/form';
import { ActButton, NotOffered, Part } from '../settings/parts';
import { changeRepo } from './api';

/** Whether machines do work here, and for whom without a question. */
export default function ActionsSection(props: { data: ActionsSettingsData }) {
  const repo = () => props.data.repo;
  const act = createAct();
  const { busy, at, submit, keep } = createSettingsForm<'actions'>({
    send: (values) => changeRepo(repo(), { has_actions: values.actions === 'on' }),
    saved: t.savedParts,
  });
  const distrust = (account: string, name: string) => {
    const here = repo();
    const path = `${ours(here)}/trusted/${encodeURIComponent(account)}`;
    return act.run(account, () => changeRuns(here, 'DELETE', path), t.isNotTrusted({ name }));
  };
  return (
    <>
      <Part title={t.useActions} about={t.useActionsAbout}>
        <Show when={!repo().archived} fallback={<NotOffered>{t.archivedParts}</NotOffered>}>
          <form class="form" ref={keep} onSubmit={submit} novalidate>
            <FormError text={at('form')} />
            <label class="choice">
              <input type="checkbox" name="actions" checked={props.data.on} />
              <span>
                <strong>{t.actions}</strong>
                <span class="hint">{t.actionsHint}</span>
              </span>
            </label>
            <SendButton busy={busy()}>{settings.save}</SendButton>
          </form>
        </Show>
      </Part>
      <Show when={props.data.on && !repo().archived}>
        <Part title={t.trusted} about={t.trustedAbout}>
          <FormError text={act.error()} />
          <Show
            when={props.data.trusted.length > 0}
            fallback={<p class="muted">{t.nobodyTrusted}</p>}
          >
            <ul class="sheet rows things">
              <For each={props.data.trusted} keyed={(one) => one.account ?? one.name}>
                {(one) => (
                  <li>
                    <span class="thing">
                      <span class="thing-name">
                        <Person of={one()} />
                      </span>
                    </span>
                    <ActButton
                      busy={act.busy(one().account ?? '')}
                      label={t.distrustOne({ name: nameOf(one()) })}
                      onClick={() => void distrust(one().account ?? '', nameOf(one()))}
                    >
                      {t.distrust}
                    </ActButton>
                  </li>
                )}
              </For>
            </ul>
          </Show>
        </Part>
      </Show>
      <Part title={t.howLong} about={t.howLongAbout}>
        <ul class="link-list">
          <li>{t.logsStay({ count: props.data.log_days })}</li>
          <li>{t.artifactsStay({ count: props.data.artifact_days })}</li>
        </ul>
      </Part>
      <Show when={props.data.on}>
        <Part title={t.actionsMore}>
          <ul class="link-list">
            <li>
              <a href={`${repoAddress(repo())}/actions`}>{t.toRuns}</a>
            </li>
            <li>
              <a href={`${repoAddress(repo())}/actions/workflows`}>{t.toWorkflows}</a>
            </li>
          </ul>
        </Part>
      </Show>
    </>
  );
}
