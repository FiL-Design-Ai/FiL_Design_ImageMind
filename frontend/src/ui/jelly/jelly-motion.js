import { widgetMotionPreference } from "./widget-motion.js";

const ORIGIN_X = 64;
const ORIGIN_Y = 55;
const LIFT_HEIGHT = 29;
const MAX_TRAIL = 34;

const clamp = (value, min, max) => Math.min(max, Math.max(min, value));

function coordinates(x, y) {
  return `${(ORIGIN_X + x).toFixed(2)} ${(ORIGIN_Y + y).toFixed(2)}`;
}

function contact(oval, angle) {
  const cosine = Math.cos(angle);
  const sine = Math.sin(angle);
  const tangentX = -oval.rx * sine;
  const tangentY = oval.ry * cosine;
  const tangentLength = Math.hypot(tangentX, tangentY);
  return {
    x: oval.x + oval.rx * cosine,
    y: oval.y + oval.ry * sine,
    tx: tangentX / tangentLength,
    ty: tangentY / tangentLength,
  };
}

function outerArc(oval, opening, end) {
  const large = opening < Math.PI / 2 ? 1 : 0;
  return `A ${oval.rx.toFixed(2)} ${oval.ry.toFixed(2)} 0 ${large} 1 ${coordinates(end.x, end.y)}`;
}

// Match the tangents at each end of the bridge to keep both lobes rounded.
function bridge(from, to) {
  const reach = Math.min(12, Math.hypot(to.x - from.x, to.y - from.y) * .66);
  const first = coordinates(from.x + from.tx * reach, from.y + from.ty * reach);
  const second = coordinates(to.x - to.tx * reach, to.y - to.ty * reach);
  return `C ${first} ${second} ${coordinates(to.x, to.y)}`;
}

function jellyOutline(base, bulb) {
  const distance = Math.hypot(bulb.x, bulb.y);
  const direction = Math.atan2(bulb.y, bulb.x);
  const baseRadius = 1 / Math.hypot(Math.cos(direction) / base.rx, Math.sin(direction) / base.ry);
  const protrusion = distance + bulb.rx - baseRadius;
  if (distance < .02 || protrusion <= .02) {
    const right = { x: base.rx, y: 0 };
    const left = { x: -base.rx, y: 0 };
    return `M ${coordinates(right.x, 0)} ${outerArc(base, Math.PI / 2, left)}`
      + ` ${outerArc(base, Math.PI / 2, right)} Z`;
  }

  // Start at the circles' intersection while the drop emerges. As the gap
  // opens, move the contact points outward to leave a soft, narrow neck.
  const transition = clamp(protrusion / Math.min(baseRadius, bulb.rx), 0, 1);
  const blend = transition * transition * (3 - 2 * transition);
  const baseAngle = Math.acos(clamp(
    (distance ** 2 + baseRadius ** 2 - bulb.rx ** 2) / (2 * distance * baseRadius), -1, 1,
  ));
  const bulbAngle = Math.acos(clamp(
    (distance ** 2 + bulb.rx ** 2 - baseRadius ** 2) / (2 * distance * bulb.rx), -1, 1,
  ));
  const baseOpening = baseAngle + (.94 - baseAngle) * blend;
  const bulbOpening = bulbAngle + (.99 - bulbAngle) * blend;
  const baseStart = contact(base, direction + baseOpening);
  const baseEnd = contact(base, direction - baseOpening);
  const bulbStart = contact(bulb, direction + Math.PI + bulbOpening);
  const bulbEnd = contact(bulb, direction + Math.PI - bulbOpening);

  return `M ${coordinates(baseStart.x, baseStart.y)} ${outerArc(base, baseOpening, baseEnd)}`
    + ` ${bridge(baseEnd, bulbStart)} ${outerArc(bulb, bulbOpening, bulbEnd)}`
    + ` ${bridge(bulbEnd, baseStart)} Z`;
}

function paint(rail, shape, number, lift, thumb, drop) {
  const amount = clamp(lift, 0, 1.06);
  const offset = clamp(drop.position - thumb.position, -MAX_TRAIL, MAX_TRAIL) * amount;
  const stretch = 1 + Math.min(Math.abs(thumb.velocity) / 1500, .38);
  const baseRadius = 13 - amount;
  const bulbRadius = 12 + 4 * amount;
  const base = { x: 0, y: 0, rx: baseRadius * stretch, ry: baseRadius / stretch };
  const bulb = { x: offset, y: -LIFT_HEIGHT * amount, rx: bulbRadius, ry: bulbRadius };

  rail.style.setProperty("--thumb-offset", `${thumb.position.toFixed(2)}px`);
  shape.style.clipPath = `path("${jellyOutline(base, bulb)}")`;
  const angle = 20 * offset / MAX_TRAIL;
  number.style.transform = `translate(-50%, -50%) translate(${bulb.x}px, ${bulb.y}px)`
    + ` rotate(${angle}deg) scale(${.8 + .2 * amount})`;
}

// Evaluate the damped spring over the elapsed time. The trajectory stays the
// same when pointer events arrive in bursts or the graph misses a frame.
function advanceSpring(spring, target, elapsed) {
  const { position, velocity, decay, frequency, tolerance } = spring;
  const displacement = position - target;
  const slope = (velocity + decay * displacement) / frequency;
  const cosine = Math.cos(frequency * elapsed);
  const sine = Math.sin(frequency * elapsed);
  const damping = Math.exp(-decay * elapsed);
  const wave = displacement * cosine + slope * sine;
  const nextPosition = wave * damping;
  const nextVelocity = (frequency * (slope * cosine - displacement * sine) - decay * wave) * damping;
  const settled = Math.abs(nextPosition) < tolerance
    && Math.abs(nextVelocity) < tolerance * frequency;
  spring.position = settled ? target : target + nextPosition;
  spring.velocity = settled ? 0 : nextVelocity;
  return settled;
}

export function createJellyMotion(rail, shape, number, format = Math.round, preference = widgetMotionPreference(rail)) {
  const digits = number.firstElementChild;
  const lift = { position: 0, velocity: 0, decay: 12, frequency: 16, tolerance: .006 };
  const thumb = { position: 0, velocity: 0, decay: 25, frequency: 17, tolerance: .075 };
  const drop = { position: 0, velocity: 0, decay: 12, frequency: 17, tolerance: .075 };
  let targetLift = 0;
  let value = 0;
  let pixelsPerStep = 1;
  let frame = null;
  let lastTime = 0;

  shape.style.setProperty("--shape-x", `${ORIGIN_X}px`);
  shape.style.setProperty("--shape-y", `${ORIGIN_Y}px`);
  paint(rail, shape, number, 0, thumb, drop);

  function showValue() {
    const displayed = String(format(clamp(value + thumb.position / pixelsPerStep, 0, 100)));
    if (digits.textContent !== displayed) digits.textContent = displayed;
  }

  function advance(time) {
    const elapsed = Math.max(0, time - lastTime) / 1000;
    lastTime = Math.max(lastTime, time);
    const liftSettled = advanceSpring(lift, targetLift, elapsed);
    const thumbSettled = advanceSpring(thumb, 0, elapsed);
    if (liftSettled && targetLift === 0 && thumbSettled) {
      drop.position = 0;
      drop.velocity = 0;
      return true;
    }
    const dropSettled = advanceSpring(drop, thumb.position, elapsed);
    return liftSettled && thumbSettled && dropSettled;
  }

  function tick(time) {
    const settled = advance(time);
    paint(rail, shape, number, lift.position, thumb, drop);
    showValue();
    frame = settled ? null : requestAnimationFrame(tick);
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
    for (const spring of [lift, thumb, drop]) {
      spring.position = 0;
      spring.velocity = 0;
    }
    lift.position = preference.disabled ? 0 : targetLift;
    paint(rail, shape, number, lift.position, thumb, drop);
    showValue();
  }

  const unsubscribe = preference.subscribe(snap);

  return {
    setValue(next) {
      value = next;
      showValue();
    },
    setRaised(raised) {
      const next = Number(raised);
      if (next === targetLift) return;
      if (frame !== null) advance(performance.now());
      targetLift = next;
      if (preference.disabled) snap();
      else start();
    },
    move(steps, stepWidth) {
      if (preference.disabled || steps === 0 || stepWidth <= 0) return;
      if (frame !== null) advance(performance.now());
      // Rebase both offsets when the input changes so neither lobe jumps.
      pixelsPerStep = stepWidth;
      const delta = steps * pixelsPerStep;
      thumb.position -= delta;
      drop.position -= delta;
      rail.style.setProperty("--thumb-offset", `${thumb.position.toFixed(2)}px`);
      start();
    },
    destroy() {
      stop();
      unsubscribe();
    },
  };
}
