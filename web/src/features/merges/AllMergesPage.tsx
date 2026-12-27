import * as i from '#texts/issues';
import * as t from '#texts/merges';
import type { AllMergesData, MergeLine } from '../../api/shapes-merges';
import { Answered } from '../../app/Answered';
import { usePage } from '../../app/use-page';
import { RowsShape } from '../../design/Shape';
import { Everywhere } from '../issues/Everywhere';
import { headName } from './addresses';
import { Glance, Way } from './Glance';
import './merges.css';

const KINDS = [
  { type: 'created_by', words: i.openedByYou, none: t.noneOpenedByYou },
  { type: 'assigned', words: i.assignedToYou, none: t.noneAssignedToYou },
  { type: 'review_requested', words: t.waitingForYou, none: t.noReviewWaits },
];
const WORDS = {
  title: t.yourMerges,
  find: t.find,
  pages: t.pages,
  noneClosed: t.noneClosed,
  nothingFits: t.nothingFits,
};

/** `/pulls`: those of all repositories that have to do with whoever is signed in. */
export default function AllMergesPage() {
  const page = usePage<AllMergesData>();
  return (
    <Answered page={page()} waiting={<RowsShape title={t.yourMerges} />}>
      {(data) => (
        <Everywhere
          data={data()}
          words={WORDS}
          kinds={KINDS}
          about={(merge) => <AboutMerge of={merge} />}
          merge
        />
      )}
    </Answered>
  );
}

/** Its branches, and what it waits for, in a list over several repositories. */
export function AboutMerge(props: { of: MergeLine }) {
  const repo = () => ({ owner: props.of.owner, name: props.of.repository });
  return (
    <>
      <Way from={headName(repo(), props.of.head)} into={props.of.base} />
      <Glance of={props.of} />
    </>
  );
}
