import { useLocation } from '@solidjs/router';
import { lazy, Show } from 'solid-js';
import * as t from '#texts/following';
import { otherReader } from '../../api/client';
import type { Repo } from '../../api/shapes';
import { repoAddress } from '../../app/addresses';
import { Extra } from '../../app/Extra';
import { number } from '../../app/language';
import { useSession } from '../../app/session';
import { Icon } from '../../design/Icon';
import './following.css';

const Follow = lazy(() => import('./Follow'));

/**
 * Renders star and watch counts directly from `repo` for signed-out visitors (avoiding both an
 * extra `/api/v1/repos/...` request and the interactive form bundle), and loads `Follow` when
 * somebody is signed in.
 */
export function FollowBar(props: { repo: Repo }) {
  const { session } = useSession();
  const location = useLocation();
  const at = () => repoAddress(props.repo);
  const back = () => encodeURIComponent(location.pathname + location.search);
  const hasCounts = () => props.repo.stars !== undefined && props.repo.watchers !== undefined;

  return (
    <Show when={!otherReader()}>
      <Show
        when={!session().person && hasCounts()}
        fallback={
          <Extra>
            <Follow repo={props.repo} />
          </Extra>
        }
      >
        <div class="follow-pair">
          <a
            class="button quiet"
            href={`/user/login?redirect_to=${back()}`}
            aria-label={t.signInToStar}
            title={t.signInToStar}
          >
            <Icon name="star" />
            <span class="wide-words">{t.star}</span>
          </a>
          <a
            class="num"
            href={`${at()}/stars`}
            aria-label={t.stars({ count: props.repo.stars! })}
            title={t.stars({ count: props.repo.stars! })}
          >
            {number(props.repo.stars!)}
          </a>
        </div>
        <div class="follow-pair">
          <a
            class="button quiet"
            href={`/user/login?redirect_to=${back()}`}
            aria-label={t.signInToWatch}
            title={t.signInToWatch}
          >
            <Icon name="bell" />
            <span class="wide-words">{t.watch}</span>
          </a>
          <a
            class="num"
            href={`${at()}/watchers`}
            aria-label={t.watchers({ count: props.repo.watchers! })}
            title={t.watchers({ count: props.repo.watchers! })}
          >
            {number(props.repo.watchers!)}
          </a>
        </div>
      </Show>
    </Show>
  );
}
