import { createEffect, createSignal, flush, For, Show } from 'solid-js';
import * as changes from '#texts/diff';
import * as t from '#texts/one-merge';
import { change } from '../../api/page';
import { usePatience } from '../../api/patient';
import type { MergeFilesData } from '../../api/shapes-merges';
import { useActions } from '../../app/actions';
import { repoAddress } from '../../app/addresses';
import { Answered } from '../../app/Answered';
import { Awaited } from '../../app/Awaited';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { Icon } from '../../design/Icon';
import { CodeShape } from '../../design/Shape';
import { Diff } from '../diff/Diff';
import type { Notes } from '../diff/notes';
import { draftsBelow } from '../discussion/drafts';
import { sideOf } from './addresses';
import { ChooseLines } from './ChooseLines';
import { GiveReview } from './GiveReview';
import { createHere, isOpen, waitingIn } from './here';
import { LineForm } from './LineForm';
import { MergeHead } from './MergeHead';
import { linesNamed, nameOfLines, placesIn, talksAt, writingAt, type Lines } from './placing';
import { linesInWords, TalkCard } from './TalkCard';

/** `/{owner}/{repo}/pulls/{number}/files`: the changes, with what people say about their lines. */
export default function MergeFilesPage() {
  const page = usePage<MergeFilesData>();
  return (
    <Answered page={page()} waiting={<CodeShape title={t.waiting} />}>
      {(data) => (
        <Page
          title={t.filesOf({ title: data().merge.title, number: String(data().merge.number) })}
          heading="own"
        >
          <MergeHead repo={data().repo} merge={data().merge} />
          <Show when={`${data().repo.id}/${data().merge.number}`} keyed>
            <Files data={data()} />
          </Show>
        </Page>
      )}
    </Answered>
  );
}

const GROUP = t.conversations;

function Files(props: { data: MergeFilesData }) {
  const here = createHere(() => props.data);
  const later = usePatience(
    () => props.data,
    ({ diff }) => !diff,
  );
  const talks = () => props.data.talks.conversations;
  const outdated = () => talks().filter(({ now }) => now === null);
  const [writing, setWriting] = createSignal<readonly Lines[]>([]);
  const [isReviewing, setReviewing] = createSignal(false);
  const waiting = () => waitingIn(props.data.talks);
  let box!: HTMLDivElement;

  const begin = (lines: Lines) => {
    const name = nameOfLines(lines);
    setWriting((all) => (all.some((one) => nameOfLines(one) === name) ? all : [...all, lines]));
    flush();
    document.getElementById(`line-${name.replace(/[^A-Za-z0-9]+/g, '-')}`)?.focus();
  };
  const beginAt: Notes['begin'] = (path, { side = 'R', from = 1, to = from }) =>
    begin({ path, side, from, to });
  // What was begun and not sent is there again, where it was written.
  let account: string | undefined;
  createEffect(here.me, (me) => {
    if (!me || account === me) return;
    account = me;
    const below = `${props.data.repo.id}/pulls/${props.data.merge.number}/line/`;
    const found = draftsBelow(me, below).flatMap((name) => linesNamed(name) ?? []);
    if (found.length > 0) setWriting((all) => [...all, ...found]);
  });

  const send = async (lines: Lines, body: string, pending: boolean) => {
    const { repo } = props.data;
    const { id } = await change(
      'POST',
      `${here.api()}/conversations`,
      {
        path: lines.path,
        side: sideOf(lines.side),
        first: lines.from,
        last: lines.to,
        body,
        pending,
        commit: props.data.talks.head,
      },
      { forget: [repoAddress(repo)], read: (json) => json as { id: number } },
    );
    stop(lines);
    goTo(document.getElementById(`conversation-${id}`));
  };
  const stop = (lines: Lines) => {
    setWriting((all) => all.filter((one) => one !== lines));
    flush();
  };

  const notes: Notes = {
    of: (path) => placesIn(path, talks(), writing()),
    show: (path, place, isAway) => (
      <>
        <For each={talksAt(path, place(), talks())} keyed={(talk) => talk.id}>
          {(talk) => <TalkCard here={here} talk={talk()} withLines={isAway} />}
        </For>
        <For each={writingAt(path, place(), writing())}>
          {(lines) => (
            <div class="sheet talk talk-new">
              <LineForm
                here={here}
                place={nameOfLines(lines)}
                label={t.commentOn({
                  lines: linesInWords({
                    first: lines.from,
                    last: lines.to,
                    side: sideOf(lines.side),
                  }),
                })}
                action={t.comment}
                send={(body, pending) => send(lines, body, pending)}
                onClose={() => {
                  const file = document.activeElement?.closest('.diff-file');
                  stop(lines);
                  if (document.activeElement === document.body)
                    file
                      ?.querySelector<HTMLElement>('.changed-lines')
                      ?.focus({ preventScroll: true });
                }}
              />
            </div>
          )}
        </For>
      </>
    ),
    tools: (path) => {
      const open = () => talks().filter((talk) => talk.now?.path === path && isOpen(talk)).length;
      return (
        <>
          <Show when={open() > 0}>
            <span class="talk-count num" title={t.openHere({ count: open() })}>
              <Icon name="comment" />
              <span aria-hidden="true">{open()}</span>
              <span class="sr">{t.openHere({ count: open() })}</span>
            </span>
          </Show>
          <Show when={props.data.may.review}>
            <ChooseLines path={path} onChoose={begin} />
          </Show>
        </>
      );
    },
    get begin() {
      return props.data.may.review ? beginAt : undefined;
    },
  };

  const goTo = (talk: Element | null | undefined) => {
    if (!(talk instanceof HTMLElement)) return;
    talk.scrollIntoView({ block: 'center' });
    talk.focus({ preventScroll: true });
  };
  const step = (by: 1 | -1) => {
    const all = [...box.querySelectorAll('.talk')];
    const at = all.findIndex((talk) => talk.contains(document.activeElement));
    goTo(at < 0 ? all.at(by > 0 ? 0 : -1) : all[at + by]);
  };
  useActions(() => [
    ...(talks().length > 0
      ? [
          { words: t.nextTalk, group: GROUP, keys: 'n', run: () => step(1) },
          { words: t.previousTalk, group: GROUP, keys: 'p', run: () => step(-1) },
        ]
      : []),
    ...(props.data.may.review
      ? [{ words: t.giveReview, group: GROUP, keys: 'v', run: () => setReviewing(true) }]
      : []),
  ]);

  return (
    <div class="merge-files" ref={(element) => (box = element)}>
      <Show when={props.data.merge.head.commit !== props.data.talks.head}>
        <p class="notice wait" role="status">
          <Icon name="wait" />
          <span>{t.newerCommits}</span>
        </p>
      </Show>
      <Show
        when={props.data.diff}
        fallback={
          <p class="muted" role="status">
            <Awaited later={later}>{changes.finding}</Awaited>
          </p>
        }
      >
        {(diff) => (
          <Show
            when={diff().total > 0}
            fallback={
              <p class="lead">
                {diff().too_large
                  ? changes.tooMuch
                  : props.data.ignores_space
                    ? t.onlyBlanks
                    : t.noDifference}
              </p>
            }
          >
            <Diff
              repo={props.data.repo}
              diff={diff()}
              ignoresSpace={props.data.ignores_space}
              notes={notes}
            />
          </Show>
        )}
      </Show>
      <Show when={outdated().length > 0}>
        <section class="outdated-talks" aria-labelledby="outdated">
          <h2 class="title" id="outdated">
            {t.outdatedTitle({ count: outdated().length })}
          </h2>
          <p class="muted">{t.outdatedAbout}</p>
          <For each={outdated()} keyed={(talk) => talk.id}>
            {(talk) => <TalkCard here={here} talk={talk()} withLines />}
          </For>
        </section>
      </Show>
      <Show when={props.data.may.review}>
        <div class="review-bar">
          <p>
            <Show
              when={props.data.talks.pending_review}
              fallback={
                <>
                  <span class="for-keys">{t.howToComment}</span>
                  <span class="for-touch">{t.howToTouch}</span>
                </>
              }
            >
              {t.reviewNotSent({ count: waiting() })}
            </Show>
          </p>
          <button class="button" type="button" onClick={() => setReviewing(true)}>
            {props.data.talks.pending_review ? t.finishReview : t.giveReview}
          </button>
        </div>
      </Show>
      <Show when={isReviewing()}>
        <GiveReview here={here} onClose={() => setReviewing(false)} />
      </Show>
    </div>
  );
}
