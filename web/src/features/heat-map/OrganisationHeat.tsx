import { useLocation } from '@solidjs/router';
import { createEffect, createSignal, Show } from 'solid-js';
import * as t from '#texts/heat-map';
import { getJson, inWords } from '../../api/client';
import { BASE } from '../../api/page';
import type { Activity } from '../../api/shapes-people';
import { HeatMap } from './HeatMap';
import '../../../../ui/heat.css';

/**
 * The heat map of an organisation. Counting its repositories can take longer than a page should,
 * so it comes afterwards, into a place that is kept free for it.
 */
export function OrganisationHeat(props: { name: string }) {
  const location = useLocation();
  const [answer, setAnswer] = createSignal<{ activity?: Activity; error?: string }>({});
  const address = () => {
    const year = Number(new URLSearchParams(location.search).get('year'));
    const query = Number.isInteger(year) && year >= 1970 && year <= 2099 ? `?year=${year}` : '';
    return `${BASE}/accounts/${encodeURIComponent(props.name)}/activity${query}`;
  };
  createEffect(address, (now) => {
    const left = new AbortController();
    getJson(now, { read: (json) => json as Activity, signal: left.signal }).then(
      (activity) => setAnswer({ activity }),
      (error) => left.signal.aborted || setAnswer({ error: inWords(error) }),
    );
    return () => left.abort();
  });
  return (
    <div class="heat-place">
      <Show when={answer().error}>
        <p class="muted" role="alert">
          {t.failed} {answer().error}
        </p>
      </Show>
      <Show when={answer().activity}>
        {(activity) => <HeatMap name={props.name} activity={activity()} organisation />}
      </Show>
    </div>
  );
}
