import { createMemo, createSignal, lazy, Loading, Show } from 'solid-js';
import * as d from '#texts/discussion';
import * as one from '#texts/one-issue';
import * as t from '#texts/one-merge';
import type { TimelineEntry } from '../../api/shapes-issues';
import type { MergeData } from '../../api/shapes-merges';
import { Answered } from '../../app/Answered';
import { Page } from '../../app/Page';
import { SignInLink } from '../../app/Refused';
import { useSession } from '../../app/session';
import { usePage } from '../../app/use-page';
import { FormError } from '../../design/Field';
import { Icon } from '../../design/Icon';
import { TextShape } from '../../design/Shape';
import { changeIn, forgejo, ours } from '../discussion/api';
import { CommentForm, type Commenting } from '../discussion/CommentForm';
import { lockReason } from '../discussion/EventLine';
import { Dependencies } from '../discussion/Dependencies';
import { Facts, type FactChange } from '../discussion/Facts';
import type { Writing } from '../discussion/MarkdownEditor';
import { TextCard } from '../discussion/TextCard';
import { TimeSpent } from '../discussion/TimeSpent';
import { peopleIn, Timeline } from '../discussion/Timeline';
import { IssueNotices } from '../following/IssueNotices';
import { createAct } from '../settings/act';
import { ActButton } from '../settings/parts';
import { mergeAddress } from './addresses';
import { useAskingAgain } from './ask-again';
import { MergeChecks } from './Checks';
import { GiveReview } from './GiveReview';
import { createHere, waitingIn } from './here';
import { MergeBox } from './MergeBox';
import { MergeHead } from './MergeHead';
import { Reviewers } from './Reviewers';
import { ReviewEntry } from './ReviewEntry';
import { askAgainIn, offerOf } from './standing';

/** Hardly any merge request comes from outside, and waits for that. */
const Approval = lazy(() =>
  import('../actions/Approval').then(({ Approval }) => ({ default: Approval })),
);

/** `/{owner}/{repo}/pulls/{number}`: what people say about it, and what is missing for the merge. */
export default function MergePage() {
  const page = usePage<MergeData>();
  return (
    <Answered page={page()} waiting={<TextShape title={t.waiting} />}>
      {(data) => (
        <Page
          title={t.title({ title: data().merge.title, number: String(data().merge.number) })}
          heading="own"
        >
          {/* Another one is another page: nothing that was typed goes from one to the next. */}
          <Show when={`${data().repo.id}/${data().merge.number}`} keyed>
            <Merge data={data()} />
          </Show>
        </Page>
      )}
    </Answered>
  );
}

function Merge(props: { data: MergeData }) {
  const { session } = useSession();
  const { run, busy, error } = createAct();
  const [isReviewing, setReviewing] = createSignal(false);
  let writing: Writing | undefined;
  const repo = () => props.data.repo;
  const merge = () => props.data.merge;
  const may = () => props.data.may;
  const here = createHere(() => props.data);
  const at = () => mergeAddress(repo(), merge().number);
  const people = createMemo(() => {
    const all = [
      ...peopleIn(props.data.timeline, merge().author),
      ...props.data.people,
      ...props.data.reviewers.map(({ person }) => person),
    ];
    return [...new Map(all.map((one) => [one.account, one])).values()].filter(
      ({ account }) => account !== null,
    );
  });
  const quote = () => (may().comment ? (said: string) => writing?.quote(said) : undefined);
  useAskingAgain(at, () => askAgainIn(props.data));

  const changeFact = async (change: FactChange) => {
    const issue = `/issues/${merge().number}`;
    const own = ours(repo()) + issue;
    if ('labels' in change)
      return changeIn(repo(), 'PUT', `${forgejo(repo())}${issue}/labels`, change);
    if ('assignees' in change) return changeIn(repo(), 'PATCH', own, change);
    if ('milestone' in change)
      return changeIn(repo(), 'PATCH', own, { milestone: change.milestone ?? 0 });
    const due = change.due ? { due_date: change.due } : { unset_due_date: true };
    return changeIn(repo(), 'PATCH', own, due);
  };
  const setState = (state: 'open' | 'closed', commenting?: Commenting) => {
    const [of, to] = [repo(), `${forgejo(repo())}/pulls/${merge().number}`];
    return run('state', async () => {
      await commenting?.send();
      await changeIn(of, 'PATCH', to, { state });
    });
  };
  const reviewOf = (entry: TimelineEntry) =>
    props.data.talks.reviews.find(({ id }) => id === entry.detail.review);
  const review = {
    has: (entry: TimelineEntry) => reviewOf(entry) !== undefined,
    show: (entry: () => TimelineEntry) => (
      <ReviewEntry here={here} entry={entry()} review={reviewOf(entry())!} />
    ),
  };
  const waiting = () => waitingIn(props.data.talks);

  /** Closing and opening again. A merged one stays merged. */
  const Turn = (props: { commenting?: Commenting }) => (
    <Show when={may().change && merge().state !== 'merged'}>
      <ActButton
        busy={busy('state')}
        onClick={() =>
          void setState(merge().state === 'open' ? 'closed' : 'open', props.commenting)
        }
      >
        {merge().state === 'open'
          ? props.commenting?.hasText()
            ? one.commentAndClose
            : t.close
          : props.commenting?.hasText()
            ? one.commentAndReopen
            : one.reopen}
      </ActButton>
    </Show>
  );

  return (
    <>
      <MergeHead repo={repo()} merge={merge()} whole={props.data} />
      <div class="issue-page">
        <div class="issue-main">
          <div class="merge-overview">
            <MergeChecks data={props.data} />
            <a href="#merge-details">
              {t.details}
              <Icon name="down" />
            </a>
          </div>
          <Show when={props.data.talks.pending_review}>
            <div class="notice wait merge-notice">
              <Icon name="wait" />
              <p>{t.reviewNotSent({ count: waiting() })}</p>
              <button class="button quiet" type="button" onClick={() => setReviewing(true)}>
                {t.finishReview}
              </button>
            </div>
          </Show>
          <TextCard
            id="issue-text"
            place={{ repo: repo(), number: merge().number }}
            author={merge().author}
            at={merge().created_at}
            text={props.data.text}
            may={{ react: may().react, change: may().change, delete: false }}
            onQuote={quote()}
            people={people()}
          />
          <Timeline
            repo={repo()}
            timeline={props.data.timeline}
            merge
            may={{ react: may().react, manage: may().manage }}
            onQuote={quote()}
            people={people()}
            review={review}
          />
          <Show when={props.data.held}>
            {(held) => (
              <Loading fallback={null}>
                <Approval
                  repo={props.data.repo}
                  runs={held().runs}
                  paths={held().paths}
                  more={held().more}
                  isUnknown={held().unknown}
                  may
                  changes={`${at()}/files`}
                  quiet
                />
              </Loading>
            )}
          </Show>
          <MergeBox data={props.data} />
          <Show when={props.data.locked !== null}>
            <p class="issue-locked">
              <Icon name="lock" />
              <span>
                {props.data.locked
                  ? one.lockedBecause({ reason: lockReason(props.data.locked) })
                  : one.locked}
              </span>
            </p>
          </Show>
          <FormError text={error()} />
          <Show
            when={may().comment}
            fallback={
              <>
                <p>
                  <Turn />
                </p>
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
              number={merge().number}
              people={people()}
              quiet={offerOf(props.data) !== undefined}
              ref={(it) => (writing = it)}
            >
              {(commenting) => <Turn commenting={commenting} />}
            </CommentForm>
          </Show>
        </div>
        <aside class="issue-beside" id="merge-details" tabindex="-1" aria-label={t.facts}>
          <Reviewers data={props.data} />
          <Facts
            repo={repo()}
            of={merge()}
            may={may().manage}
            open={merge().state === 'open'}
            onChange={changeFact}
            list="pulls"
          />
          <Dependencies
            repo={repo()}
            number={merge().number}
            links={props.data.links}
            may={may().manage}
          />
          <TimeSpent
            repo={repo()}
            number={merge().number}
            time={props.data.time}
            manage={may().manage}
          />
          <IssueNotices repo={repo()} number={merge().number} after={props.data} />
        </aside>
      </div>
      <Show when={isReviewing()}>
        <GiveReview here={here} onClose={() => setReviewing(false)} />
      </Show>
    </>
  );
}
