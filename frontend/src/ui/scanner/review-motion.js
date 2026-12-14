const EASE_OUT = "cubic-bezier(.22, 1, .36, 1)";
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

export function reviewMotionEnabled() {
  return !reducedMotion.matches && document.documentElement.dataset.filMotion !== "off";
}

export function createEvidenceMotion({ box, label }) {
  let outlineMotion;
  let labelMotion;

  function cancel() {
    outlineMotion?.cancel();
    labelMotion?.cancel();
  }

  function clear() {
    cancel();
    box.hidden = label.hidden = true;
  }

  function move(region, text, mode) {
    if (!region) {
      clear();
      return;
    }

    const enabled = mode && reviewMotionEnabled();
    const previous = enabled && !box.hidden ? box.getBoundingClientRect() : null;
    const opacity = previous ? Number(getComputedStyle(box).opacity) : 0;
    cancel();

    const [x, y, right, bottom] = region;
    for (const [name, value] of Object.entries({ x, y, w: right - x, h: bottom - y })) {
      box.style.setProperty("--" + name, value / 10 + "%");
    }
    label.style.left = x / 10 + "%";
    label.style.top = y / 10 + "%";
    label.textContent = text;
    box.hidden = label.hidden = false;
    if (!enabled) return;

    const target = box.getBoundingClientRect();
    const canMove = previous?.width && previous.height && target.width && target.height;
    const origin = canMove
      ? "translate(" + (previous.left - target.left) + "px, " + (previous.top - target.top) + "px) scale(" + previous.width / target.width + ", " + previous.height / target.height + ")"
      : "none";
    const start = { opacity, transform: origin };
    const end = { opacity: 1, transform: "none" };
    const fadeHere = mode === "fade" && canMove;
    outlineMotion = box.animate(fadeHere
      ? [start, { ...start, opacity: 0, offset: .32 }, { ...end, opacity: 0, offset: .33, easing: EASE_OUT }, end]
      : [start, end], {
      duration: mode === "slide" && canMove ? 530 : 360,
      easing: fadeHere ? "linear" : EASE_OUT,
    });
    labelMotion = label.animate(
      [{ opacity: 0, transform: "translateY(3px)" }, { opacity: 1, transform: "none" }],
      { duration: 180, delay: fadeHere ? 120 : 180, fill: "backwards", easing: EASE_OUT },
    );
  }

  return { move, clear };
}
