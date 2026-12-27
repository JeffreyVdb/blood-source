import * as t from '#texts/discussion';
import { Icon } from '../../design/Icon';
import { Differences } from './Differences';

/**
 * Somebody else changed a text while this one was being written. Both are shown, and nothing is
 * thrown away before somebody has decided.
 */
export function Conflict(props: {
  /** What the server has. */
  saved: string;
  /** What was written here. */
  mine: string;
  onTake: () => void;
  /** What happened, if it was not somebody else. */
  title?: string;
}) {
  return (
    <section class="conflict" aria-label={props.title ?? t.changedMeanwhile} role="alert">
      <div class="notice wait">
        <Icon name="wait" />
        <div>
          <p>
            <strong>{props.title ?? t.changedMeanwhile}</strong>
          </p>
          <p>{t.nothingSaved}</p>
        </div>
      </div>
      <p>{t.whatYoursChanges}</p>
      <Differences before={props.saved} after={props.mine} label={t.whatYoursChanges} />
      <p>
        <button class="button quiet" type="button" onClick={() => props.onTake()}>
          {t.takeSaved}
        </button>
      </p>
    </section>
  );
}
