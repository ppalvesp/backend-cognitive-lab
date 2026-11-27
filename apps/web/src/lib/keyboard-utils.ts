export function shouldIgnoreKeyboardShortcut(e: KeyboardEvent): boolean {
  if (e.ctrlKey || e.metaKey || e.altKey) return true;
  if (document.querySelector('[data-testid="command-palette-dialog"]')) {
    return true;
  }
  const target = e.target;
  if (target instanceof HTMLElement) {
    const tag = target.tagName;
    if (
      tag === "INPUT" ||
      tag === "TEXTAREA" ||
      tag === "SELECT" ||
      target.isContentEditable
    ) {
      return true;
    }
  }
  return false;
}
