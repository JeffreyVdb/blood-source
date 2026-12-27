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
  | 'program'
  | 'link'
  | 'submodule'
  | 'search'
  | 'run'
  | 'play'
  | 'pause'
  | 'agent'
  | 'person'
  | 'people'
  | 'copy'
  | 'lock'
  | 'gear'
  | 'arrow'
  | 'plus'
  | 'check'
  | 'close'
  | 'bin'
  | 'down'
  | 'keyboard'
  | 'wait'
  | 'more'
  // What happened to a file, and lines to unfold.
  | 'added'
  | 'deleted'
  | 'changed'
  | 'moved'
  | 'unfold'
  | 'unfold-up'
  | 'unfold-down'
  | 'licence'
  | 'download'
  | 'history'
  | 'blame'
  | 'sidebar';

/** The symbols that show a state. They bring their own colours. */
export type StateName = 'passed' | 'failed' | 'running' | 'skipped';

/** An icon beside words. It says nothing to a screen reader, so the words have to. */
export function Icon(props: { name: IconName }) {
  return (
    <svg class={['icon', { toward: props.name === 'arrow' }]} aria-hidden="true">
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

const KINDS = {
  dir: ['folder', 'Directory'],
  file: ['file', 'File'],
  program: ['program', 'Program'],
  link: ['link', 'Symbolic link'],
  submodule: ['submodule', 'Submodule'],
} as const;

/** What an entry of a directory is. Only what is not a plain file or directory is read out. */
export function FileIcon(props: { kind: keyof typeof KINDS }) {
  return (
    <span class={['file-icon', props.kind]}>
      <Icon name={KINDS[props.kind][0]} />
      {props.kind === 'file' || props.kind === 'dir' ? null : (
        <span class="sr">{KINDS[props.kind][1]}: </span>
      )}
    </span>
  );
}
