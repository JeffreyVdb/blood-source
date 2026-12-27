/**
 * Dragging with a mouse, a pen or a finger. A mouse drags as soon as it moves. A finger scrolls,
 * unless it rests for a moment first or begins at a grip. What is dragged is a copy that follows
 * the pointer; the page moves the thing itself to where it would land, so its place is always
 * plain to see.
 */

/** So far a mouse moves until it is no click. */
const FAR = 5;
/** So long a finger rests, and so far it may tremble meanwhile. */
const REST_MS = 350;
const TREMBLE = 10;
/** How near to an edge the scrolling begins, and how fast it is at most, in pixels a frame. */
const EDGE = 64;
const FASTEST = 18;
const LAND_MS = 180;

/** The middle of what is dragged, on the screen. */
export interface At {
  x: number;
  y: number;
}

export interface Dragging {
  /** What the copy is made of, if something under the pointer can be dragged now. */
  find: (target: Element) => HTMLElement | undefined;
  /** It was picked up. Answers whether that is possible. */
  start: (element: HTMLElement) => boolean;
  /** The middle of the copy, and the pointer. */
  over: (middle: At, pointer: At) => void;
  /** It was let go. Answers where it lies now, for the copy to go to. */
  drop: () => Element | undefined;
  cancel: () => Element | undefined;
  /** What scrolls when the pointer is near its edge. */
  scrollers: (at: At) => { element: Element; way: 'x' | 'y' }[];
}

/** Listens to pointers on `root`, which stays where it is whatever moves in it. Returns how to stop. */
export function listenForDrags(root: HTMLElement, on: Dragging): () => void {
  let end: (() => void) | undefined;

  const down = (event: PointerEvent) => {
    if (end || !event.isPrimary || event.button !== 0) return;
    const target = event.target as Element;
    const isGrip = Boolean(target.closest('[data-grip]'));
    if (!isGrip && target.closest('button, input, select, textarea, [popover]')) return;
    const element = on.find(target);
    if (element) end = follow(root, on, element, event, isGrip, () => (end = undefined));
  };
  // The browser's own dragging of links would take over.
  const own = (event: Event) => event.preventDefault();
  root.addEventListener('pointerdown', down);
  root.addEventListener('dragstart', own);
  return () => {
    end?.();
    root.removeEventListener('pointerdown', down);
    root.removeEventListener('dragstart', own);
  };
}

/** One pointer from when it goes down until it leaves. Returns how to give up. */
function follow(
  root: HTMLElement,
  on: Dragging,
  element: HTMLElement,
  first: PointerEvent,
  isGrip: boolean,
  ended: () => void,
): () => void {
  const box = element.getBoundingClientRect();
  const begin = { x: first.clientX, y: first.clientY };
  const now = { ...begin };
  const isMouse = first.pointerType === 'mouse' || isGrip;
  const stop = new AbortController();
  let copy: HTMLElement | undefined;
  let frame = 0;
  let rest: ReturnType<typeof setTimeout> | undefined;

  const middle = (): At => ({
    x: box.left + box.width / 2 + now.x - begin.x,
    y: box.top + box.height / 2 + now.y - begin.y,
  });
  const show = () => {
    copy?.style.setProperty('translate', `${now.x - begin.x}px ${now.y - begin.y}px`);
  };
  const pickUp = () => {
    // Made before the page changes, because then it is a gap.
    const made = copyOf(element, box);
    if (!on.start(element)) return finish();
    copy = made;
    document.body.append(copy);
    document.documentElement.classList.add('is-dragging');
    document.getSelection()?.removeAllRanges();
    root.setPointerCapture(first.pointerId);
    show();
    frame = requestAnimationFrame(tick);
  };
  const tick = () => {
    // The pointer decides about scrolling, and the middle of the card about its place.
    for (const { element, way } of on.scrollers(now)) scrollNear(element, way, begin, now);
    on.over(middle(), now);
    frame = requestAnimationFrame(tick);
  };
  const finish = (to?: Element) => {
    stop.abort();
    clearTimeout(rest);
    cancelAnimationFrame(frame);
    document.documentElement.classList.remove('is-dragging');
    if (copy) land(copy, to);
    ended();
  };
  const cancel = () => finish(copy && on.cancel());

  const listen = <K extends keyof WindowEventMap>(
    name: K,
    then: (event: WindowEventMap[K]) => void,
    options: AddEventListenerOptions = {},
  ) => window.addEventListener(name, then, { ...options, signal: stop.signal });
  listen('pointermove', (event) => {
    if (event.pointerId !== first.pointerId) return;
    now.x = event.clientX;
    now.y = event.clientY;
    if (copy) return show();
    const far = Math.hypot(now.x - begin.x, now.y - begin.y);
    if (isMouse && far > FAR) pickUp();
    else if (!isMouse && far > TREMBLE) finish();
  });
  listen('pointerup', (event) => {
    if (event.pointerId !== first.pointerId) return;
    if (!copy) return finish();
    noClick();
    on.over(middle(), now);
    finish(on.drop());
  });
  listen('pointercancel', (event) => event.pointerId === first.pointerId && cancel());
  listen('blur', cancel);
  listen(
    'keydown',
    (event) => {
      if (!copy) return;
      event.preventDefault();
      event.stopPropagation();
      if (event.key === 'Escape') cancel();
    },
    { capture: true },
  );
  if (!isMouse) {
    rest = setTimeout(pickUp, REST_MS);
    // A finger that rests opens a menu, and one that moves scrolls. Both would end the dragging. The
    // finger belongs to what it touched first, also when that has left the page.
    listen('contextmenu', (event) => event.preventDefault(), { capture: true });
  }
  const { signal } = stop;
  first.target?.addEventListener(
    'touchmove',
    (event) => copy && event.cancelable && event.preventDefault(),
    { passive: false, signal },
  );
  return cancel;
}

/** Letting go of a link is no click on it. */
function noClick() {
  const stop = (event: Event) => {
    event.preventDefault();
    event.stopPropagation();
  };
  window.addEventListener('click', stop, { capture: true, once: true });
  setTimeout(() => window.removeEventListener('click', stop, { capture: true }));
}

function copyOf(element: HTMLElement, box: DOMRect): HTMLElement {
  const copy = element.cloneNode(true) as HTMLElement;
  for (const one of [copy, ...copy.querySelectorAll('[id]')]) one.removeAttribute('id');
  copy.classList.add('dragged');
  copy.inert = true;
  copy.ariaHidden = 'true';
  for (const name of ['left', 'top', 'width', 'height'] as const) {
    copy.style.setProperty(name, `${box[name]}px`);
  }
  return copy;
}

/** The copy goes to where the thing lies, and is gone. */
function land(copy: HTMLElement, to?: Element) {
  const isStill =
    typeof matchMedia !== 'undefined' && matchMedia('(prefers-reduced-motion:reduce)').matches;
  if (!to || isStill || !copy.animate) return copy.remove();
  const box = to.getBoundingClientRect();
  const x = box.left - (Number.parseFloat(copy.style.left) || 0);
  const y = box.top - (Number.parseFloat(copy.style.top) || 0);
  const way = copy.animate(
    { translate: `${x}px ${y}px`, rotate: '0deg' },
    { duration: LAND_MS, easing: 'cubic-bezier(.16,1,.3,1)' },
  );
  way.onfinish = way.oncancel = () => copy.remove();
}

/** Scrolls by a little, the faster the nearer the pointer is to the edge. Only if it went that way. */
function scrollNear(element: Element, way: 'x' | 'y', begin: At, at: At) {
  const box = element.getBoundingClientRect();
  const [from, to] = way === 'x' ? [box.left, box.right] : [box.top, box.bottom];
  const edge = Math.min(EDGE, (to - from) / 4);
  const speed = (depth: number) => Math.ceil(Math.min(1, depth / edge) * FASTEST);
  let by = 0;
  const went = at[way] - begin[way];
  if (went < -FAR && at[way] < from + edge) by = -speed(from + edge - at[way]);
  else if (went > FAR && at[way] > to - edge) by = speed(at[way] - (to - edge));
  if (by) element.scrollBy(way === 'x' ? { left: by } : { top: by });
}

/** Behind how many of these elements a point lies. They follow each other along the axis. */
export function countBefore(all: readonly Element[], isBefore: (box: DOMRect) => boolean): number {
  let [from, to] = [0, all.length];
  while (from < to) {
    const at = (from + to) >> 1;
    if (isBefore((all[at] as Element).getBoundingClientRect())) from = at + 1;
    else to = at;
  }
  return from;
}
