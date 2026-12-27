import { For, Show } from 'solid-js';
import type { ServerData, Trouble } from '../../api/shapes-settings';
import { repoAddress } from '../../app/addresses';
import { Icon, State } from '../../design/Icon';
import { Time } from '../../design/Time';
import { NotOffered, Part } from '../settings/parts';
import { sizeInWords } from '../../app/size';
import { counted } from '../settings/words';

const number = (value: number) => value.toLocaleString('en-GB');

export default function ServerSection(props: { data: ServerData }) {
  const status = () => props.data.status;
  const counts = () => props.data.counts;
  const cache = () => props.data.cache;
  const asked = () => cache().hits + cache().misses;
  return (
    <>
      <Part title="This program">
        <dl class="facts sheet">
          <div>
            <dt>State</dt>
            <dd>
              {/* The page itself came from the database, so without one there is no page. */}
              <Show
                when={status().ready}
                fallback={<State name="failed" word="The database takes no changes" />}
              >
                <State name="passed" word="Ready" />
              </Show>
            </dd>
          </div>
          <div>
            <dt>Version</dt>
            <dd>
              {status().version}
              <Show when={status().commit}>
                {' '}
                <code>{status().commit.slice(0, 10)}</code>
              </Show>
            </dd>
          </div>
          <div>
            <dt>Schema of the database</dt>
            <dd class="num">{status().schema}</dd>
          </div>
          <div>
            <dt>Public address</dt>
            <dd>{props.data.public_url ?? 'Not set: public_url in the settings of the server'}</dd>
          </div>
          <div>
            <dt>Identity provider</dt>
            <dd>{props.data.provider ?? 'None'}</dd>
          </div>
        </dl>
      </Part>
      <Part title="What is on it">
        <dl class="facts sheet">
          <div>
            <dt>People</dt>
            <dd class="num">{number(counts().people)}</dd>
          </div>
          <div>
            <dt>Agents</dt>
            <dd class="num">{number(counts().agents)}</dd>
          </div>
          <div>
            <dt>Disabled accounts</dt>
            <dd class="num">{number(counts().disabled)}</dd>
          </div>
          <div>
            <dt>Organisations</dt>
            <dd class="num">{number(counts().organisations)}</dd>
          </div>
          <div>
            <dt>Repositories</dt>
            <dd class="num">
              {number(counts().repositories)}, {sizeInWords(counts().bytes)}
            </dd>
          </div>
          <div>
            <dt>Deleted, can still be restored</dt>
            <dd class="num">{number(counts().deleted)}</dd>
          </div>
          <div>
            <dt>Database</dt>
            <dd class="num">{sizeInWords(counts().database_bytes)}</dd>
          </div>
        </dl>
      </Part>
      <Part
        title="Tidying up"
        about="Git packs the objects of each repository from time to time. If that fails, nothing is lost, but the repository grows and gets slower."
      >
        <Troubles
          troubles={props.data.maintenance}
          none="It worked for every repository the last time."
        />
      </Part>
      <Part
        title="Counting commits"
        about="Pushes are counted for the calendars of commits. A repository that can’t be counted is missing there."
      >
        <Troubles troubles={props.data.counting} none="Every repository could be counted." />
      </Part>
      <Part
        title="Cache of pages"
        about="What was worked out for a page and is kept in memory. A restart empties it."
      >
        <dl class="facts sheet">
          <div>
            <dt>In use</dt>
            <dd class="num">
              {sizeInWords(cache().bytes)} of {sizeInWords(cache().limit)}, for{' '}
              {counted(cache().entries, 'answer')}
            </dd>
          </div>
          <div>
            <dt>Found there</dt>
            <dd class="num">
              {asked() === 0
                ? 'Nothing was asked yet'
                : `${Math.round((100 * cache().hits) / asked())} % of ${number(asked())}`}
            </dd>
          </div>
          <div>
            <dt>Dropped to make room</dt>
            <dd class="num">{number(cache().dropped)}</dd>
          </div>
        </dl>
      </Part>
      <Part title="On the command line">
        <p class="prose">
          <code>blood-source doctor</code> also checks files, rights and settings, and{' '}
          <code>blood-source maintenance run</code> tidies up at once.
        </p>
        <NotOffered>Passwords of others can only be set there, never here.</NotOffered>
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
                  <Time at={trouble.at} />, {counted(trouble.failures, 'attempt')}
                </span>
              </div>
            </li>
          )}
        </For>
      </ul>
    </Show>
  );
}
