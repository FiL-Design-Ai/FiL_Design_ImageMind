import profiles from "../../../../data/modelResolutionProfiles.json";

// Python's round() uses ties-to-even. Match ResolutionSelector on half-grid sizes.
function snap(value: number, grid: number) {
  const steps = value / grid;
  const lower = Math.floor(steps);
  return ((steps - lower === 0.5) ? lower + (lower % 2) : Math.round(steps)) * grid;
}

export function modelResolutionSize(profile: string, ratio: string, mp: number) {
  const match = /^\s*([0-9]{1,9})\s*:\s*([0-9]{1,9})\s*$/.exec(ratio);
  const p = profiles[profile as keyof typeof profiles];
  if (!match || !p || !Number.isFinite(mp) || mp < p.min_mp || mp > p.max_mp) return null;
  const w = Number(match[1]);
  const h = Number(match[2]);
  if (w < 1 || h < 1) return null;
  let scale = Math.sqrt(mp * 1024 * 1024 / (w * h));
  if ("max_ratio" in p) {
    if (Math.max(w, h) > p.max_ratio * Math.min(w, h)) {
      return { valid: false, error: `1:${p.max_ratio} – ${p.max_ratio}:1` } as const;
    }
    scale = Math.max(p.min_side / Math.min(w, h), Math.min(scale, p.max_side / Math.max(w, h)));
  }
  let width = snap(w * scale, p.multiple);
  let height = snap(h * scale, p.multiple);
  if ("max_ratio" in p) {
    const short = Math.min(width, height);
    const area = p.max_mp * 1024 * 1024;
    const long = Math.min(Math.max(width, height), short * p.max_ratio,
      Math.floor(area / (short * p.multiple)) * p.multiple);
    [width, height] = w >= h ? [long, short] : [short, long];
  }
  const valid = Math.min(width, height) >= p.min_side && Math.max(width, height) <= p.max_side;
  const longest = Math.max(width, height);
  return { width, height, valid, frame: { width: `${76 * width / longest}px`, height: `${76 * height / longest}px` } };
}
