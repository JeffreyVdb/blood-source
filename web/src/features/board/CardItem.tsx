import { Show } from 'solid-js';
import * as t from '#texts/board';
import type { Card } from '../../api/shapes-board';
import { number } from '../../app/language';
import { AvatarRow, DueDate, IssueLabels, IssueState } from '../../design/IssueParts';
import { Icon } from '../../design/Icon';

/** So many labels stand on a card. */
const LABELS = 4;

/** A card. It is one stop for the Tab key, and the arrow keys go from one to the next. */
export function CardItem(props: {
  card: Card;
  /** The address of the repository. */
  home: string;
  isEditable: boolean;
  /** Whether it lies in the column for what is done. */
  isDone: boolean;
  /** Whether the Tab key comes here. */
  isStop: boolean;
  held?: 'pointer' | 'keys';
  /** What happens if it is put down here, if that is more than being here. */
  warning?: string;
  /** The id of what says which keys there are. */
  help: string;
  onMove: () => void;
}) {
  const address = () =>
    `${props.home}/${props.card.kind === 'merge' ? 'pulls' : 'issues'}/${props.card.number}`;
  const sign = () => `#${props.card.number}`;
  const hasMore = () => {
    const { labels, milestone, due, assignees } = props.card;
    return labels.length > 0 || milestone || due || assignees.length > 0;
  };
  const stop = () => (props.isStop ? 0 : -1);
  return (
    <li class={['card-item', props.held && `held by-${props.held}`]} data-item={props.card.number}>
      <article
        class="card"
        data-card={props.card.number}
        tabindex={stop()}
        aria-label={(props.card.kind === 'merge' ? t.mergeName : t.issueName)({
          number: `${props.card.number}`,
          title: props.card.title,
        })}
        aria-describedby={props.help}
      >
        <div class="card-top">
          <Show when={props.isEditable}>
            <span class="card-grip" data-grip="" aria-hidden="true">
              <Icon name="grip" />
            </span>
          </Show>
          <IssueState of={props.card} isUsual={props.isDone && props.card.state === 'closed'} />
          <span class="card-number">{sign()}</span>
          <Show when={props.card.comments > 0}>
            <span class="card-comments">
              <Icon name="comment" />
              <span aria-hidden="true">{number(props.card.comments)}</span>
              <span class="sr">{t.comments({ count: props.card.comments })}</span>
            </span>
          </Show>
          <Show when={props.isEditable}>
            <button
              class="icon-button card-move"
              type="button"
              tabindex={stop()}
              title={t.moveTo}
              aria-label={t.moveCardTo({ number: `${props.card.number}` })}
              onClick={() => props.onMove()}
            >
              <Icon name="moved" />
            </button>
          </Show>
        </div>
        <a class="card-title" href={address()} tabindex="-1" dir="auto">
          {props.card.title}
        </a>
        <Show when={hasMore()}>
          <div class="card-end">
            <IssueLabels labels={props.card.labels} most={LABELS} />
            <Show when={props.card.milestone}>
              {(milestone) => (
                <span class="card-milestone" title={t.milestone({ name: milestone() })}>
                  <Icon name="milestone" />
                  <span class="card-milestone-name" dir="auto">
                    {milestone()}
                  </span>
                </span>
              )}
            </Show>
            <Show when={props.card.due}>
              {(due) => <DueDate at={due()} isOpen={props.card.state === 'open'} />}
            </Show>
            <AvatarRow names={props.card.assignees} />
          </div>
        </Show>
      </article>
      <Show when={props.held && props.warning}>
        <p class="card-warning">
          <Icon name="check" />
          {props.warning}
        </p>
      </Show>
    </li>
  );
}
