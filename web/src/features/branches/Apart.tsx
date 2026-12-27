import * as t from '#texts/branches';
import { For } from 'solid-js';
import type { Repo } from '../../api/shapes';
import type { Apart as Numbers } from '../../api/shapes-history';
import { encodePath, repoAddress } from '../../app/addresses';

const HALF = 34;
/** On a logarithmic scale and within a limit, as vessels are: 1 is short, 1,000 and more is full. */
const reach = (count: number) =>
  count === 0 ? 0 : Math.min(HALF - 6, 5 + (HALF - 11) * (Math.log10(count) / 3));

/**
 * How far a branch and the default branch are apart: to the left what the branch lacks, to the
 * right what only the branch has. It leads to the comparison.
 */
export function Apart(props: { repo: Repo; name: string; of: Numbers }) {
  /** One line for each side. */
  const words = () => {
    const { ahead, behind } = props.of;
    const branch = props.repo.default_branch;
    if (!ahead && !behind) return [t.same({ branch })];
    return [t.aheadOf({ count: ahead, branch }), t.behindOf({ count: behind, branch })];
  };
  const line = (count: number, side: 1 | -1) => `M${HALF} 12H${HALF + side * reach(count)}`;
  return (
    <a
      class="apart num"
      title={words().join('\n')}
      href={`${repoAddress(props.repo)}/compare/${encodePath(props.repo.default_branch)}...${encodePath(props.name)}`}
    >
      <For each={words()}>{(line) => <span class="sr">{line}</span>}</For>
      <span aria-hidden="true">{t.behind({ count: props.of.behind })}</span>
      <svg viewBox={`0 0 ${2 * HALF} 24`} width={2 * HALF} height="24" aria-hidden="true">
        <path class="behind" d={line(props.of.behind, -1)} />
        <path class="ahead" d={line(props.of.ahead, 1)} />
        <path class="ahead-in" d={line(props.of.ahead, 1)} />
        <circle cx={HALF} cy="12" r="5" />
      </svg>
      <span aria-hidden="true">{t.ahead({ count: props.of.ahead })}</span>
    </a>
  );
}
