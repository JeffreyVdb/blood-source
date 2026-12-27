import * as t from '#texts/issues';
import type { AllIssuesData } from '../../api/shapes-issues';
import { Answered } from '../../app/Answered';
import { usePage } from '../../app/use-page';
import { RowsShape } from '../../design/Shape';
import { Everywhere } from './Everywhere';

const KINDS = [
  { type: 'assigned', words: t.assignedToYou, none: t.noneAssigned },
  { type: 'created_by', words: t.openedByYou, none: t.noneOpened },
  { type: 'mentioned', words: t.mentioningYou, none: t.noneMentioning },
];
const WORDS = {
  title: t.yourIssues,
  find: t.find,
  pages: t.pages,
  noneClosed: t.noneClosed,
  nothingFits: t.nothingFits,
};

/** `/issues`: those of all repositories that are about whoever is signed in. */
export default function AllIssuesPage() {
  const page = usePage<AllIssuesData>();
  return (
    <Answered page={page()} waiting={<RowsShape title={t.yourIssues} />}>
      {(data) => <Everywhere data={data()} words={WORDS} kinds={KINDS} />}
    </Answered>
  );
}
