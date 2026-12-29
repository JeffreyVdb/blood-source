/**
 * Puts text on the clipboard. Browsers have the good way only for https and localhost. A forge in
 * a home network often has neither, so there is the old way too. False if both are refused.
 */
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    return copyTheOldWay(text);
  }
}

function copyTheOldWay(text: string): boolean {
  const before = document.activeElement;
  const area = document.createElement('textarea');
  area.className = 'sr';
  area.value = text;
  // Inside an open dialog or menu, what is outside can't have the focus.
  (before?.closest('dialog, [popover]') ?? document.body).append(area);
  area.select();
  try {
    return document.execCommand('copy');
  } catch {
    return false;
  } finally {
    area.remove();
    if (before instanceof HTMLElement) before.focus({ preventScroll: true });
  }
}
