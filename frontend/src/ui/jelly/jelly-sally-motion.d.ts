import type { MotionPreference } from "./widget-motion.js";
export interface JellyMotion {
  setValue(value: number): void;
  setRaised(raised: boolean): void;
  move(delta: number, stepWidth: number): void;
  destroy(): void;
}
export function createSallyJellyMotion(
  rail: HTMLElement,
  shape: HTMLElement,
  number: HTMLElement,
  format: () => string,
  preference: MotionPreference,
): JellyMotion;
