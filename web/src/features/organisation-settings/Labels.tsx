import { createSignal, Show } from 'solid-js';
import * as t from '#texts/labels';
import type { LabelCount } from '../../api/shapes-issues';
import { Icon } from '../../design/Icon';
import { EditLabel, LabelList } from '../issues/LabelList';

/** Labels that all repositories of an organisation have. A change of one shows in each of them. */
export default function Labels(props: { organisation: string; labels: LabelCount[] }) {
  const [isMaking, setMaking] = createSignal(false);
  const api = () => `/api/v1/orgs/${encodeURIComponent(props.organisation)}/labels`;
  return (
    <section class="stack" aria-labelledby="shared-labels">
      <div class="list-tools">
        <h2 class="title" id="shared-labels" tabindex="-1">
          {t.title}
        </h2>
        <button class="button" type="button" onClick={() => setMaking(true)}>
          <Icon name="plus" />
          {t.newLabel}
        </button>
      </div>
      <p class="muted prose">{t.ofOrganisation}</p>
      <Show when={props.labels.length > 0} fallback={<p class="sheet panel">{t.noneShared}</p>}>
        <LabelList labels={props.labels} may api={api()} forget={['']} label={t.title} />
      </Show>
      <Show when={isMaking()}>
        <EditLabel api={api()} forget={['']} onClose={() => setMaking(false)} />
      </Show>
    </section>
  );
}
