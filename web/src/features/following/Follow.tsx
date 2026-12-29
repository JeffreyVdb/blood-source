import { useLocation } from '@solidjs/router';
import { createEffect, createMemo, createSignal, For, Match, Show, Switch } from 'solid-js';
import * as common from '#texts/common';
import * as t from '#texts/following';
import { getJson, otherReader } from '../../api/client';
import { BASE, change } from '../../api/page';
import type { Repo } from '../../api/shapes';
import { accountAddress, repoAddress } from '../../app/addresses';
import { number } from '../../app/language';
import { useSession } from '../../app/session';
import { FormError } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { createAct } from '../settings/act';
import './following.css';

type Watch = 'all' | 'participating' | 'none';
/** What the server says. A stranger gets the numbers only. */
interface State {
  stars: number;
  watchers: number;
  starred?: boolean;
  watch?: Watch;
}

const CHOICES: { watch: Watch; words: string; about: string }[] = [
  { watch: 'all', words: t.all, about: t.allAbout },
  { watch: 'participating', words: t.participating, about: t.participatingAbout },
  { watch: 'none', words: t.none, about: t.noneAbout },
];
const WATCH: Record<Watch, { words: string; now: string; look: string }> = {
  all: { words: t.watching, now: t.watchingNow, look: 'button quiet all' },
  participating: { words: t.watch, now: t.watchNow, look: 'button quiet' },
  none: { words: t.muted, now: t.mutedNow, look: 'button quiet none' },
};

const readState = (json: unknown) => json as State;
const readCounts = (json: unknown): State => {
  const { stars_count, watchers_count } = json as Record<string, number>;
  return { stars: stars_count ?? 0, watchers: watchers_count ?? 0 };
};

/**
 * A star for a repository, and how much one wants to hear of it, each with how many people chose it. It
 * asks for itself: the page of a repository is kept for everybody, and this belongs to whoever looks.
 */
export default function Follow(props: { repo: Repo }) {
  const { session } = useSession();
  const { run, busy, error } = createAct();
  const [state, setState] = createSignal<State>();
  const [failed, setFailed] = createSignal(false);
  const [said, setSaid] = createSignal('');
  const name = () => `${props.repo.owner}/${props.repo.name}`;
  const at = () => repoAddress(props.repo);
  const me = () => session().person?.name;
  const mine = () => `${BASE}/repos${at()}/following`;
  let last = 0;

  const load = async (path: string, isMine: boolean) => {
    const now = (last += 1);
    setFailed(false);
    try {
      const next = await getJson(path, { read: isMine ? readState : readCounts, mine: isMine });
      if (now === last) setState(next);
    } catch {
      if (now === last) setFailed(true);
    }
  };
  /** Strangers already have counts from the page answer; signed-in visitors fetch their own state. */
  const hasCounts = () => props.repo.stars !== undefined && props.repo.watchers !== undefined;
  const shownState = createMemo<State | undefined>(() => {
    const loaded = state();
    if (loaded) return loaded;
    if (!me() && hasCounts()) {
      return { stars: props.repo.stars!, watchers: props.repo.watchers! };
    }
    return undefined;
  });
  /** The page keeps this when it goes from one repository to the next. */
  const wanted = createMemo(() => ({
    id: props.repo.id,
    path: me()
      ? mine()
      : session().state === 'nobody' && !hasCounts()
        ? `/api/v1/repos${at()}`
        : undefined,
    isMine: me() !== undefined,
  }));
  let shown: number | undefined;
  createEffect(wanted, ({ id, path, isMine }, before) => {
    if (shown !== id) setState(undefined);
    shown = id;
    if (path === undefined || (before?.path === path && before.id === id)) return;
    void load(path, isMine);
  });

  const choose = (key: 'star' | 'watch', what: { starred?: boolean; watch?: Watch }) => {
    const [path, person, repository] = [mine(), me()!, name()];
    const forget = [`${at()}/stars`, `${at()}/watchers`, accountAddress(person)];
    setSaid('');
    return run(key, async () => {
      setState(await change('PUT', path, what, { read: readState, forget }));
      const { starred } = what;
      if (starred !== undefined) setSaid((starred ? t.nowStarred : t.nowUnstarred)({ repository }));
      else setSaid(WATCH[what.watch!].now);
    });
  };

  return (
    <Show when={!otherReader()}>
      <Switch>
        <Match when={shownState()}>
          {(state) => (
            <>
              <div class="follow-pair">
                <Show
                  when={state().watch}
                  fallback={<SignIn icon="star" words={t.star} label={t.signInToStar} />}
                >
                  <button
                    class={['button quiet', { starred: state().starred }]}
                    type="button"
                    aria-busy={busy('star') ? 'true' : 'false'}
                    aria-label={(state().starred ? t.unstarThis : t.starThis)({
                      repository: name(),
                    })}
                    onClick={() => void choose('star', { starred: !state().starred })}
                  >
                    <Icon name="star" />
                    <span class="wide-words">{state().starred ? t.starred : t.star}</span>
                  </button>
                </Show>
                <a
                  class="num"
                  href={`${at()}/stars`}
                  aria-label={t.stars({ count: state().stars })}
                  title={t.stars({ count: state().stars })}
                >
                  {number(state().stars)}
                </a>
              </div>
              <div class="follow-pair">
                <Show
                  when={state().watch}
                  fallback={<SignIn icon="bell" words={t.watch} label={t.signInToWatch} />}
                >
                  {(watch) => (
                    <Menu
                      class={WATCH[watch()].look}
                      align="end"
                      label={WATCH[watch()].now}
                      button={
                        <>
                          <Icon name={busy('watch') ? 'wait' : 'bell'} />
                          <span class="wide-words">{WATCH[watch()].words}</span>
                          <span class="wide-words">
                            <Icon name="down" />
                          </span>
                        </>
                      }
                    >
                      {(close) => (
                        <>
                          <p class="menu-note">
                            {t.choose({
                              repository: () => <strong class="address">{name()}</strong>,
                            })}
                          </p>
                          <For each={CHOICES} keyed={(one) => one.watch}>
                            {(one) => (
                              <button
                                class="follow-choice"
                                type="button"
                                aria-pressed={one().watch === watch() ? 'true' : 'false'}
                                onClick={() => {
                                  close();
                                  if (one().watch !== watch())
                                    void choose('watch', { watch: one().watch });
                                }}
                              >
                                <span>
                                  <strong>{one().words}</strong>
                                  <span class="small muted">{one().about}</span>
                                </span>
                                <Show when={one().watch === watch()}>
                                  <Icon name="check" />
                                </Show>
                              </button>
                            )}
                          </For>
                        </>
                      )}
                    </Menu>
                  )}
                </Show>
                <a
                  class="num"
                  href={`${at()}/watchers`}
                  aria-label={t.watchers({ count: state().watchers })}
                  title={t.watchers({ count: state().watchers })}
                >
                  {number(state().watchers)}
                </a>
              </div>
            </>
          )}
        </Match>
        <Match when={failed()}>
          <p class="small muted">
            {t.notLoaded}{' '}
            <button
              class="as-link"
              type="button"
              onClick={() => {
                const { path, isMine } = wanted();
                if (path) void load(path, isMine);
              }}
            >
              {common.tryAgain}
            </button>
          </p>
        </Match>
      </Switch>
      <FormError text={error()} />
      <p class="sr" role="status">
        {said()}
      </p>
    </Show>
  );
}

function SignIn(props: { icon: 'star' | 'bell'; words: string; label: string }) {
  const location = useLocation();
  const back = () => encodeURIComponent(location.pathname + location.search);
  return (
    <a
      class="button quiet"
      href={`/user/login?redirect_to=${back()}`}
      aria-label={props.label}
      title={props.label}
    >
      <Icon name={props.icon} />
      <span class="wide-words">{props.words}</span>
    </a>
  );
}
