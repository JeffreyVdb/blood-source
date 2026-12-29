import type { JSX } from '@solidjs/web';
import { Show } from 'solid-js';
import * as t from '#texts/waiting';
import type { IssueLine } from '../../api/shapes-issues';
import type { MergeLine, Waiting, WaitingData } from '../../api/shapes-merges';
import { Answered } from '../../app/Answered';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { Empty } from '../../design/Empty';
import { RowsShape } from '../../design/Shape';
import { IssueRows } from '../issues/IssueRows';
import { AboutMerge } from './AllMergesPage';
import { Offers } from './Offers';

/** `/user/waiting`: what somebody has to do, first what others wait for. */
export default function WaitingPage() {
  const page = usePage<WaitingData>();
  return (
    <Answered page={page()} waiting={<RowsShape title={t.title} />}>
      {(data) => (
        <Page title={t.title}>
          <p class="prose">{t.about({ link: (words) => <a href="/notifications">{words}</a> })}</p>
          <Show when={hasAny(data())} fallback={<Nothing />}>
            <div class="waiting">
              <Show when={data().offers.length > 0}>
                <Offers offers={data().offers} />
              </Show>
              <Group
                title={t.reviews}
                about={t.reviewsAbout}
                of={data().reviews}
                all="/pulls?type=review_requested"
                more={aboutMerge}
              />
              <Group
                title={t.changes}
                about={t.changesAbout}
                of={data().changes}
                all="/pulls"
                more={aboutMerge}
              />
              <Group
                title={t.checks}
                about={t.checksAbout}
                of={data().checks}
                all="/pulls"
                more={aboutMerge}
              />
              <Group
                title={t.merges}
                of={data().merges}
                all="/pulls?type=assigned"
                more={aboutMerge}
              />
              <Group title={t.issues} of={data().issues} all="/issues" />
            </div>
          </Show>
        </Page>
      )}
    </Answered>
  );
}

const hasAny = ({ offers, reviews, changes, checks, merges, issues }: WaitingData) =>
  offers.length > 0 || [reviews, changes, checks, merges, issues].some(({ total }) => total > 0);
const aboutMerge = (merge: MergeLine) => <AboutMerge of={merge} />;

/** One thing to do, with those that it is to be done for. Without any it is not there. */
function Group<T extends IssueLine>(props: {
  title: string;
  about?: string;
  of: Waiting<T>;
  /** The list that has all of them. */
  all: string;
  more?: (one: T) => JSX.Element;
}) {
  return (
    <Show when={props.of.total > 0}>
      <section aria-label={props.title}>
        <h2 class="title">
          {props.title} <span class="count num">{props.of.total}</span>
        </h2>
        <Show when={props.about}>
          <p class="muted">{props.about}</p>
        </Show>
        <IssueRows items={props.of.items} label={props.title} about={props.more} everywhere />
        <Show when={props.of.total > props.of.items.length}>
          <p>
            <a href={props.all}>{t.seeList}</a>
          </p>
        </Show>
      </section>
    </Show>
  );
}

function Nothing() {
  return (
    <Empty title={t.nothing}>
      <p class="prose">{t.nothingAbout}</p>
    </Empty>
  );
}
