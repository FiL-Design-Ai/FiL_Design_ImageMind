import type { ComfyLikeWidget, LGraphNode } from "@/types/comfy";

export interface SaveImagePanelController {
  loadState(): void;
  results(rows?: unknown): void;
  dispose(): void;
}

export interface SaveImagePanelState {
  mount(host: HTMLElement): () => void;
}

export function mountSaveImagePanel(
  host: HTMLElement,
  node: LGraphNode,
  widget: ComfyLikeWidget,
  resize: () => void,
): SaveImagePanelController;
