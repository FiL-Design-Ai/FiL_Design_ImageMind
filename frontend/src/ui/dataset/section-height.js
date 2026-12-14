const reduced = matchMedia("(prefers-reduced-motion: reduce)");
const motionOn = () => !reduced.matches && document.documentElement.dataset.filMotion !== "off";

export function createSectionHeight() {
  let animation;
  let frame;

  function cancel() {
    cancelAnimationFrame(frame);
    animation?.cancel();
  }

  return {
    change(element, update) {
      const before = element?.offsetHeight;
      cancel();
      update?.();
      if (!before || !motionOn()) return;

      frame = requestAnimationFrame(() => {
        const after = element.offsetHeight;
        if (!after || after === before || !motionOn()) return;
        animation = element.animate(
          [{ height: `${before}px`, overflow: "clip" }, { height: `${after}px`, overflow: "clip" }],
          { duration: 205, easing: "cubic-bezier(.22, 1, .36, 1)" },
        );
      });
    },
    cancel,
  };
}
