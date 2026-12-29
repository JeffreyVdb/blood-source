import { Show } from 'solid-js';
import * as t from '#texts/runners';
import type { RunnerResources } from '../../api/shapes-actions';
import { number } from '../../app/language';

const size = (mib: number) =>
  mib < 1024 ? t.inMiB({ size: mib }) : t.inGiB({ size: number(Math.round(mib / 102.4) / 10) });

/** The bars all fill towards saturation. Text gives exact values even without colour. */
function Measure(props: { title: string; value: string; fraction?: number; detail?: string }) {
  return (
    <div>
      <dt>{props.title}</dt>
      <dd>
        <strong>{props.value}</strong>
        <Show when={props.fraction !== undefined}>
          <meter aria-hidden="true" value={props.fraction} min={0} max={1} />
        </Show>
        <Show when={props.detail}>
          <span class="muted">{props.detail}</span>
        </Show>
      </dd>
    </div>
  );
}

export function Usage(props: { of: RunnerResources }) {
  const r = () => props.of;
  const cpu = () =>
    [
      r().busy_percent === null ? '' : t.cpuLoad({ percent: r().busy_percent! }),
      r().cpus === null ? '' : t.logical({ cpus: r().cpus! }),
    ]
      .filter(Boolean)
      .join(' · ');
  const memory = () => {
    const { memory, available } = r();
    if (memory === null) return '';
    return available === null
      ? size(memory)
      : t.freeOf({ available: size(available), total: size(memory) });
  };
  const limit = () => {
    const { memory_limit, memory_current } = r();
    if (memory_limit === null) return;
    return memory_current === null
      ? t.ramLimit({ size: size(memory_limit) })
      : t.runnerMemory({ used: size(memory_current), limit: size(memory_limit) });
  };
  const disk = () => {
    const { disk, disk_used } = r();
    if (disk === null) return '';
    return disk_used === null ? size(disk) : t.usedOf({ used: size(disk_used), total: size(disk) });
  };
  return (
    <dl class="runner-usage">
      <Show when={cpu()}>
        <Measure
          title={t.cpuTitle}
          value={cpu()}
          fraction={r().busy_percent === null ? undefined : r().busy_percent! / 100}
          detail={r().quota === null ? undefined : t.cpuLimit({ cpus: r().quota! / 1000 })}
        />
      </Show>
      <Show when={memory()}>
        <Measure
          title={t.ramTitle}
          value={memory()}
          fraction={
            r().memory && r().available !== null ? 1 - r().available! / r().memory! : undefined
          }
          detail={limit()}
        />
      </Show>
      <Show when={disk()}>
        <Measure
          title={t.diskTitle}
          value={disk()}
          fraction={r().disk && r().disk_used !== null ? r().disk_used! / r().disk! : undefined}
        />
      </Show>
    </dl>
  );
}
