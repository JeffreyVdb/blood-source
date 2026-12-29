import { createEffect, createSignal, Show } from 'solid-js';
import * as common from '#texts/common';
import * as t from '#texts/subscription';
import { ApiError, getJson, inWords, otherReader } from '../../api/client';
import type { Repo } from '../../api/shapes';
import { useSession } from '../../app/session';
import { change } from '../../api/page';
import { Icon } from '../../design/Icon';
import { forgejo } from '../discussion/api';
import { Fact } from '../discussion/Facts';
import { createAct } from '../settings/act';

/** Why, in the words of `reason` in docs/WEB.md. */
const WHY: Record<string, string> = {
  author: t.author,
  comment: t.comment,
  mention: t.mention,
  assign: t.assign,
  review_requested: t.reviewRequested,
  subscribed: t.subscribed,
  watching: t.watching,
  left: t.left,
  muted: t.muted,
};

interface Standing {
  subscribed: boolean;
  reason: string | null;
}

/** Whether whoever is signed in gets notifications of an issue or a merge request, why, and the way in and out. */
export function IssueNotices(props: {
  repo: Repo;
  number: number;
  /** The answer of the page. When it changes, somebody may have come in by it. */
  after: object;
}) {
  const { session } = useSession();
  const { run, busy, error } = createAct();
  const [standing, setStanding] = createSignal<Standing>();
  const [failed, setFailed] = createSignal<string>();
  /** Only what somebody changed here is read out, not what the page says by itself. */
  const [isTouched, setTouched] = createSignal(false);
  const me = () => session().person?.name;
  const at = () => `${forgejo(props.repo)}/issues/${props.number}/subscriptions`;
  const read = (path: string) =>
    getJson(`${path}/check`, { read: (json) => json as Standing, mine: true });

  const load = async (path: string) => {
    try {
      const now = await read(path);
      if (path !== at()) return;
      setStanding(now);
      setFailed(undefined);
    } catch (error) {
      if (!(error instanceof ApiError)) throw error;
      setFailed(inWords(error));
    }
  };
  createEffect(
    () => (me() ? { path: at(), after: props.after } : undefined),
    (now) => {
      if (now) void load(now.path);
    },
  );

  const set = (yes: boolean) => {
    setTouched(true);
    const [path, name] = [at(), encodeURIComponent(me()!)];
    return run('set', async () => {
      await change(yes ? 'PUT' : 'DELETE', `${path}/${name}`, undefined, { forget: [] });
      setStanding(await read(path));
    });
  };

  return (
    <Show when={!otherReader() && me()}>
      <dl class="issue-facts">
        <Fact name={t.title} shown busy={busy('set')} error={error()} chooser={null}>
          <div class="issue-notices" role={isTouched() ? 'status' : undefined}>
            <Show
              when={standing()}
              fallback={
                <Show when={failed()} fallback={<p class="muted late">{common.loading}</p>}>
                  <p>
                    {failed()}{' '}
                    <button class="as-link" type="button" onClick={() => void load(at())}>
                      {common.tryAgain}
                    </button>
                  </p>
                </Show>
              }
            >
              {(now) => <p>{WHY[now().reason ?? ''] ?? t.none}</p>}
            </Show>
          </div>
          {/* A repository that is muted lets nothing through, whatever one chooses here. */}
          <Show when={standing() && standing()!.reason !== 'muted'}>
            <button
              class="button quiet"
              type="button"
              aria-busy={busy('set') ? 'true' : 'false'}
              onClick={() => void set(!standing()!.subscribed)}
            >
              <Icon name="bell" />
              {standing()!.subscribed ? t.leave : t.subscribe}
            </button>
          </Show>
        </Fact>
      </dl>
    </Show>
  );
}
