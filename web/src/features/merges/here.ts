import type { Reaction, Text } from '../../api/shapes-issues';
import type { Repo, Someone } from '../../api/shapes';
import type { MayWithMerge, Merge, Said, Talk, Talks } from '../../api/shapes-merges';
import { useSession } from '../../app/session';
import { ours } from '../discussion/api';
import { nameOf } from '../discussion/AvatarRow';

/** What the parts of a page about one merge request need to know of it. */
export interface Here {
  repo: () => Repo;
  merge: () => Merge;
  may: () => MayWithMerge;
  talks: () => Talks;
  people: () => Someone[];
  /** The account of this name with what it is called. Null is one that was deleted. */
  who: (name: string | null) => Someone;
  me: () => string | undefined;
  /** Where our own API has this merge request. */
  api: () => string;
}

interface Data {
  repo: Repo;
  merge: Merge;
  may: MayWithMerge;
  talks: Talks;
  people: Someone[];
}

export function createHere(data: () => Data): Here {
  const { session } = useSession();
  const people = () => data().people;
  return {
    repo: () => data().repo,
    merge: () => data().merge,
    may: () => data().may,
    talks: () => data().talks,
    people,
    who: (name) =>
      people().find(({ account }) => account === name) ?? {
        name: name ?? '',
        account: name,
        agent: false,
      },
    me: () => session().person?.name,
    api: () => `${ours(data().repo)}/pulls/${data().merge.number}`,
  };
}

/** Reactions of our own API name the accounts, and those of a page count them. */
export const reactionsOf = (said: Said, here: Pick<Here, 'me' | 'who'>): Reaction[] =>
  said.reactions.map(({ content, accounts }) => ({
    content,
    count: accounts.length,
    mine: accounts.includes(here.me() ?? ''),
    names: accounts.map((name) => nameOf(here.who(name))),
  }));

export const textOf = (said: Said, here: Pick<Here, 'me' | 'who'>): Text => ({
  html: said.html,
  body: said.body,
  version: said.version,
  edited_at: said.edited_at,
  reactions: reactionsOf(said, here),
});

/** The conversations that began with a review. An answer to one stays with it. */
export const talksOf = (talks: Talks, review: number): Talk[] =>
  talks.conversations.filter((talk) => talk.comments[0]?.review === review);

/** Those that somebody still has to answer or to settle. */
export const isOpen = (talk: Talk) => !talk.resolved && talk.comments.some((said) => !said.deleted);

/** What was written for a review that is not sent. */
export const waitingIn = (talks: Talks): number =>
  talks.conversations.reduce(
    (sum, talk) => sum + talk.comments.filter((said) => said.pending && !said.deleted).length,
    0,
  );
