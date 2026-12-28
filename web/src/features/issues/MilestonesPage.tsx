import { useLocation } from '@solidjs/router';
import { createSignal, For, Show } from 'solid-js';
import * as fields from '#texts/fields';
import * as settings from '#texts/settings';
import * as t from '#texts/milestones';
import { badText } from '../../api/client';
import type { Repo } from '../../api/shapes';
import type { MilestoneItem, MilestonesData } from '../../api/shapes-issues';
import { useActions } from '../../app/actions';
import { repoAddress } from '../../app/addresses';
import { Answered } from '../../app/Answered';
import { createForm } from '../../app/form';
import { Page } from '../../app/Page';
import { withQuery } from '../../app/query';
import { usePage } from '../../app/use-page';
import { Dialog } from '../../design/Dialog';
import { Empty } from '../../design/Empty';
import { FormError, SendButton, TextField } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { Pages } from '../../design/Pages';
import { RowsShape } from '../../design/Shape';
import { Time } from '../../design/Time';
import { toast } from '../../design/toast';
import { changeIn, forgejo, forgetChoices } from '../discussion/api';
import { MarkdownEditor } from '../discussion/MarkdownEditor';
import { RenderedText } from '../discussion/RenderedText';
import { DueDate } from '../discussion/State';
import { WritingIcon } from '../discussion/WritingIcon';
import { SearchList } from '../explore/ListTools';
import { createAct } from '../settings/act';
import { Confirm } from '../settings/parts';
import { StateLinks } from './IssueRows';
import './issues.css';

/** `/{owner}/{repo}/milestones` */
export default function MilestonesPage() {
  const page = usePage<MilestonesData>();
  return (
    <Answered page={page()} waiting={<RowsShape title={t.title} />}>
      {(data) => <Milestones data={data()} />}
    </Answered>
  );
}

type Open = { what: 'new' } | { what: 'change' | 'delete'; milestone: MilestoneItem };

function Milestones(props: { data: MilestonesData }) {
  const location = useLocation();
  const [open, setOpen] = createSignal<Open>();
  const { run, busy, error } = createAct();
  const close = () => setOpen(undefined);
  const repo = () => props.data.repo;
  const home = () => repoAddress(repo());
  const api = () => `${forgejo(repo())}/milestones`;
  const may = () => props.data.may.manage;
  const isNew = () => props.data.open + props.data.closed === 0 && !props.data.q;
  const about = (what: 'change' | 'delete') => {
    const now = open();
    return now?.what === what ? now.milestone : undefined;
  };
  useActions(() =>
    may()
      ? [
          {
            words: t.newMilestone,
            group: `${repo().owner}/${repo().name}`,
            icon: 'plus',
            keys: 'n',
            run: () => setOpen({ what: 'new' }),
          },
        ]
      : [],
  );
  const remove = async ({ id }: MilestoneItem) => {
    await changeIn(repo(), 'DELETE', `${api()}/${id}`);
    forgetChoices();
  };
  const NewMilestone = () => (
    <Show when={may()}>
      <button class="button" type="button" onClick={() => setOpen({ what: 'new' })}>
        <Icon name="plus" />
        {t.newMilestone}
      </button>
    </Show>
  );
  return (
    <Page title={t.title}>
      <p>
        <a class="way-back" href={`${home()}/issues`}>
          {t.backToIssues}
        </a>
      </p>
      <Show
        when={!isNew()}
        fallback={
          <Empty title={t.noMilestones}>
            <p class="prose">{t.noMilestonesAbout}</p>
            <NewMilestone />
          </Empty>
        }
      >
        <div class="list-tools">
          <StateLinks
            state={props.data.state}
            open={props.data.open}
            closed={props.data.closed}
            label={t.state}
          />
          <SearchList label={t.find} q={props.data.q} />
          <span class="tools-end">
            <NewMilestone />
          </span>
        </div>
        <FormError text={error()} />
        <Show
          when={props.data.list.items.length > 0}
          fallback={
            <div class="sheet panel nothing-fits">
              <p>
                {props.data.q
                  ? t.nothingFits
                  : props.data.state === 'closed'
                    ? t.noneClosed
                    : t.noneOpen}
              </p>
              <Show when={props.data.q}>
                <a href={withQuery(location, { q: undefined, page: undefined })}>{t.showAll}</a>
              </Show>
            </div>
          }
        >
          <ul class="rows sheet milestone-rows">
            <For each={props.data.list.items} keyed={(one) => one.id}>
              {(one) => (
                <li>
                  <div class="milestone-head">
                    <h2 class="title">
                      <a href={`${home()}/issues?milestone=${one().id}`} dir="auto">
                        {one().title}
                      </a>
                    </h2>
                    <Show when={may()}>
                      <Menu
                        align="end"
                        class="icon-button"
                        label={t.moreFor({ milestone: one().title })}
                        button={<Icon name={busy(String(one().id)) ? 'wait' : 'more'} />}
                      >
                        {(shut) => {
                          const item = (act: () => unknown) => () => {
                            shut();
                            act();
                          };
                          const isOpen = () => one().closed_at === null;
                          return (
                            <>
                              <button
                                type="button"
                                onClick={item(() => setOpen({ what: 'change', milestone: one() }))}
                              >
                                <WritingIcon name="pencil" />
                                {t.change}
                              </button>
                              <button
                                type="button"
                                onClick={item(() => {
                                  const [title, wasOpen] = [one().title, isOpen()];
                                  void run(
                                    String(one().id),
                                    async () => {
                                      await changeIn(repo(), 'PATCH', `${api()}/${one().id}`, {
                                        state: wasOpen ? 'closed' : 'open',
                                      });
                                      forgetChoices();
                                    },
                                    wasOpen
                                      ? t.isClosed({ milestone: title })
                                      : t.isOpen({ milestone: title }),
                                  );
                                })}
                              >
                                <Icon name={isOpen() ? 'check' : 'issue'} />
                                {isOpen() ? t.close : t.reopen}
                              </button>
                              <button
                                type="button"
                                onClick={item(() => setOpen({ what: 'delete', milestone: one() }))}
                              >
                                <Icon name="bin" />
                                {t.deleteMilestone}
                              </button>
                            </>
                          );
                        }}
                      </Menu>
                    </Show>
                  </div>
                  <Progress of={one()} home={home()} />
                  <Show when={one().html.trim()}>
                    <RenderedText html={one().html} />
                  </Show>
                </li>
              )}
            </For>
          </ul>
        </Show>
        <Pages page={props.data.list.page} more={props.data.list.more} label={t.pages} />
      </Show>
      <Show when={open()?.what === 'new'}>
        <EditMilestone repo={repo()} api={api()} onClose={close} />
      </Show>
      <Show when={about('change')} keyed>
        {(milestone) => (
          <EditMilestone repo={repo()} api={api()} milestone={milestone} onClose={close} />
        )}
      </Show>
      <Show when={about('delete')} keyed>
        {(milestone) => (
          <Confirm
            title={t.deleteTitle({ milestone: milestone.title })}
            action={t.deleteMilestone}
            done={t.deleted({ milestone: milestone.title })}
            act={() => remove(milestone)}
            onClose={close}
          >
            <p>{t.deleteAbout({ count: milestone.open + milestone.closed })}</p>
            <p>{t.closeInstead}</p>
          </Confirm>
        )}
      </Show>
    </Page>
  );
}

/** How much of it is done, as a filling vessel and in numbers. */
function Progress(props: { of: MilestoneItem; home: string }) {
  const all = () => props.of.open + props.of.closed;
  const to = (state: string) => `${props.home}/issues?milestone=${props.of.id}${state}`;
  return (
    <>
      <Show when={all() > 0}>
        <progress
          class="milestone-progress"
          max={all()}
          value={props.of.closed}
          aria-label={t.progress}
        />
      </Show>
      <p class="milestone-about">
        <Show when={all() > 0} fallback={<span class="muted">{t.nothingInIt}</span>}>
          <a class="num" href={to('')}>
            {t.stillOpen({ count: props.of.open })}
          </a>
          <a class="num" href={to('&state=closed')}>
            {t.alreadyClosed({ count: props.of.closed })}
          </a>
        </Show>
        <Show when={props.of.due_at}>
          {(due) => <DueDate at={due()} open={props.of.closed_at === null} />}
        </Show>
        <Show when={props.of.closed_at}>
          {(at) => <span class="muted">{t.closedAt({ time: () => <Time at={at()} /> })}</span>}
        </Show>
      </p>
    </>
  );
}

type Field = 'milestone-title' | 'milestone-due' | 'milestone-about';

function EditMilestone(props: {
  repo: Repo;
  api: string;
  milestone?: MilestoneItem;
  onClose: () => void;
}) {
  const { busy, at, submit } = createForm<Field>({
    check: (values) =>
      values['milestone-title'].trim() ? undefined : { at: 'milestone-title', text: t.enterTitle },
    send: async (values) => {
      const { repo, api, milestone, onClose } = { ...props };
      const title = values['milestone-title'].trim();
      const due = values['milestone-due'];
      await changeIn(
        repo,
        milestone ? 'PATCH' : 'POST',
        milestone ? `${api}/${milestone.id}` : api,
        {
          title,
          description: values['milestone-about'],
          due_on: due ? `${due}T00:00:00Z` : '',
        },
      );
      forgetChoices();
      onClose();
      toast(milestone ? t.saved({ milestone: title }) : t.created({ milestone: title }));
    },
    explain: (error) => {
      if (![409, 422].includes(error.status)) return undefined;
      const field = badText(error) === 'description' ? 'milestone-about' : 'milestone-title';
      return { at: field, text: error.message };
    },
  });
  return (
    <Dialog
      title={props.milestone ? t.changeTitle : t.newMilestone}
      onClose={() => props.onClose()}
    >
      <form class="form" onSubmit={submit} novalidate>
        <FormError text={at('form')} />
        <TextField
          name="milestone-title"
          label={t.name}
          value={props.milestone?.title}
          error={at('milestone-title')}
        />
        <div class="field">
          <label for="milestone-due">{t.dueDate}</label>
          <input
            class="input"
            id="milestone-due"
            name="milestone-due"
            type="date"
            defaultValue={props.milestone?.due_at?.slice(0, 10) ?? ''}
          />
        </div>
        <MarkdownEditor
          repo={props.repo}
          name="milestone-about"
          label={fields.description}
          value={props.milestone?.description}
          small
          noFiles
          busy={busy()}
          error={at('milestone-about')}
        />
        <div class="choices">
          <SendButton busy={busy()}>{props.milestone ? settings.save : t.create}</SendButton>
          <button class="button quiet" type="button" onClick={() => props.onClose()}>
            {fields.cancel}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
