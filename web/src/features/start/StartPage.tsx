import { Match, Show, Switch } from 'solid-js';
import type { ApiError } from '../../api/client';
import type { Status } from '../../api/status';
import { Page } from '../../app/Page';
import { Icon, State } from '../../design/Icon';
import { createStatus } from './create-status';
import './start.css';

export default function StartPage() {
  const { knowledge, ask } = createStatus();
  const trouble = () => Boolean(knowledge().error) || knowledge().status?.ready === false;
  let section: HTMLElement | undefined;
  let button: HTMLElement | undefined;

  const checkAgain = async () => {
    await ask();
    // The button is gone after a good answer. Don't let keyboard focus go with it, and don't take
    // it from where the person has moved on to.
    const at = document.activeElement;
    const lost = !at || at === document.body || at === button || !at.isConnected;
    if (!trouble() && lost) section?.focus({ preventScroll: true });
  };

  return (
    <Page title="This server">
      <p class="lead prose">
        It runs Blood Source, a Git forge you host yourself. This is an early version.
      </p>

      <div class="start">
        <section
          class="start-status"
          tabindex="-1"
          ref={(element) => (section = element)}
          aria-label="Status"
          aria-busy={knowledge().asking ? 'true' : 'false'}
        >
          <div role="status">
            <Show when={knowledge().error}>
              {(error) => (
                <div class="notice fail on-clot">
                  <Icon name="issue" />
                  <Problem error={error()} />
                </div>
              )}
            </Show>
            <Show when={knowledge().status?.ready === false}>
              <div class="notice wait">
                <Icon name="wait" />
                <div>
                  <p>
                    <strong>The server is not ready.</strong>
                  </p>
                  <p>
                    It is running, but it can't work yet. Its log says why. The log is in the output
                    of <code>blood-source</code>. If systemd runs it, <code>journalctl</code> shows
                    it.
                  </p>
                </div>
              </div>
            </Show>
            <Show when={!knowledge().error}>
              <Facts status={knowledge().status} />
            </Show>
          </div>
          <Show when={trouble()}>
            <button
              class="button"
              type="button"
              ref={(element) => (button = element)}
              aria-busy={knowledge().asking ? 'true' : 'false'}
              onClick={checkAgain}
            >
              <Show when={knowledge().asking}>
                <Icon name="wait" />
              </Show>
              {knowledge().asking ? 'Checking' : 'Check again'}
            </button>
          </Show>
        </section>

        <section class="sheet empty">
          <h2 class="headline">No repositories</h2>
          <p>This version can't hold any yet. That part is still being built.</p>
        </section>
      </div>
    </Page>
  );
}

function Problem(props: { error: ApiError }) {
  return (
    <Switch>
      <Match when={props.error.kind === 'unreachable'}>
        <div>
          <p>
            <strong>The server is not responding.</strong>
          </p>
          <p>
            Check your connection, and check that <code>blood-source</code> is running.
          </p>
        </div>
      </Match>
      <Match when={props.error.kind === 'status'}>
        <div>
          <p>
            <strong>The server answered with an error.</strong>
          </p>
          <p>
            HTTP {props.error.status}
            {props.error.message ? `: ${props.error.message}` : ''}
          </p>
        </div>
      </Match>
      <Match when={props.error.kind === 'format'}>
        <div>
          <p>
            <strong>Something else answered.</strong>
          </p>
          <p>
            The answer is not from Blood Source. If there is a proxy in front of the server, check
            where it sends <code>/api</code>.
          </p>
        </div>
      </Match>
    </Switch>
  );
}

function Facts(props: { status?: Status }) {
  return (
    <div class="sheet">
      <header>
        <h2 class="title">Status</h2>
        <Switch>
          <Match when={!props.status}>
            <State name="running" word="Checking" />
          </Match>
          <Match when={props.status?.ready}>
            <State name="passed" word="Ready" />
          </Match>
          <Match when={!props.status?.ready}>
            <State name="running" word="Not ready" />
          </Match>
        </Switch>
      </header>
      <dl class="facts">
        <div>
          <dt>Version</dt>
          <dd>{props.status?.version ?? '…'}</dd>
        </div>
        <div>
          <dt>Commit</dt>
          <dd>
            <Show when={props.status} fallback="…">
              {(status) => (
                <Show when={status().commit} fallback="Unknown">
                  <code title={status().commit}>{status().commit.slice(0, 10)}</code>
                </Show>
              )}
            </Show>
          </dd>
        </div>
        <div>
          <dt>Database version</dt>
          <dd class="num">{props.status ? (props.status.schema ?? 'Unavailable') : '…'}</dd>
        </div>
      </dl>
    </div>
  );
}
