import icons from '../../../../ui/writing.svg?no-inline';

/** The symbols in ui/writing.svg: for writing and for what one does with a text. */
export type WritingIconName =
  | 'heading'
  | 'bold'
  | 'italic'
  | 'code'
  | 'quote'
  | 'list'
  | 'numbers'
  | 'tasks'
  | 'pencil'
  | 'face'
  | 'pin'
  | 'unread'
  | 'unlock'
  | 'bring-back'
  | 'eye'
  | 'attach';

/** Like `<Icon>`, from a file of its own, which only pages with texts load. */
export function WritingIcon(props: { name: WritingIconName }) {
  return (
    <svg class="icon" aria-hidden="true">
      <use href={`${icons}#${props.name}`} />
    </svg>
  );
}
