import { For, Show } from 'solid-js';
import * as t from '#texts/administration';
import * as settings from '#texts/settings';
import { number } from '../../app/language';
import type { ServerData, Trouble } from '../../api/shapes-settings';
import { repoAddress } from '../../app/addresses';
import { Icon, State } from '../../design/Icon';
import { Time } from '../../design/Time';
import { NotOffered, Part } from '../settings/parts';
import { sizeInWords } from '../../app/size';

const DOCTOR = 'blood-source doctor';
const MAINTENANCE = 'blood-source maintenance run';

export default function ServerSection(props: { data: ServerData }) {
  const status = () => props.data.status;
  const counts = () => props.data.counts;
  const cache = () => props.data.cache;
  const asked = () => cache().hits + cache().misses;
  return (
    <>
      <Part title={t.program}>
        <dl class="facts sheet">
          <div>
            <dt>{t.state}</dt>
            <dd>
              {/* The page itself came from the database, so without one there is no page. */}
              <Show when={status().ready} fallback={<State name="failed" word={t.stateFailed} />}>
                <State name="passed" word={t.stateReady} />
              </Show>
            </dd>
          </div>
          <div>
            <dt>{t.version}</dt>
            <dd>
              {status().version}
              <Show when={status().commit}>
                {' '}
                <code>{status().commit.slice(0, 10)}</code>
              </Show>
            </dd>
          </div>
          <div>
            <dt>{t.schema}</dt>
            <dd class="num">{status().schema}</dd>
          </div>
          <div>
            <dt>{t.publicAddress}</dt>
            <dd>{props.data.public_url ?? t.noPublicAddress}</dd>
          </div>
          <div>
            <dt>{settings.identityProvider}</dt>
            <dd>{props.data.provider ?? t.noProvider}</dd>
          </div>
        </dl>
      </Part>
      <Part title={t.contents}>
        <dl class="facts sheet">
          <div>
            <dt>{t.countPeople}</dt>
            <dd class="num">{number(counts().people)}</dd>
          </div>
          <div>
            <dt>{settings.agents}</dt>
            <dd class="num">{number(counts().agents)}</dd>
          </div>
          <div>
            <dt>{t.countDisabled}</dt>
            <dd class="num">{number(counts().disabled)}</dd>
          </div>
          <div>
            <dt>{t.countOrganisations}</dt>
            <dd class="num">{number(counts().organisations)}</dd>
          </div>
          <div>
            <dt>{t.repositories}</dt>
            <dd class="num">
              {t.repositoriesAndSize({
                number: counts().repositories,
                size: sizeInWords(counts().bytes),
              })}
            </dd>
          </div>
          <div>
            <dt>{t.countRestorable}</dt>
            <dd class="num">{number(counts().deleted)}</dd>
          </div>
          <div>
            <dt>{t.database}</dt>
            <dd class="num">{sizeInWords(counts().database_bytes)}</dd>
          </div>
        </dl>
      </Part>
      <Part title={t.tidying} about={t.tidyingAbout}>
        <Troubles troubles={props.data.maintenance} none={t.tidyingFine} />
      </Part>
      <Part title={t.counting} about={t.countingAbout}>
        <Troubles troubles={props.data.counting} none={t.countingFine} />
      </Part>
      <Part title={t.cache} about={t.cacheAbout}>
        <dl class="facts sheet">
          <div>
            <dt>{t.cacheUsed}</dt>
            <dd class="num">
              {t.cacheUsedOf({
                size: sizeInWords(cache().bytes),
                limit: sizeInWords(cache().limit),
                count: cache().entries,
              })}
            </dd>
          </div>
          <div>
            <dt>{t.cacheFound}</dt>
            <dd class="num">
              {asked() === 0
                ? t.cacheNotAsked
                : t.cacheFoundOf({
                    percent: Math.round((100 * cache().hits) / asked()),
                    number: asked(),
                  })}
            </dd>
          </div>
          <div>
            <dt>{t.cacheDropped}</dt>
            <dd class="num">{number(cache().dropped)}</dd>
          </div>
        </dl>
      </Part>
      <Part title={t.commandLine}>
        <p class="prose">
          {t.commands({
            doctor: () => <code>{DOCTOR}</code>,
            maintenance: () => <code>{MAINTENANCE}</code>,
          })}
        </p>
        <NotOffered>{t.passwordsThere}</NotOffered>
      </Part>
    </>
  );
}

function Troubles(props: { troubles: Trouble[]; none: string }) {
  return (
    <Show
      when={props.troubles.length > 0}
      fallback={
        <p class="email-state">
          <Icon name="check" />
          {props.none}
        </p>
      }
    >
      <ul class="sheet rows things">
        <For each={props.troubles}>
          {(trouble) => (
            <li>
              <Icon name="issue" />
              <div class="thing">
                <span class="thing-name">
                  <a href={repoAddress(trouble)}>
                    {trouble.owner}/{trouble.name}
                  </a>
                </span>
                <span>{trouble.reason}</span>
                <span class="muted">
                  {t.attempts({ time: () => <Time at={trouble.at} />, count: trouble.failures })}
                </span>
              </div>
            </li>
          )}
        </For>
      </ul>
    </Show>
  );
}
