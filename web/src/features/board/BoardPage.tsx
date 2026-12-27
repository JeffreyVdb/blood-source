import { useLocation } from '@solidjs/router';
import { For, untrack } from 'solid-js';
import * as t from '#texts/board';
import type { PageState } from '../../api/page';
import type { BoardData } from '../../api/shapes-board';
import { repoAddress } from '../../app/addresses';
import { Answered } from '../../app/Answered';
import { Page } from '../../app/Page';
import { usePage } from '../../app/use-page';
import { isPhone } from '../../design/media';
import { BoardView } from './BoardView';
import { createBoard } from './model';
import './board.css';

/** `/{owner}/{repo}/board` */
export default function BoardPage() {
  const page = usePage<BoardData>();
  return (
    <Answered page={page()} waiting={<BoardShape />}>
      {(data) => (
        // Another repository has another board, with nothing of this one in it.
        <For each={[data().repo.id]}>{() => <OneBoard data={data()} page={page()} />}</For>
      )}
    </Answered>
  );
}

function OneBoard(props: { data: BoardData; page: PageState<BoardData> }) {
  const location = useLocation();
  const { repo, editable, unplaced } = untrack(() => props.data);
  const board = createBoard(
    () => props.data,
    () => props.page,
    {
      home: repoAddress(repo),
      address: () => location.pathname,
      // On a phone it would be in front of everything else.
      isOffOpen: editable && unplaced > 0 && !isPhone(),
    },
  );
  return (
    <Page title={t.title} heading="hidden">
      <BoardView board={board} repo={props.data.repo} />
    </Page>
  );
}

/** The shape of the page while it takes long. */
function BoardShape() {
  return (
    <Page title={t.title} heading="hidden">
      <div class="board" aria-hidden="true">
        <For each={['long', 'middle', 'short']}>
          {(length) => (
            <div class="column shape">
              <span class={length} />
              <span class="long" />
              <span class="middle" />
            </div>
          )}
        </For>
      </div>
    </Page>
  );
}
