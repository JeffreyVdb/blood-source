import { Show } from 'solid-js';
import * as d from '#texts/discussion';
import * as t from '#texts/one-issue';
import type { IssueData } from '../../api/shapes-issues';
import { Answered } from '../../app/Answered';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { TextShape } from '../../design/Shape';
import { FormError } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { useSession } from '../../app/session';
import { SignInLink } from '../../app/Refused';
import { changeIn, forgejo, ours } from '../discussion/api';
import { CommentForm } from '../discussion/CommentForm';
import { lockReason } from '../discussion/EventLine';
import { Dependencies } from '../discussion/Dependencies';
import { Facts, type FactChange } from '../discussion/Facts';
import type { Writing } from '../discussion/MarkdownEditor';
import { TextCard } from '../discussion/TextCard';
import { TimeSpent } from '../discussion/TimeSpent';
import { peopleIn, Timeline } from '../discussion/Timeline';
import { IssueNotices } from '../following/IssueNotices';
import { CloseButton, createStateChange, ReopenButton } from './Closing';
import { IssueHead } from './IssueHead';
import './issues.css';

/** `/{owner}/{repo}/issues/{number}` */
export default function IssuePage() {
  const page = usePage<IssueData>();
  return (
    <Answered page={page()} waiting={<TextShape title={t.waiting} />}>
      {(data) => (
        <Page
          title={t.title({ title: data().issue.title, number: String(data().issue.number) })}
          heading="own"
        >
          {/* Another issue is another page: nothing that was typed goes from one to the next. */}
          <Show when={`${data().repo.id}/${data().issue.number}`} keyed>
            <Issue data={data()} />
          </Show>
        </Page>
      )}
    </Answered>
  );
}

function Issue(props: { data: IssueData }) {
  const { session } = useSession();
  let writing: Writing | undefined;
  const repo = () => props.data.repo;
  const issue = () => props.data.issue;
  const may = () => props.data.may;
  const people = () => peopleIn(props.data.timeline, issue().author);
  const quote = () => (may().comment ? (said: string) => writing?.quote(said) : undefined);
  const state = createStateChange(repo, () => issue().number);

  const changeFact = async (change: FactChange) => {
    const at = `${forgejo(repo())}/issues/${issue().number}`;
    const own = `${ours(repo())}/issues/${issue().number}`;
    if ('labels' in change) return changeIn(repo(), 'PUT', `${at}/labels`, change);
    if ('assignees' in change) return changeIn(repo(), 'PATCH', own, change);
    if ('milestone' in change)
      return changeIn(repo(), 'PATCH', own, { milestone: change.milestone ?? 0 });
    return changeIn(
      repo(),
      'PATCH',
      own,
      change.due ? { due_date: change.due } : { unset_due_date: true },
    );
  };

  return (
    <>
      <IssueHead data={props.data} />
      <div class="issue-page">
        <aside class="issue-beside" aria-label={t.facts}>
          <Facts
            repo={repo()}
            of={issue()}
            may={may().manage}
            open={issue().state === 'open'}
            onChange={changeFact}
          />
          <Dependencies
            repo={repo()}
            number={issue().number}
            links={props.data.links}
            may={may().manage}
          />
          <TimeSpent
            repo={repo()}
            number={issue().number}
            time={props.data.time}
            manage={may().manage}
          />
          <IssueNotices repo={repo()} number={issue().number} after={props.data} />
        </aside>
        <div class="issue-main">
          <TextCard
            id="issue-text"
            place={{ repo: repo(), number: issue().number }}
            author={issue().author}
            at={issue().created_at}
            text={props.data.text}
            may={{ react: may().react, change: may().change, delete: false }}
            onQuote={quote()}
            people={people()}
          />
          <Timeline
            repo={repo()}
            timeline={props.data.timeline}
            may={{ react: may().react, manage: may().manage }}
            onQuote={quote()}
            people={people()}
          />
          <Show when={props.data.locked !== null}>
            <p class="issue-locked">
              <Icon name="lock" />
              <span>
                {props.data.locked
                  ? t.lockedBecause({ reason: lockReason(props.data.locked) })
                  : t.locked}
              </span>
            </p>
          </Show>
          <FormError text={state.error()} />
          <Show
            when={may().comment}
            fallback={
              <>
                <Show when={may().change}>
                  <p>
                    <CloseOrReopen data={props.data} state={state} />
                  </p>
                </Show>
                <Show when={session().state === 'nobody'}>
                  <p class="sheet panel">
                    {d.signInToComment({ link: (words) => <SignInLink words={words} /> })}
                  </p>
                </Show>
              </>
            }
          >
            <CommentForm
              repo={repo()}
              number={issue().number}
              people={people()}
              ref={(it) => (writing = it)}
            >
              {(commenting) => (
                <Show when={may().change}>
                  <CloseOrReopen data={props.data} state={state} commenting={commenting} />
                </Show>
              )}
            </CommentForm>
          </Show>
        </div>
      </div>
    </>
  );
}

function CloseOrReopen(props: {
  data: IssueData;
  state: ReturnType<typeof createStateChange>;
  commenting?: Parameters<typeof CloseButton>[0]['commenting'];
}) {
  return (
    <Show
      when={props.data.issue.state === 'open'}
      fallback={<ReopenButton state={props.state} commenting={props.commenting} />}
    >
      <CloseButton state={props.state} commenting={props.commenting} />
    </Show>
  );
}
