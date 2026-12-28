import { For, Show } from 'solid-js';
import * as t from '#texts/releases';
import type { DeletedReleasesData } from '../../api/shapes-releases';
import { Answered } from '../../app/Answered';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { FormError } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Pages } from '../../design/Pages';
import { RowsShape } from '../../design/Shape';
import { Time } from '../../design/Time';
import { changeIn, ours } from '../discussion/api';
import { dayOf } from '../discussion/State';
import { createAct } from '../settings/act';
import { ActButton } from '../settings/parts';
import { releasesAddress } from './addresses';
import './releases.css';

/** `/{owner}/{repo}/releases/deleted`: what can still come back, for those who may write. */
export default function DeletedReleasesPage() {
  const page = usePage<DeletedReleasesData>();
  const { run, busy, error } = createAct();
  return (
    <Answered page={page()} waiting={<RowsShape title={t.deletedTitle} />}>
      {(data) => {
        const bringBack = ({ id, name }: DeletedReleasesData['items'][number]) => {
          const { repo } = data();
          return run(
            String(id),
            () => changeIn(repo, 'POST', `${ours(repo)}/releases/${id}/undelete`),
            t.isBack({ name }),
          );
        };
        return (
          <Page title={t.deletedTitle}>
            <p>
              <a href={releasesAddress(data().repo)}>{t.all}</a>
            </p>
            <p class="prose">{t.deletedAbout}</p>
            <FormError text={error()} />
            <Show
              when={data().items.length > 0}
              fallback={<p class="sheet panel">{t.noneDeleted}</p>}
            >
              <ul class="rows sheet entries">
                <For each={data().items} keyed={(release) => release.id}>
                  {(release) => (
                    <li>
                      <Icon name="tag" />
                      <div class="entry">
                        <p class="entry-name">
                          <strong dir="auto">{release().name}</strong>
                          <Show when={release().name !== release().tag}>
                            <bdi class="muted">{release().tag}</bdi>
                          </Show>
                          <Show when={release().draft}>
                            <span class="label">{t.draft}</span>
                          </Show>
                        </p>
                        <p class="entry-about">
                          {t.deletedAt({
                            time: () => <Time at={release().deleted_at} />,
                            day: dayOf(release().purge_after),
                          })}
                        </p>
                      </div>
                      <span class="end">
                        <ActButton
                          busy={busy(String(release().id))}
                          label={t.bringBackThis({ name: release().name })}
                          onClick={() => void bringBack(release())}
                        >
                          {t.bringBack}
                        </ActButton>
                      </span>
                    </li>
                  )}
                </For>
              </ul>
            </Show>
            <Pages
              page={data().number}
              more={data().number * data().size < data().total}
              label={t.pages}
            />
          </Page>
        );
      }}
    </Answered>
  );
}
