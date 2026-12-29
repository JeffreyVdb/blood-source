import { For, Show } from 'solid-js';
import * as t from '#texts/repository-settings';
import type { ActionsSettingsData } from '../../api/shapes-actions';
import { repoAddress } from '../../app/addresses';
import { FormError } from '../../design/Field';
import { nameOf } from '../discussion/AvatarRow';
import { Person } from '../discussion/Person';
import { changeRuns, ours } from '../actions/places';
import { createAct } from '../settings/act';
import { ActButton, NotOffered, Part } from '../settings/parts';
import { ArtifactStorage } from './ArtifactStorage';
import { partsAddress } from './api';

/** Whether machines do work here, and for whom without a question. */
export default function ActionsSection(props: { data: ActionsSettingsData }) {
  const repo = () => props.data.repo;
  const act = createAct();
  const distrust = (account: string, name: string) => {
    const here = repo();
    const path = `${ours(here)}/trusted/${encodeURIComponent(account)}`;
    return act.run(account, () => changeRuns(here, 'DELETE', path), t.isNotTrusted({ name }));
  };
  return (
    <>
      <Part title={t.useActions} about={t.useActionsAbout}>
        <p class="prose">
          {(props.data.on ? (repo().has.code ? t.actionsAreOn : t.actionsWait) : t.actionsAreOff)({
            link: (words) => <a href={partsAddress(repo())}>{words}</a>,
          })}
        </p>
        <Show when={repo().archived}>
          <NotOffered>{t.archivedParts}</NotOffered>
        </Show>
      </Part>
      <Show when={repo().has.actions && !repo().archived}>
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
      <Show when={!repo().archived}>
        <ArtifactStorage data={props.data} />
      </Show>
      <Part title={t.howLong} about={t.howLongAbout}>
        <ul class="link-list">
          <li>{t.logsStay({ count: props.data.log_days })}</li>
          <li>{t.artifactsStay({ count: props.data.artifact_days })}</li>
        </ul>
      </Part>
      <Show when={repo().has.actions}>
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
