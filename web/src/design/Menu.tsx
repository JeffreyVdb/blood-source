import { isRightToLeft } from '../app/language';
import type { JSX } from '@solidjs/web';
import { createUniqueId, onCleanup } from 'solid-js';

const GAP = 6;
const EDGE = 8;

/**
 * A button that opens something small below itself: a list of links and buttons, or a form. The
 * browser closes it on Escape and on a click elsewhere, and gives the focus back. It closes, too,
 * when somebody follows a link in it. With the arrow keys one goes from one control to the next.
 */
export function Menu(props: {
  /** The button: its words and icons, its class, and its name if the words are not enough. */
  button: JSX.Element;
  disabled?: boolean;
  class?: string;
  label?: string;
  title?: string;
  /** `list` for links and buttons below each other. */
  kind?: 'list' | 'panel';
  /** Which edge of the button it is in line with. */
  align?: 'start' | 'end';
  /** Gets a way to close it, for what is not a link. */
  children: JSX.Element | ((close: () => void) => JSX.Element);
  /** Called before it opens and after it has closed, to load what it shows or to forget it. */
  onToggle?: (open: boolean) => void;
  /** Called on hover/focus of the trigger to preload lazy menu content on demand. */
  onWarm?: () => void;
}) {
  const id = createUniqueId();
  let button: HTMLButtonElement | undefined;
  let panel: HTMLElement | undefined;
  const close = () => panel?.hidePopover();
  const move = () => button && panel && place(panel, button, props.align ?? 'start');

  const toggled = (event: ToggleEvent) => {
    const open = event.newState === 'open';
    if (open) {
      move();
      window.addEventListener('resize', move);
      window.addEventListener('scroll', move, { passive: true });
    } else {
      stop();
      props.onToggle?.(false);
    }
  };
  // The browser tells of `toggle` later, and by then somebody may have typed into it.
  const opens = (event: ToggleEvent) => {
    if (event.newState === 'open') props.onToggle?.(true);
  };
  const stop = () => {
    window.removeEventListener('resize', move);
    window.removeEventListener('scroll', move);
  };
  onCleanup(stop);

  const step = (event: KeyboardEvent) => {
    if (props.kind === 'panel' || !panel) return;
    const by = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (!by) return;
    event.preventDefault();
    const all = [...panel.querySelectorAll<HTMLElement>('a[href], button:not(:disabled)')];
    const at = all.indexOf(document.activeElement as HTMLElement);
    all.at(at < 0 ? (by > 0 ? 0 : -1) : (at + by) % all.length)?.focus();
  };
  const openByArrow = (event: KeyboardEvent) => {
    if (event.key !== 'ArrowDown' || !panel) return;
    if (!panel.matches(':popover-open')) panel.showPopover();
    step(event);
  };

  return (
    <>
      <button
        ref={(element) => (button = element)}
        class={props.class ?? 'button quiet'}
        type="button"
        disabled={props.disabled}
        popovertarget={id}
        aria-label={props.label}
        title={props.title}
        onPointerEnter={() => props.onWarm?.()}
        onFocus={() => props.onWarm?.()}
        onKeyDown={openByArrow}
      >
        {props.button}
      </button>
      <div
        ref={(element) => (panel = element)}
        id={id}
        class={['menu', 'sheet', 'float', 'on-serum', props.kind ?? 'list']}
        popover="auto"
        onBeforeToggle={opens}
        onToggle={toggled}
        onKeyDown={step}
        onClick={(event) => (event.target as Element).closest('a[href]') && close()}
      >
        {typeof props.children === 'function' ? props.children(close) : props.children}
      </div>
    </>
  );
}

/**
 * Puts an open panel below a button, or above it where it has more room, inside the window. The
 * policy allows styles set like this.
 */
function place(panel: HTMLElement, button: HTMLElement, align: 'start' | 'end') {
  const at = button.getBoundingClientRect();
  const { width } = panel.getBoundingClientRect();
  const most = document.documentElement.clientWidth - width - EDGE;
  const isAtLeft = (align === 'start') !== isRightToLeft();
  const left = Math.max(EDGE, Math.min(most, isAtLeft ? at.left : at.right - width));
  const above = at.top - GAP - EDGE;
  const below = window.innerHeight - at.bottom - GAP - EDGE;
  const height = panel.scrollHeight + 2;
  const isAbove = above > below && height > below;
  const set = (name: string, value: number) => panel.style.setProperty(name, `${value}px`);
  set('left', left);
  set('top', isAbove ? Math.max(EDGE, at.top - GAP - height) : at.bottom + GAP);
  set('max-height', isAbove ? above : Math.max(200, below));
}
