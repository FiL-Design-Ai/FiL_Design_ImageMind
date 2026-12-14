export interface MotionPreference {
  readonly disabled: boolean;
  subscribe(update: () => void): () => void;
}
export function widgetMotionPreference(element: HTMLElement, followPackSetting?: boolean): MotionPreference;
