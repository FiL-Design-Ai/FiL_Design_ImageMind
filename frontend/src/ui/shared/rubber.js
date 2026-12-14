import {
  motionOn
} from "./preview-select.js";

const groups = ".fil-w-pill,.fil-w-chips,.fil-preview-seed-mode,[data-fil-stage-panel] .seg";
const paths = {
  globe: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M2 12h20M12 2c-5 5-5 15 0 20 5-5 5-15 0-20",
  detail: "M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0M16 16l6 6M6 10h8m-4-4v8",
  tiny: "M4 12h8",
  short: "M4 9h12M4 15h8",
  normal: "M4 6h16M4 12h12M4 18h16",
  detailed: "M3 4h18M3 9h15M3 14h18M3 19h12",
  ultra: "M3 4h18M3 8h18M3 12h18M3 16h18M3 20h18",
  text: "M3 5h18M3 10h13M3 15h18M3 20h10",
  tags: "M3 3h9l10 10-9 9L3 12zM8 7a1 1 0 1 0 .01 0",
  json: "M9 3H7q-2 0-2 3v3q0 3-3 3 3 0 3 3v3q0 3 2 3h2M15 3h2q2 0 2 3v3q0 3 3 3-3 0-3 3v3q0 3-2 3h-2",
  auto: "M12 2l2.5 7.5L22 12l-7.5 2.5L12 22l-2.5-7.5L2 12l7.5-2.5z",
  manual: "M4 20l1-5L17 3l4 4-12 12zM14 6l4 4",
  trigger: "M13 2 4 14h7l-1 8 10-13h-8z",
  image: "M3 4h18v16H3zM3 17l6-6 5 5 3-3 4 4M15 8h1v1h-1z",
  video: "M3 6h12v12H3zM15 10l6-4v12l-6-4",
  layers: "M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5",
  grid: "M3 3h18v18H3zM3 12h18M12 3v18",
  both: "M4 2h11v13H2V2h2M18 9h4v13H9v-4",
  portrait: "M5 2h14v20H5z",
  landscape: "M2 5h20v14H2z",
  camera: "M2 7h5l2-3h6l2 3h5v13H2zM16 13a4 4 0 1 1-8 0 4 4 0 0 1 8 0",
  dice: "M4 3h16q1 0 1 1v16q0 1-1 1H4q-1 0-1-1V4q0-1 1-1M7 7h.5M12 12h.5M17 17h.5",
  lock: "M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3",
  shuffle: "M3 6h3c5 0 7 12 12 12h3m-3-3 3 3-3 3M3 18h3q2 0 4-3m4-6q2-3 4-3h3m-3-3 3 3-3 3",
  refresh: "M20 9a9 9 0 1 0-2 9M20 3v6h-6",
  box: "M12 2 3 7v10l9 5 9-5V7zM3 7l9 5 9-5M12 12v10",
  file: "M5 2h9l5 5v15H5zM14 2v6h5M9 13h6m-6 4h6",
  target: "M20 12a8 8 0 1 1-16 0 8 8 0 0 1 16 0M12 1v5m0 12v5M1 12h5m12 0h5",
  off: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M6 6l12 12",
  on: "M4 12l5 5L20 6",
  plus: "M12 3v18M3 12h18",
  chip: "M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3",
  gpu: "M2 5h20v13H2zM5 18v3h10v-3M16 11.5a3 3 0 1 1-6 0 3 3 0 1 1 6 0M5 9v5",
  eye: "M2 12Q12 -3 22 12Q12 27 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0",
  tune: "M3 6h6m4 0h8M3 12h11m4 0h3M3 18h3m4 0h11M9 4h4v4H9zM14 10h4v4h-4zM6 16h4v4H6z",
  color: "M12 2Q5 10 5 15a7 7 0 1 0 14 0Q19 10 12 2Z",
};
const icons = Object.fromEntries(Object.entries(paths).map(([name, d]) => [name,
  'url("data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="' + d + '"/></svg>') + '")'
]));
const aliases = {
  detail: 'detail',
  tiny: 'tiny',
  short: 'short',
  normal: 'normal',
  detailed: 'detailed',
  ultra: 'ultra',
  'горизонтальные': 'landscape',
  'вертикальные': 'portrait',
  'быстрая': 'trigger',
  'умная': 'layers',
  'новый кадр': 'camera',
  'правка фото': 'manual',
  'пресет': 'tune',
  'сборка': 'trigger',
  'через llm': 'auto',
  match: 'color',
  exact: 'target',
  develop: 'tune',
  reimagine: 'auto',
  english: 'globe',
  русский: 'globe',
  '中文': 'globe',
  en: 'globe',
  ru: 'globe',
  text: 'text',
  tags: 'tags',
  json: 'json',
  auto: 'auto',
  manual: 'manual',
  'trigger only': 'trigger',
  latent: 'layers',
  latents: 'layers',
  pixel: 'grid',
  both: 'both',
  landscape: 'landscape',
  portrait: 'portrait',
  'new shot': 'camera',
  'edit image': 'manual',
  preset: 'tune',
  direct: 'trigger',
  'llm rewrite': 'auto',
  'same seed': 'refresh',
  own: 'dice',
  random: 'shuffle',
  fixed: 'lock',
  cpu: 'chip',
  gpu: 'gpu',
  'diffusion models': 'box',
  checkpoints: 'file',
  fast: 'trigger',
  'smart fusion': 'layers',
  vision: 'eye',
  'manual tiles': 'grid',
  'vram profile': 'gpu',
  'match overlap means': 'color',
  none: 'off',
  on: 'on',
  off: 'off',
  append: 'plus',
  overwrite: 'refresh',
  png: 'image',
  jpg: 'file',
  natural: 'text',
  hybrid: 'layers',
  'two-stage': 'layers',
  center: 'target',
  entropy: 'auto',
  kohya: 'layers',
  flat: 'grid',
  canny: 'image',
  image: 'image',
  video: 'video',
  'авто': 'auto',
  'вручную': 'manual',
  'текст': 'text',
  'теги': 'tags',
  'горизонтальная': 'landscape',
  'вертикальная': 'portrait',
  'свой': 'dice',
  'выкл': 'off',
  'вкл': 'on'
};
const active = b => b.matches('.active,.on,[aria-pressed=true],[aria-checked=true]');

function decorate(b) {
  const raw = b.textContent.trim();
  let text = raw.replace(/^[^\p{L}\p{N}]+/u, '').trim();
  if (/^DiT Image/i.test(text)) text = 'Image';
  if (/^Video \(/i.test(text)) text = 'Video';
  const icon = icons[aliases[text.toLowerCase()]];
  if (icon) b.style.setProperty('--fil-rubber-icon', icon);
  else b.style.removeProperty('--fil-rubber-icon');
  b.toggleAttribute('data-fil-rubber-icon', !!icon);
  if (text !== raw && text && icon) b.dataset.filRubberText = text;
  else delete b.dataset.filRubberText;
}

function attach(group) {
  let frame, drag, ignore = false,
    previous, ready = false;
  const controller = new AbortController();
  const signal = controller.signal;
  const items = () => Array.from(group.children).filter(el => el.matches('button,[role=radio]') && !el.hidden);

  function place(x, w, snap = false) {
    if (previous === x && !drag && group.style.getPropertyValue('--rb-w') === w + 'px' && group.style.getPropertyValue('--rb-end') === (group.clientWidth - x - w) + 'px') return;
    group.toggleAttribute('data-rb-left', previous > x);
    group.toggleAttribute('data-rb-snap', snap || !motionOn());
    group.style.setProperty('--rb-x', x + 'px');
    group.style.setProperty('--rb-w', w + 'px');
    group.style.setProperty('--rb-end', (group.clientWidth - x - w) + 'px');
    previous = x;
  }

  function align() {
    if (drag || !group.offsetWidth) return;
    const buttons = items(),
      b = buttons.find(active);
    if (!b || buttons.length < 2 || buttons.length > (group.closest('.fil-review-scanner') ? 5 : 4) || buttons.some(e => e.offsetTop !== b.offsetTop)) {
      group.removeAttribute('data-fil-rubber');
      previous = undefined;
      ready = false;
      return;
    }
    if (!ready) {
      group.dataset.filRubber = '';
      buttons.forEach(decorate);
    }
    group.style.setProperty('--rb-y', b.offsetTop + 'px');
    group.style.setProperty('--rb-h', b.offsetHeight + 'px');
    place(b.offsetLeft, b.offsetWidth, !ready);
    ready = true;
  }

  function schedule() {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(align)
  }
  const ro = new ResizeObserver(schedule);
  ro.observe(group);
  const mo = new MutationObserver(changes => {
    if (changes.some(m => m.type !== 'attributes')) ready = false;
    schedule()
  });
  mo.observe(group, {
    subtree: true,
    childList: true,
    characterData: true,
    attributes: true,
    attributeFilter: ['class', 'aria-pressed', 'aria-checked', 'hidden', 'disabled']
  });

  function move(e) {
    if (!drag || e.pointerId !== drag.id) return;
    const dx = (e.clientX - drag.start) * group.offsetWidth / group.getBoundingClientRect().width;
    if (!drag.moved && Math.abs(dx) < 4) return;
    if (!drag.moved) {
      drag.moved = true;
      group.dataset.rbDrag = ''
    }
    const buttons = items(),
      first = buttons[0],
      last = buttons.at(-1);
    const x = Math.min(last.offsetLeft + last.offsetWidth - drag.width, Math.max(first.offsetLeft, drag.left + dx));
    const tail = Math.min(24, Math.abs(dx) * .42);
    place(dx > 0 ? x - tail : x, drag.width + tail);
    drag.center = drag.left + drag.width / 2 + dx;
  }
  group.addEventListener('pointerdown', e => {
    ignore = false;
    if (!ready || e.button !== 0 || !e.isPrimary) return;
    const b = e.target.closest('button,[role=radio]');
    if (!b || b.disabled || !active(b)) return;
    b.setPointerCapture(e.pointerId);
    drag = {
      id: e.pointerId,
      start: e.clientX,
      left: b.offsetLeft,
      width: b.offsetWidth
    };
  }, {
    signal
  });
  group.addEventListener('pointermove', move, {
    signal
  });

  function end(e) {
    if (!drag || e.pointerId !== drag.id) return;
    const d = drag;
    drag = null;
    if (!d.moved) {
      schedule();
      return
    }
    delete group.dataset.rbDrag;
    ignore = true;
    if (e.type === 'pointerup') {
      const distance = b => Math.abs(b.offsetLeft + b.offsetWidth / 2 - d.center);
      const target = items().filter(b => !b.disabled).sort((a, b) => distance(a) - distance(b))[0];
      if (target && !active(target)) target.click();
    }
    schedule();
  }
  for (const evt of ['pointerup', 'pointercancel', 'lostpointercapture']) group.addEventListener(evt, end, {
    signal
  });
  group.addEventListener('click', e => {
    if (ignore && e.detail) {
      ignore = false;
      e.preventDefault();
      e.stopImmediatePropagation();
      return
    }
    const b = e.target.closest('button,[role=radio]');
    if (ready && b && !b.disabled && !active(b)) {
      place(b.offsetLeft, b.offsetWidth);
      schedule();
    }
  }, {
    signal,
    capture: true
  });
  align();
  return () => {
    controller.abort();
    mo.disconnect();
    ro.disconnect();
    cancelAnimationFrame(frame);
    for (const key of ['data-fil-rubber', 'data-rb-snap', 'data-rb-drag', 'data-rb-left']) group.removeAttribute(key);
    for (const key of ['x', 'w', 'end', 'y', 'h']) group.style.removeProperty('--rb-' + key);
    for (const b of items()) {
      b.removeAttribute('data-fil-rubber-icon');
      delete b.dataset.filRubberText;
      b.style.removeProperty('--fil-rubber-icon')
    }
  }
}
export function attachRubber(host, signal) {
  const live = new Map();

  function sync() {
    for (const [group, dispose] of live)
      if (!host.contains(group)) {
        dispose();
        live.delete(group)
      }
    for (const group of host.querySelectorAll(groups))
      if (!live.has(group)) live.set(group, attach(group))
  }
  const mo = new MutationObserver(sync);
  mo.observe(host, {
    childList: true,
    subtree: true
  });
  sync();
  signal.addEventListener('abort', () => {
    mo.disconnect();
    for (const dispose of live.values()) dispose();
    live.clear()
  }, {
    once: true
  });
}
