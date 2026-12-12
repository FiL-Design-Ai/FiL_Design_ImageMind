import { onMounted, onUnmounted, shallowRef, toRaw, watch, type Ref } from "vue";
import type { FilNodeState } from "@/nodes2/filState";
import { findFilWidget } from "@/nodes2/util";
import { SCANNER_VIEW_WIDGET } from "@/nodes2/scannerSource";
import type { LGraphNode } from "@/types/comfy";

export function useOpticScannerCardDock(state: FilNodeState, panel: Ref<HTMLElement | null>) {
  const target = shallowRef<HTMLElement>();
  const placement = shallowRef<{ top: string; left: string; width: string }>();
  let resize: ResizeObserver | undefined;
  let mutations: MutationObserver | undefined;
  let frame = 0;

  function measure() {
    const shell = target.value;
    const node = toRaw(state.node) as (LGraphNode & { getOutputPos?(index: number): ArrayLike<number> }) | undefined;
    if (!shell?.offsetWidth || !node?.outputs?.length) return;

    // Keep clearance for input names on the left and metadata_json/dict on the right.
    const leftReserve = 70;
    const available = shell.offsetWidth - leftReserve - 110;
    const vueNode = shell.closest(".lg-node");
    let top: number | undefined;
    if (vueNode) {
      const output = vueNode.querySelector(`[data-slot-key="${CSS.escape(String(node.id))}-out-0"]`);
      const bounds = shell.getBoundingClientRect();
      const dot = output?.getBoundingClientRect();
      if (dot?.height && bounds.width) {
        top = (dot.top + dot.height / 2 - bounds.top) / (bounds.width / shell.offsetWidth) - 6;
      }
    } else {
      const widgetY = findFilWidget(node, SCANNER_VIEW_WIDGET)?.y;
      if (typeof widgetY === "number" && node.pos && node.getOutputPos) {
        top = node.getOutputPos(0)[1] - node.pos[1] - widgetY - 6;
      }
    }
    if (available < 120 || top == null || !Number.isFinite(top) || top > -46) {
      placement.value = undefined;
      return;
    }
    const width = Math.min(184, available);
    const next = {
      top: `${Math.round(top)}px`,
      left: `${Math.round(leftReserve + (available - width) / 2)}px`,
      width: `${width}px`,
    };
    if (next.top !== placement.value?.top || next.left !== placement.value.left || next.width !== placement.value.width) {
      placement.value = next;
    }
  }

  function schedule() {
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      measure();
    });
  }

  onMounted(() => {
    const shell = panel.value?.closest<HTMLElement>(".fil-node-shell");
    if (!shell) return;
    target.value = shell;
    if (typeof ResizeObserver !== "undefined") {
      resize = new ResizeObserver(schedule);
      resize.observe(shell);
    }
    const vueNode = shell.closest(".lg-node");
    if (vueNode && typeof MutationObserver !== "undefined") {
      mutations = new MutationObserver(schedule);
      mutations.observe(vueNode, { childList: true, subtree: true });
      resize?.observe(vueNode);
    }
    schedule();
  });
  watch(() => state.ui.linkVersion, schedule);
  onUnmounted(() => {
    resize?.disconnect();
    mutations?.disconnect();
    if (frame) cancelAnimationFrame(frame);
  });

  return { target, placement };
}
