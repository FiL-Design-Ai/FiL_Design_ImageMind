const editors = new WeakMap<HTMLInputElement, () => void>();

// ComfyUI handles Escape above the input and blurs it. Cancel the focused
// editor before that blur can commit its draft.
if (typeof window !== "undefined") {
  window.addEventListener("keydown", (event) => {
    const input = event.target;
    if (event.key !== "Escape" || event.isComposing || !(input instanceof HTMLInputElement)
        || input.ownerDocument.activeElement !== input) return;
    const cancel = editors.get(input);
    if (!cancel) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    cancel();
  }, true);
}

export function bindNumericEscape(input: HTMLInputElement, cancel: () => void): () => void {
  editors.set(input, cancel);
  return () => {
    if (editors.get(input) === cancel) editors.delete(input);
  };
}
