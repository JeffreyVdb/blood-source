import { useLocation } from '@solidjs/router';
import * as t from '#texts/issues';
import { number } from '../../app/language';
import { withQuery } from '../../app/query';
import { Icon } from '../../design/Icon';

/** Open or closed ones, each with how many there are. */
export function StateLinks(props: {
  state: string;
  open: number;
  closed: number;
  label?: string;
  /** They are merge requests. */
  merge?: boolean;
}) {
  const location = useLocation();
  const to = (state?: string) => withQuery(location, { state, page: undefined });
  return (
    <nav class="segments state-links" aria-label={props.label ?? t.state}>
      <a href={to()} aria-current={props.state === 'open' ? 'true' : undefined}>
        <Icon name={props.merge ? 'pull' : 'issue'} />
        {t.open} <span class="num">{number(props.open)}</span>
      </a>
      <a href={to('closed')} aria-current={props.state === 'closed' ? 'true' : undefined}>
        <Icon name="check" />
        {t.closed} <span class="num">{number(props.closed)}</span>
      </a>
    </nav>
  );
}

const SORTS = [
  { value: 'latest', words: t.newest },
  { value: 'oldest', words: t.oldest },
  { value: 'recentupdate', words: t.recentlyChanged },
  { value: 'leastupdate', words: t.longUnchanged },
  { value: 'mostcomment', words: t.mostComments },
  { value: 'leastcomment', words: t.fewestComments },
  { value: 'nearduedate', words: t.dueSoon },
  { value: 'farduedate', words: t.dueLate },
];
/** What fits the words best comes first in a search, unless somebody wants it otherwise. */
export const sortsFor = (q: string) =>
  q ? [{ value: 'relevance', words: t.bestFit }, ...SORTS] : SORTS;
