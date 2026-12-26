import { ROUTE_PREFIX } from "@/constants/brand";
import "./modelHoverPreview.css";

export function createModelHoverPreview() {
  let timer: number | undefined;
  let disposeImage: (() => void) | undefined;

  function hide() {
    window.clearTimeout(timer);
    disposeImage?.();
    disposeImage = undefined;
  }

  function show(mode: string, value: string, anchor: HTMLElement, panel = anchor) {
    hide();
    timer = window.setTimeout(() => {
      if (!anchor.isConnected) return;

      const popup = document.createElement("div");
      popup.className = "fil-combo-hover-preview";
      popup.setAttribute("aria-hidden", "true");
      const image = new Image();
      image.className = "fil-combo-hover-img";
      image.alt = "";
      disposeImage = () => {
        image.onload = null;
        image.removeAttribute("src");
        popup.remove();
      };
      image.onload = () => {
        if (!anchor.isConnected) return;
        const row = anchor.getBoundingClientRect();
        const bounds = panel.getBoundingClientRect();
        const edge = 8;
        const leftRoom = bounds.left - 2 * edge;
        const rightRoom = window.innerWidth - bounds.right - 2 * edge;
        const useLeft = rightRoom < 160 && leftRoom > rightRoom;
        const room = useLeft ? leftRoom : rightRoom;
        const beside = room >= 100;
        const aboveRoom = row.top - 2 * edge;
        const belowRoom = window.innerHeight - row.bottom - 2 * edge;
        const useAbove = belowRoom < 220 && aboveRoom > belowRoom;
        const width = Math.min(160, beside ? room : window.innerWidth - 2 * edge);
        const maxHeight = Math.min(220, beside ? window.innerHeight - 2 * edge : useAbove ? aboveRoom : belowRoom);
        if (width <= 0 || maxHeight <= 2 || !image.naturalWidth) return;

        const height = Math.min(maxHeight, 2 + (width - 2) * image.naturalHeight / image.naturalWidth);
        popup.style.width = `${width}px`;
        popup.style.maxHeight = `${maxHeight}px`;
        image.style.maxHeight = `${maxHeight - 2}px`;
        if (beside) {
          popup.style.top = `${Math.max(edge, Math.min(row.top, window.innerHeight - height - edge))}px`;
          if (useLeft) popup.style.right = `${window.innerWidth - bounds.left + edge}px`;
          else popup.style.left = `${bounds.right + edge}px`;
        } else {
          popup.style.top = `${useAbove ? row.top - height - edge : row.bottom + edge}px`;
          popup.style.left = `${Math.max(edge, Math.min(row.left, window.innerWidth - width - edge))}px`;
        }
        popup.append(image);
        document.body.append(popup);
      };
      image.src = `${ROUTE_PREFIX}/model_preview/${mode}?path=${encodeURIComponent(value)}`;
    }, 120);
  }

  return { show, hide };
}
