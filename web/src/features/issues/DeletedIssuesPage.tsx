import { For, Show } from 'solid-js';
import * as t from '#texts/issues';
import type { Repo } from '../../api/shapes';
import type { DeletedIssuesData } from '../../api/shapes-issues';
import { repoAddress } from '../../app/addresses';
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
import './issues.css';

/** `/{owner}/{repo}/issues/deleted`: what can still come back. For administrators. */
export default function DeletedIssuesPage() {
  const page = usePage<DeletedIssuesData>();
  const { run, busy, error } = createAct();
  const bringBack = (repo: Repo, { number, title }: DeletedIssuesData['items'][number]) =>
    run(
      String(number),
      () => changeIn(repo, 'POST', `${ours(repo)}/issues/${number}/undelete`),
      t.isBack({ title }),
    );
  return (
    <Answered page={page()} waiting={<RowsShape title={t.deletedTitle} />}>
      {(data) => {
        const home = () => `${repoAddress(data().repo)}/issues`;
        return (
          <Page title={t.deletedTitle}>
            <p>
              <a class="way-back" href={home()}>
                {t.backToIssues}
              </a>
            </p>
            <p class="prose">{t.deletedAbout}</p>
            <FormError text={error()} />
            <Show
              when={data().items.length > 0}
              fallback={<p class="sheet panel">{t.noneDeleted}</p>}
            >
              <ul class="rows sheet entries">
                <For each={data().items} keyed={(issue) => issue.number}>
                  {(issue) => (
                    <li>
                      <Icon name="bin" />
                      <div class="entry">
                        <p class="entry-name">
                          <strong dir="auto">{issue().title}</strong>
                          <span class="muted num">#{issue().number}</span>
                        </p>
                        <p class="entry-about">
                          {t.deletedAt({
                            time: () => <Time at={issue().deleted_at} />,
                            day: dayOf(issue().purge_after),
                          })}
                        </p>
                      </div>
                      <span class="end">
                        <ActButton
                          busy={busy(String(issue().number))}
                          label={t.bringBackThis({ title: issue().title })}
                          onClick={() => void bringBack(data().repo, issue())}
                        >
                          {t.bringBack}
                        </ActButton>
                      </span>
                    </li>
                  )}
                </For>
              </ul>
            </Show>
            <Pages page={data().number} more={data().more} label={t.pages} />
          </Page>
        );
      }}
    </Answered>
  );
}
