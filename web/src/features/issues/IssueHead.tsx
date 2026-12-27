import { useNavigate } from '@solidjs/router';
import { createSignal, flush, Show, untrack } from 'solid-js';
import * as d from '#texts/discussion';
import * as fields from '#texts/fields';
import * as settings from '#texts/settings';
import * as t from '#texts/one-issue';
import { ApiError } from '../../api/client';
import { change, forgetOnLeaving } from '../../api/page';
import type { IssueData } from '../../api/shapes-issues';
import { repoAddress } from '../../app/addresses';
import { createForm } from '../../app/form';
import { Heading } from '../../app/Page';
import { Dialog } from '../../design/Dialog';
import { FormError, SelectField, SendButton } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { Menu } from '../../design/Menu';
import { Time } from '../../design/Time';
import { toast } from '../../design/toast';
import { changeIn, forgejo, getText, ours } from '../discussion/api';
import { Person } from '../discussion/Person';
import { StatePill } from '../discussion/State';
import { WritingIcon } from '../discussion/WritingIcon';
import { Confirm } from '../settings/parts';
import { createAct } from '../settings/act';

/** The title of an issue, how it stands, and what can be done with the whole of it. */
export function IssueHead(props: { data: IssueData }) {
  const issue = () => props.data.issue;
  const [isEditing, setEditing] = createSignal(false);
  let head!: HTMLElement;
  return (
    <header class="issue-head" ref={(element) => (head = element)}>
      <Show
        when={!isEditing()}
        fallback={
          <EditTitle
            data={props.data}
            onClose={() => {
              setEditing(false);
              flush();
              head.querySelector<HTMLElement>('h1')?.focus({ preventScroll: true });
            }}
          />
        }
      >
        <div class="issue-title">
          <Heading>
            <span dir="auto">{issue().title}</span>{' '}
            <span class="muted num issue-number">#{issue().number}</span>
          </Heading>
          <Show when={props.data.may.change}>
            <button class="button quiet" type="button" onClick={() => setEditing(true)}>
              <WritingIcon name="pencil" />
              {t.changeTitle}
            </button>
          </Show>
          <Show when={props.data.may.manage}>
            <MoreMenu data={props.data} />
          </Show>
        </div>
      </Show>
      <p class="issue-stand">
        <StatePill of={issue()} />
        <span>
          <Show
            when={props.data.closed}
            fallback={t.openedBy({
              person: () => <Person of={issue().author} />,
              time: () => <Time at={issue().created_at} />,
            })}
          >
            {(closed) =>
              t.closedBy({
                person: () => <Person of={closed().by} />,
                time: () => <Time at={closed().at} />,
              })
            }
          </Show>
        </span>
        <span class="muted">{d.comments({ count: issue().comments })}</span>
        <Show when={props.data.pinned}>
          <span class="issue-pinned">
            <WritingIcon name="pin" />
            {t.pinned}
          </span>
        </Show>
      </p>
    </header>
  );
}

function EditTitle(props: { data: IssueData; onClose: () => void }) {
  let base = untrack(() => ({ title: props.data.issue.title, version: props.data.text.version }));
  const [saved, setSaved] = createSignal<string>();
  const save = async (title: string): Promise<void> => {
    const { data, onClose } = untrack(() => ({ ...props }));
    const { repo } = data;
    try {
      await changeIn(repo, 'PATCH', `${ours(repo)}/issues/${data.issue.number}`, {
        title,
        content_version: base.version,
      });
    } catch (error) {
      if (!(error instanceof ApiError) || error.code !== 'outdated') throw error;
      const now = await getText({ repo, number: data.issue.number });
      const isSame = now.title === base.title || now.title === title;
      base = now;
      // Only the text below it was changed.
      if (isSame) return save(title);
      setSaved(now.title);
      return;
    }
    onClose();
  };
  const { busy, at, submit } = createForm<'title'>({
    check: ({ title }) => (title.trim() ? undefined : { at: 'title', text: t.enterTitle }),
    send: ({ title }) => save(title.trim()),
    explain: (error) => (error.status === 422 ? { at: 'title', text: error.message } : undefined),
  });
  return (
    <form class="title-form" onSubmit={submit} novalidate>
      <FormError text={at('form')} />
      <div role="alert">
        <Show when={saved()}>
          {(saved) => (
            <div class="notice wait">
              <Icon name="wait" />
              <p>{t.titleChanged({ title: () => <strong dir="auto">{saved()}</strong> })}</p>
            </div>
          )}
        </Show>
      </div>
      <label class="sr" for="title">
        {t.titleLabel}
      </label>
      <input
        class="input"
        id="title"
        name="title"
        dir="auto"
        autocomplete="off"
        maxlength={255}
        defaultValue={base.title}
        aria-invalid={at('title') ? 'true' : undefined}
        aria-describedby="title-note"
        ref={(element) => queueMicrotask(() => element.focus())}
        onKeyDown={(event) => event.key === 'Escape' && !event.isComposing && props.onClose()}
      />
      <SendButton busy={busy()}>{saved() ? t.saveMyTitle : settings.save}</SendButton>
      <button class="button quiet" type="button" onClick={() => props.onClose()}>
        {fields.cancel}
      </button>
      <div class="note" id="title-note" role="alert">
        <Show when={at('title')}>
          {(words) => (
            <p class="error">
              <Icon name="issue" />
              {words()}
            </p>
          )}
        </Show>
      </div>
    </form>
  );
}

type Asked = 'lock' | 'delete';

function MoreMenu(props: { data: IssueData }) {
  const navigate = useNavigate();
  const { run, error, busy } = createAct();
  const [asked, setAsked] = createSignal<Asked>();
  const repo = () => props.data.repo;
  const at = () => `${forgejo(repo())}/issues/${props.data.issue.number}`;
  const close = () => setAsked(undefined);
  const lock = createForm<'reason'>({
    send: async ({ reason }) => {
      await changeIn(repo(), 'PUT', `${at()}/lock`, { lock_reason: reason });
      close();
    },
  });
  const remove = async () => {
    const list = `${repoAddress(repo())}/issues`;
    await change('DELETE', at(), undefined, { forget: [] });
    // Its page is on the screen, and there is no answer about it any more.
    forgetOnLeaving();
    navigate(list);
    toast(t.deleted);
  };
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
            act();
          };
          return (
            <>
              <button
                type="button"
                onClick={item(() =>
                  run(
                    'more',
                    () => changeIn(repo(), props.data.pinned ? 'DELETE' : 'POST', `${at()}/pin`),
                    props.data.pinned ? t.unpinDone : t.pinDone,
                  ),
                )}
              >
                <WritingIcon name="pin" />
                {props.data.pinned ? t.unpin : t.pin}
              </button>
              <Show
                when={props.data.locked === null}
                fallback={
                  <button
                    type="button"
                    onClick={item(() =>
                      run('more', () => changeIn(repo(), 'DELETE', `${at()}/lock`)),
                    )}
                  >
                    <WritingIcon name="unlock" />
                    {t.unlock}
                  </button>
                }
              >
                <button type="button" onClick={item(() => setAsked('lock'))}>
                  <Icon name="lock" />
                  {t.lock}
                </button>
              </Show>
              <Show when={props.data.may.delete}>
                <button type="button" onClick={item(() => setAsked('delete'))}>
                  <Icon name="bin" />
                  {t.deleteIssue}
                </button>
              </Show>
            </>
          );
        }}
      </Menu>
      <FormError text={error()} />
      <Show when={asked() === 'lock'}>
        <Dialog title={t.lockTitle} onClose={close}>
          <form class="form" onSubmit={lock.submit}>
            <FormError text={lock.at('form')} />
            <p>{t.lockAbout}</p>
            <SelectField
              name="reason"
              label={t.reason}
              options={[
                { value: '', words: t.noReason },
                { value: 'resolved', words: t.resolved },
                { value: 'off-topic', words: t.offTopic },
                { value: 'too heated', words: t.tooHeated },
                { value: 'spam', words: t.spam },
              ]}
            />
            <div class="choices">
              <SendButton busy={lock.busy()}>{t.lock}</SendButton>
              <button class="button quiet" type="button" onClick={close}>
                {fields.cancel}
              </button>
            </div>
          </form>
        </Dialog>
      </Show>
      <Show when={asked() === 'delete'}>
        <Confirm
          title={t.deleteTitle({ number: String(props.data.issue.number) })}
          action={t.deleteIssue}
          act={remove}
          onClose={close}
        >
          <p>{t.deleteAbout}</p>
        </Confirm>
      </Show>
    </div>
  );
}
