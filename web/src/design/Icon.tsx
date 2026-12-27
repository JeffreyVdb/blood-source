import icons from '../../../ui/icons.svg?no-inline';

/** The symbols in ui/icons.svg. */
export type IconName =
  | 'branch'
  | 'commit'
  | 'merge'
  | 'pull'
  | 'issue'
  | 'tag'
  | 'repo'
  | 'folder'
  | 'file'
  | 'search'
  | 'run'
  | 'play'
  | 'pause'
  | 'agent'
  | 'person'
  | 'copy'
  | 'lock'
  | 'gear'
  | 'arrow'
  | 'plus'
  | 'wait'
  | 'more';

/** The symbols that show a state. They bring their own colours. */
export type StateName = 'passed' | 'failed' | 'running' | 'skipped';

/** An icon beside words. It says nothing to a screen reader, so the words have to. */
export function Icon(props: { name: IconName }) {
  return (
    <svg class="icon" aria-hidden="true">
      <use href={`${icons}#${props.name}`} />
    </svg>
  );
}

/** A state: always an icon and a word. */
export function State(props: { name: StateName; word: string }) {
  return (
    <span class="state">
      <svg aria-hidden="true">
        <use href={`${icons}#${props.name}`} />
      </svg>
      {props.word}
    </span>
  );
}
