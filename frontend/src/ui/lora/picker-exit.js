export function watchPickerExit(panel, onDone) {
  const list = panel.querySelector(".fil-combo-list");
  const prefersReducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
  let scrollTop = list?.scrollTop ?? 0;
  let opacity = "0";
  let translate = "none";
  let frame;
  let exit;

  const rememberScroll = () => { scrollTop = list.scrollTop; };
  list?.addEventListener("scroll", rememberScroll, { passive: true });

  // Keep the last painted opening state so an early dismissal reverses smoothly.
  function rememberVisual() {
    if (!panel.isConnected) return;
    ({ opacity, translate } = getComputedStyle(panel));
    if (Number(opacity) < 1) frame = requestAnimationFrame(rememberVisual);
  }
  rememberVisual();

  const detachObserver = new MutationObserver(() => {
    if (panel.isConnected) return;
    detachObserver.disconnect();
    list?.removeEventListener("scroll", rememberScroll);
    cancelAnimationFrame(frame);
    if (prefersReducedMotion.matches || document.documentElement.dataset.filMotion === "off"
      || document.activeElement?.closest(".fil-combo-panel, [data-fil-lora-picker]") || Number(opacity) <= 0) {
      onDone();
      return;
    }

    // Vue closes immediately and restores focus. Keep only a visual copy while it fades.
    const snapshot = panel.cloneNode(true);
    snapshot.dataset.filLoraPickerExit = "";
    snapshot.inert = true;
    snapshot.setAttribute("aria-hidden", "true");
    snapshot.removeAttribute("role");
    document.body.append(snapshot);
    exit = snapshot;
    const snapshotList = snapshot.querySelector(".fil-combo-list");
    if (snapshotList) snapshotList.scrollTop = scrollTop;

    const direction = panel.dataset.filLoraPicker === "above" ? 7 : -7;
    const animation = snapshot.animate(
      [{ opacity, translate }, { opacity: 0, translate: `0 ${direction}px` }],
      { duration: Math.max(70, 180 * Number(opacity)), easing: "cubic-bezier(.4, 0, .6, 1)", fill: "both" },
    );
    const removeSnapshot = () => {
      snapshot.remove();
      onDone();
    };
    animation.finished.then(removeSnapshot, removeSnapshot);
  });
  detachObserver.observe(document.body, { childList: true });

  return () => {
    detachObserver.disconnect();
    list?.removeEventListener("scroll", rememberScroll);
    cancelAnimationFrame(frame);
    exit?.remove();
  };
}
