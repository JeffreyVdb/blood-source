import { createSignal, Show } from 'solid-js';
import { usePatience } from '../../api/patient';
import type { CompareData, CompareSide } from '../../api/shapes-history';
import { commitAddress, encodePath, pointName, repoAddress, shortId } from '../../app/addresses';
import { useActions } from '../../app/actions';
import { Answered } from '../../app/Answered';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { Icon } from '../../design/Icon';
import { CodeShape } from '../../design/Shape';
import { CommitRows } from '../commits/CommitRows';
import { Diff } from '../diff/Diff';
import { RefSwitcher } from '../repository/RefSwitcher';
import '../commits/history.css';
import './compare.css';

/** `/{owner}/{repo}/compare/{base}...{head}`, and with two dots */
export default function ComparePage() {
  const page = usePage<CompareData>();
  return (
    <Answered page={page()} waiting={<CodeShape title="Compare" />}>
      {(data) => <Compare data={data()} />}
    </Answered>
  );
}

const FEW = 10;
const count = (many: number, one: string, more: string) =>
  many === 1 ? `1 ${one}` : `${many.toLocaleString('en-GB')} ${more}`;

function Compare(props: { data: CompareData }) {
  const repo = () => props.data.repo;
  const base = () => nameOf(props.data.base);
  const head = () => nameOf(props.data.head);
  // Both names are always written: a server may refuse an address that ends with dots.
  const address = (from: string, to: string, isDirect = props.data.direct) =>
    `${repoAddress(repo())}/compare/${encodePath(from)}${isDirect ? '..' : '...'}${encodePath(to)}`;
  const isKnown = () => Boolean(props.data.base.point && props.data.head.point);
  const isApart = () => isKnown() && !props.data.merge_base && !props.data.direct;
  const isSame = () => props.data.base.point?.commit === props.data.head.point?.commit;
  const swapped = () => address(props.data.head.text, props.data.base.text);
  usePatience(() => isKnown() && !isApart() && !isSame() && props.data.diff === null);
  const [all, setAll] = createSignal(false);
  const rows = () => (all() ? props.data.commits : props.data.commits.slice(0, FEW));

  useActions(() => [
    {
      words: 'Swap the two sides',
      group: 'This comparison',
      keys: 's',
      to: swapped(),
    },
  ]);

  return (
    <Page title={`${head()} compared with ${base()}`} heading="hidden">
      <div class="compare-tools">
        <RefSwitcher
          repo={repo()}
          point={props.data.base.point ?? undefined}
          words={props.data.base.text}
          label="Compare with"
          to={({ name }) => address(name, props.data.head.text)}
        />
        <a class="icon-button swap" href={swapped()} title="Swap the two sides">
          <Icon name="arrow" />
          <span class="sr">Swap the two sides</span>
        </a>
        <RefSwitcher
          repo={repo()}
          point={props.data.head.point ?? undefined}
          words={props.data.head.text}
          label="Compare this"
          keys="e"
          to={({ name }) => address(props.data.base.text, name)}
        />
        <Show when={isKnown() && !isSame()}>
          <nav class="segments" aria-label="What to compare">
            <a
              href={address(props.data.base.text, props.data.head.text, false)}
              aria-current={props.data.direct ? undefined : 'true'}
              title="What happened on the right side since both parted"
            >
              Since they parted
            </a>
            <a
              href={address(props.data.base.text, props.data.head.text, true)}
              aria-current={props.data.direct ? 'true' : undefined}
              title="Every difference between the files of both"
            >
              The two ends
            </a>
          </nav>
        </Show>
        {/* The button for a merge request stands here, at the end, in phase 4. */}
      </div>
      <Show
        when={isKnown()}
        fallback={
          <>
            <Unknown side={props.data.base} />
            <Show when={props.data.head.text !== props.data.base.text}>
              <Unknown side={props.data.head} />
            </Show>
          </>
        }
      >
        <Show
          when={!isSame()}
          fallback={
            <p class="lead prose">
              Both are at the same commit,{' '}
              <a href={commitAddress(repo(), props.data.head.point?.commit ?? '')}>
                <code>{shortId(props.data.head.point?.commit ?? '')}</code>
              </a>
              . Choose another branch, tag or commit to compare.
            </p>
          }
        >
          <p class="compare-words">
            <strong>{head()}</strong> {apartInWords(props.data).has} <strong>{base()}</strong>
            {apartInWords(props.data).lacks}
            <Show when={props.data.merge_base}>
              {(id) => (
                <>
                  {' '}
                  They parted at{' '}
                  <a href={commitAddress(repo(), id())}>
                    <code>{shortId(id())}</code>
                  </a>
                  .
                </>
              )}
            </Show>
          </p>
          <Show when={isApart()}>
            <div class="notice">
              <Icon name="issue" />
              <p>
                <strong>They have no history in common,</strong> so there is no point since which
                they changed.{' '}
                <a href={address(props.data.base.text, props.data.head.text, true)}>
                  Compare the two ends
                </a>{' '}
                to see how their files differ.
              </p>
            </div>
          </Show>
          <Show when={props.data.commits.length > 0}>
            <section class="compare-commits" aria-label="Commits">
              <CommitRows repo={repo()} rows={rows()} />
              <Show when={!all() && props.data.commits.length > FEW}>
                <button class="button quiet" type="button" onClick={() => setAll(true)}>
                  {props.data.more
                    ? `Show the last ${props.data.commits.length} commits`
                    : `Show all ${props.data.commits.length} commits`}
                </button>
              </Show>
              <Show when={all() && props.data.more}>
                <p class="muted">
                  These are the last {props.data.commits.length} of{' '}
                  {props.data.ahead.toLocaleString('en-GB')}.
                </p>
              </Show>
            </section>
          </Show>
          <Show when={!isApart()}>
            <Show
              when={props.data.diff}
              fallback={
                <p class="muted" role="status">
                  Finding what changed takes a while. It appears here when it is done.
                </p>
              }
            >
              {(diff) => (
                <Show when={diff().total > 0} fallback={<p class="lead">{nothing(props.data)}</p>}>
                  <Diff repo={repo()} diff={diff()} ignoresSpace={props.data.ignores_space} />
                </Show>
              )}
            </Show>
          </Show>
        </Show>
      </Show>
    </Page>
  );
}

/** The sentence around the name of the other side. */
const apartInWords = ({ ahead, behind }: CompareData) => ({
  has: ahead ? `has ${count(ahead, 'commit', 'commits')} more than` : 'has no commit more than',
  lacks: behind ? `, and lacks ${count(behind, 'commit', 'commits')} of it.` : '.',
});

const nameOf = (side: CompareSide) => (side.point ? pointName(side.point) : side.text);

const nothing = (data: CompareData) => {
  if (data.ignores_space) return 'Only blanks differ.';
  return data.ahead === 0 && !data.direct
    ? `${nameOf(data.base)} has everything that ${nameOf(data.head)} has. Swap the two sides to see what it has more.`
    : 'The files are the same.';
};

function Unknown(props: { side: CompareSide }) {
  return (
    <Show when={!props.side.point}>
      <p class="lead prose">
        There is no branch, tag or commit called <code class="address">{props.side.text}</code>.
        Choose another one above.
      </p>
    </Show>
  );
}
