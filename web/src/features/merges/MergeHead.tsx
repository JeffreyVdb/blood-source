import { useLocation } from '@solidjs/router';
import { createSignal, flush, Show } from 'solid-js';
import * as one from '#texts/one-issue';
import * as t from '#texts/one-merge';
import type { Repo } from '../../api/shapes';
import type { Merge, MergeData } from '../../api/shapes-merges';
import { useActions } from '../../app/actions';
import { Heading } from '../../app/Page';
import { CopyButton } from '../../design/CopyButton';
import { FormError } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { Pieces } from '../../design/Pieces';
import { Tabs, type Tab } from '../../design/Tabs';
import { Time } from '../../design/Time';
import { changeIn, forgejo } from '../discussion/api';
import { Person } from '../discussion/Person';
import { StatePill } from '../discussion/State';
import { WritingIcon } from '../discussion/WritingIcon';
import { EditTitle } from '../issues/IssueHead';
import { LockDialog } from '../issues/LockDialog';
import { createAct } from '../settings/act';
import { headAddress, headName, mergeAddress } from './addresses';
import { ChangeBase } from './ChangeBase';
import '../issues/issues.css';
import './merges.css';

/** How a title says that it is a draft. The server takes it out again. */
const DRAFT = 'WIP: ';

/**
 * The title of a merge request, how it stands, from where into where, and its three pages. Only the
 * page of the conversation has `whole`, and with it the ways to change it.
 */
export function MergeHead(props: { repo: Repo; merge: Merge; whole?: MergeData }) {
  const location = useLocation();
  const [isEditing, setEditing] = createSignal(false);
  let head!: HTMLElement;
  const at = () => mergeAddress(props.repo, props.merge.number);
  const tabs = (): Tab[] => {
    const rest = location.pathname.slice(at().length).replace(/\/$/, '');
    return [
      {
        words: t.conversation,
        icon: 'comment',
        to: at(),
        count: props.merge.comments,
        current: rest === '',
      },
      {
        words: t.commits,
        icon: 'commit',
        to: `${at()}/commits`,
        count: props.merge.commits,
        current: rest === '/commits',
      },
      { words: t.files, icon: 'file', to: `${at()}/files`, current: rest === '/files' },
    ];
  };
  useActions(() =>
    tabs().map(({ words, icon, to }) => ({
      words,
      icon,
      to,
      group: t.thisMerge({ number: String(props.merge.number) }),
    })),
  );
  const from = () => headName(props.repo, props.merge.head);
  const branches = {
    from: () => (
      <span class="merge-branch">
        <Show when={headAddress(props.merge.head)} fallback={<code>{from()}</code>}>
          {(to) => (
            <a href={to()}>
              <code>{from()}</code>
            </a>
          )}
        </Show>
        <CopyButton text={props.merge.head.branch} label={t.copyBranch} />
      </span>
    ),
    into: () => <code>{props.merge.base}</code>,
  };
  const stand = () => {
    const { merge, whole } = props;
    const count = merge.commits;
    if (merge.merged)
      return t.mergedLine({
        count,
        ...branches,
        person: () => <Person of={merge.merged!.by} />,
        time: () => <Time at={merge.merged!.at} />,
      });
    if (merge.state === 'closed' && whole?.closed)
      return t.closedLine({
        ...branches,
        person: () => <Person of={whole.closed!.by} />,
        time: () => <Time at={whole.closed!.at} />,
      });
    return t.openLine({ count, ...branches, person: () => <Person of={merge.author} /> });
  };
  return (
    <header class="issue-head merge-head" ref={(element) => (head = element)}>
      <Show
        when={isEditing() && props.whole}
        fallback={
          <div class="issue-title">
            <Heading>
              <span dir="auto">
                <Pieces of={props.merge.title_parts ?? [{ text: props.merge.title }]} />
              </span>{' '}
              <span class="muted num issue-number">#{props.merge.number}</span>
            </Heading>
            <Show when={props.whole?.may.change}>
              <MoreMenu data={props.whole!} onEdit={() => setEditing(true)} />
            </Show>
          </div>
        }
      >
        {(whole) => (
          <EditTitle
            data={{ repo: props.repo, issue: props.merge, text: whole().text }}
            onClose={() => {
              setEditing(false);
              flush();
              head.querySelector<HTMLElement>('h1')?.focus({ preventScroll: true });
            }}
          />
        )}
      </Show>
      <div class="issue-stand">
        <StatePill of={props.merge} />
        <p class="merge-stand">{stand()}</p>
      </div>
      <Tabs label={t.pages} tabs={tabs()} />
    </header>
  );
}

function MoreMenu(props: { data: MergeData; onEdit: () => void }) {
  const { run, error, busy } = createAct();
  const [asked, setAsked] = createSignal<'base' | 'lock'>();
  const repo = () => props.data.repo;
  const merge = () => props.data.merge;
  const isOpen = () => merge().state === 'open';
  const pull = () => `${forgejo(repo())}/pulls/${merge().number}`;
  const patch = (body: object, done: string) => {
    const [of, to] = [repo(), pull()];
    return run('more', () => changeIn(of, 'PATCH', to, body), done);
  };
  const close = () => setAsked(undefined);
  return (
    <div class="issue-more">
      <Menu
        align="end"
        label={t.more}
        class="icon-button"
        button={<Icon name={busy('more') ? 'wait' : 'more'} />}
      >
        {(shut) => {
          const item = (act: () => unknown) => () => {
            shut();
            void act();
          };
          return (
            <>
              <button type="button" onClick={item(props.onEdit)}>
                <WritingIcon name="pencil" />
                {one.changeTitle}
              </button>
              <Show when={isOpen()}>
                <button
                  type="button"
                  onClick={item(() =>
                    merge().draft
                      ? patch({ title: merge().title }, t.isReadyNow)
                      : patch({ title: DRAFT + merge().title }, t.isDraftNow),
                  )}
                >
                  <Icon name="pull" />
                  {merge().draft ? t.makeReady : t.makeDraft}
                </button>
                <button type="button" onClick={item(() => setAsked('base'))}>
                  <Icon name="branch" />
                  {t.changeBase}
                </button>
              </Show>
              <Show when={isOpen() && props.data.merging.may_let_maintainers}>
                <button
                  type="button"
                  onClick={item(() => {
                    const now = props.data.merging.maintainers_may_edit === true;
                    return patch(
                      { allow_maintainer_edit: !now },
                      now ? t.maintainersMayNot : t.maintainersMay,
                    );
                  })}
                >
                  <Icon name="people" />
                  {props.data.merging.maintainers_may_edit ? t.stopMaintainers : t.letMaintainers}
                </button>
              </Show>
              <Show when={props.data.may.manage}>
                <Show
                  when={props.data.locked === null}
                  fallback={
                    <button
                      type="button"
                      onClick={item(() =>
                        run('more', () =>
                          changeIn(
                            repo(),
                            'DELETE',
                            `${forgejo(repo())}/issues/${merge().number}/lock`,
                          ),
                        ),
                      )}
                    >
                      <WritingIcon name="unlock" />
                      {one.unlock}
                    </button>
                  }
                >
                  <button type="button" onClick={item(() => setAsked('lock'))}>
                    <Icon name="lock" />
                    {one.lock}
                  </button>
                </Show>
              </Show>
            </>
          );
        }}
      </Menu>
      <FormError text={error()} />
      <Show when={asked() === 'lock'}>
        <LockDialog repo={repo()} number={merge().number} onClose={close} />
      </Show>
      <Show when={asked() === 'base'}>
        <ChangeBase
          repo={repo()}
          base={merge().base}
          act={(base) => changeIn(repo(), 'PATCH', pull(), { base })}
          onClose={close}
        />
      </Show>
    </div>
  );
}
