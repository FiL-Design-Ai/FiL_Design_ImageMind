import { ACTIVE_PALETTE } from "@/styles/brand";
import { createJellyMotion } from "./jelly-motion.js";
import { widgetMotionPreference } from "./widget-motion.js";

const ORIGIN_X = 64;
const ORIGIN_Y = 54;
const WIDTH = ORIGIN_X * 2;
const HEIGHT = 70;
const RESOLUTION = 2;
const MAX_LAG = 35;

const clamp = (value, min, max) => Math.min(max, Math.max(min, value));

// A soft union preserves the outline of each lobe away from their contact.
function fuse(a, b, softness) {
  const overlap = Math.max(0, softness - Math.abs(a - b));
  return Math.min(a, b) - overlap * overlap / (4 * softness);
}

function createLiquidSurface(shape) {
  const canvas = shape.ownerDocument.createElement("canvas");
  canvas.className = "fil-jelly__sally-liquid";
  canvas.width = WIDTH * RESOLUTION;
  canvas.height = HEIGHT * RESOLUTION;
  const context = canvas.getContext("2d");
  if (!context) return null;

  shape.style.background = "none";
  shape.style.setProperty("--shape-x", `${ORIGIN_X}px`);
  shape.style.setProperty("--shape-y", `${ORIGIN_Y}px`);
  Object.assign(canvas.style, { position: "absolute", inset: "0", width: "100%", height: "100%" });
  canvas.setAttribute("aria-hidden", "true");
  shape.prepend(canvas);

  const bitmap = context.createImageData(canvas.width, canvas.height);
  const pixels = bitmap.data;
  let lastAccent;
  function tint() {
    const hex = ACTIVE_PALETTE.accent;
    if (lastAccent === hex) return;
    lastAccent = hex;
    const rgb = Number.parseInt(hex.slice(1), 16);
    for (let i = 0; i < pixels.length; i += 4) {
      pixels[i] = rgb >> 16;
      pixels[i + 1] = (rgb >> 8) & 255;
      pixels[i + 2] = rgb & 255;
    }
  }

  let previousArea;
  return (halfWidth, halfHeight, dropX, dropY, dropRadius, lift) => {
    tint();
    const inset = 4;
    const left = Math.max(0, Math.floor((ORIGIN_X + Math.min(-halfWidth, dropX - dropRadius) - inset) * RESOLUTION));
    const right = Math.min(canvas.width, Math.ceil((ORIGIN_X + Math.max(halfWidth, dropX + dropRadius) + inset) * RESOLUTION));
    const top = Math.max(0, Math.floor((ORIGIN_Y + Math.min(-halfHeight, dropY - dropRadius) - inset) * RESOLUTION));
    const bottom = Math.min(canvas.height, Math.ceil((ORIGIN_Y + Math.max(halfHeight, dropY + dropRadius) + inset) * RESOLUTION));

    // Include the previous rectangle so the transparent pixels erase its trail.
    const dirtyLeft = Math.min(left, previousArea?.left ?? left);
    const dirtyRight = Math.max(right, previousArea?.right ?? right);
    const dirtyTop = Math.min(top, previousArea?.top ?? top);
    const dirtyBottom = Math.max(bottom, previousArea?.bottom ?? bottom);
    previousArea = { left, right, top, bottom };

    const dropDistance = dropX * dropX + dropY * dropY;
    const useDrop = lift > .08;
    const bridgeRadius = 4.4 + 1.5 * (1 - lift);
    const thumbRadius = Math.min(halfWidth, halfHeight);
    const thumbWidthSquared = halfWidth * halfWidth;
    const thumbHeightSquared = halfHeight * halfHeight;

    for (let y = dirtyTop; y < dirtyBottom; y++) {
      const py = (y + .5) / RESOLUTION - ORIGIN_Y;
      const thumbY = py * py / thumbHeightSquared;
      for (let x = dirtyLeft; x < dirtyRight; x++) {
        const index = (y * canvas.width + x) * 4 + 3;
        if (x < left || x >= right || y < top || y >= bottom) {
          pixels[index] = 0;
          continue;
        }

        const px = (x + .5) / RESOLUTION - ORIGIN_X;
        let distance = (Math.sqrt(px * px / thumbWidthSquared + thumbY) - 1) * thumbRadius;
        if (useDrop) {
          const dx = px - dropX;
          const dy = py - dropY;
          const bulb = Math.sqrt(dx * dx + dy * dy) - dropRadius;
          const along = clamp((px * dropX + py * dropY) / dropDistance, 0, 1);
          const bridgeX = px - along * dropX;
          const bridgeY = py - along * dropY;
          const bridge = Math.sqrt(bridgeX * bridgeX + bridgeY * bridgeY) - bridgeRadius;
          distance = fuse(fuse(distance, bulb, 6), bridge, 7);
        }
        pixels[index] = clamp((.5 - distance * RESOLUTION) * 255, 0, 255);
      }
    }

    context.putImageData(bitmap, 0, 0, dirtyLeft, dirtyTop, dirtyRight - dirtyLeft, dirtyBottom - dirtyTop);
  };
}

function follow(body, target, frequency, duration) {
  const difference = body.position - target;
  const direction = body.velocity + frequency * difference;
  const damping = Math.exp(-frequency * duration);
  body.position = target + (difference + direction * duration) * damping;
  body.velocity = (body.velocity - frequency * direction * duration) * damping;
}

function isStill(body, target, tolerance) {
  if (Math.abs(body.position - target) > tolerance || Math.abs(body.velocity) > tolerance * 23) return false;
  body.position = target;
  body.velocity = 0;
  return true;
}

export function createSallyJellyMotion(rail, shape, number, format = Math.round, preference = widgetMotionPreference(rail)) {
  const drawLiquid = createLiquidSurface(shape);
  if (!drawLiquid) return createJellyMotion(rail, shape, number, format, preference);

  const digits = number.firstElementChild;
  const thumb = { position: 0, velocity: 0 };
  const drop = { position: 0, velocity: 0 };
  const pressure = { position: 0, velocity: 0 };
  let raised = false;
  let value = 0;
  let stepSize = 1;
  let frame = null;
  let lastTime = 0;

  function showValue() {
    const shown = String(format(clamp(value + thumb.position / stepSize, 0, 100)));
    if (digits.textContent !== shown) {
      digits.textContent = shown;
      digits.toggleAttribute("data-tight", shown.length >= 5);
    }
  }

  function paint() {
    const lift = clamp(pressure.position, 0, 1);
    const stretch = 1 + .42 * Math.tanh(Math.abs(thumb.velocity) / 780);
    const size = 13 - lift * 1.25;
    const separation = clamp((drop.position - thumb.position) * lift, -MAX_LAG, MAX_LAG);
    const height = -32 * lift;
    const tilt = 19 * separation / MAX_LAG;
    rail.style.setProperty("--thumb-offset", `${thumb.position.toFixed(2)}px`);
    drawLiquid(size * stretch, size / stretch, separation, height, 11.5 + 4.8 * lift, lift);
    number.style.transform = `translate(-50%, -50%) translate(${separation}px, ${height}px)`
      + ` rotate(${tilt}deg) scale(${.8 + .2 * lift})`;
    showValue();
  }

  function advance(time) {
    let remaining = Math.min(.35, Math.max(0, time - lastTime) / 1000);
    lastTime = Math.max(lastTime, time);
    const target = Number(raised);
    while (remaining > 0) {
      const duration = Math.min(remaining, 1 / 120);
      follow(thumb, 0, raised ? 34 : 27, duration);
      follow(drop, thumb.position, raised ? 18 : 32, duration);
      follow(pressure, target, raised ? 28 : 23, duration);
      remaining -= duration;
    }
    const thumbStill = isStill(thumb, 0, .045);
    const dropStill = isStill(drop, thumb.position, .06);
    const pressureStill = isStill(pressure, target, .004);
    return thumbStill && dropStill && pressureStill;
  }

  function tick(time) {
    const still = advance(time);
    paint();
    frame = still ? null : requestAnimationFrame(tick);
  }

  function start() {
    if (frame !== null) return;
    lastTime = performance.now();
    frame = requestAnimationFrame(tick);
  }

  function stop() {
    if (frame !== null) cancelAnimationFrame(frame);
    frame = null;
  }

  function snap() {
    stop();
    Object.assign(thumb, { position: 0, velocity: 0 });
    Object.assign(drop, { position: 0, velocity: 0 });
    Object.assign(pressure, { position: Number(raised && !preference.disabled), velocity: 0 });
    paint();
  }

  const unsubscribe = preference.subscribe(snap);
  rail.ownerDocument.addEventListener("fil-panel-theme", paint);
  paint();

  return {
    setValue(next) {
      value = next;
      showValue();
    },
    setRaised(next) {
      if (raised === next) return;
      if (frame !== null) advance(performance.now());
      raised = next;
      if (preference.disabled) snap();
      else start();
    },
    move(steps, stepWidth) {
      if (preference.disabled || steps === 0 || stepWidth <= 0) return;
      if (frame !== null) advance(performance.now());
      stepSize = stepWidth;
      const movement = steps * stepSize;
      thumb.position -= movement;
      drop.position -= movement;
      rail.style.setProperty("--thumb-offset", `${thumb.position.toFixed(2)}px`);
      start();
    },
    destroy() {
      stop();
      unsubscribe();
      rail.ownerDocument.removeEventListener("fil-panel-theme", paint);
    },
  };
}
