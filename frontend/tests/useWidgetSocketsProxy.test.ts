import { describe, it, expect, afterEach } from "vitest";
import { mount } from "@vue/test-utils";
import { defineComponent, h, reactive } from "vue";
import { useWidgetSockets } from "@/composables/useWidgetSockets";
import type { FilNodeState } from "@/nodes2/filState";

/**
 * LiteGraph keeps a node's geometry in a WeakMap keyed by the node object
 * itself (`Gt` in ComfyUI's frontend bundle), and `pos` / `size` are getters
 * that look it up through `this`. Reached through a Vue proxy, `this` is the
 * proxy, which is not the key: the lookup misses and reads zeros.
 */
const geometry = new WeakMap<object, { pos: Float64Array; size: Float64Array }>();

class NodeStub {
  widgets: { name: string; y: number }[] = [{ name: "seed", y: 0 }];
  inputs: { name: string; link?: number | null }[] = [];

  get pos(): Float64Array {
    return this.geometry().pos;
  }

  get size(): Float64Array {
    return this.geometry().size;
  }

  private geometry() {
    let g = geometry.get(this);
    if (!g) {
      g = { pos: new Float64Array(2), size: new Float64Array(2) };
      geometry.set(this, g);
    }
    return g;
  }
}

function makeNode(): NodeStub {
  const node = new NodeStub();
  geometry.set(node, { pos: new Float64Array([0, 100]), size: new Float64Array([340, 262]) });
  return node;
}

function rectAt(top: number, height: number): DOMRect {
  return { top, height, bottom: top + height, left: 0, right: 0, width: 100, x: 0, y: top, toJSON: () => ({}) } as DOMRect;
}

function installCanvas() {
  const canvas = document.createElement("canvas");
  document.body.appendChild(canvas);
  (globalThis as unknown as { app: unknown }).app = { canvas: { canvas, ds: { scale: 1, offset: [0, 0] } } };
}

afterEach(() => {
  document.body.innerHTML = "";
  delete (globalThis as { app?: unknown }).app;
});

describe("a field whose root renders with display: contents", () => {
  it("anchors the dot to the box inside the root, which has no box of its own", () => {
    // FilNumberInput without a label is `display: contents`, so the element a
    // ref hands over has no box. The field is the child box inside it.
    installCanvas();
    const node = makeNode();
    const state = reactive({}) as unknown as FilNodeState;
    Object.defineProperty(state, "node", { value: node, enumerable: false, configurable: true });

    const Panel = defineComponent({
      setup() {
        const sockets = useWidgetSockets(state, ["seed"]);
        return () =>
          h("div", { class: "fil-vue-host" }, [
            h("div", {
              style: "display: contents",
              ref: (el: unknown) => {
                if (!el) return;
                const field = (el as HTMLElement).firstElementChild as HTMLElement;
                field.getBoundingClientRect = () => rectAt(200, 24);
                sockets.setFieldEl("seed", el);
              },
            }, [h("div", { class: "fil-w-num-wrap" })]),
          ]);
      },
    });

    const wrapper = mount(Panel);
    document.body.appendChild(wrapper.element);
    (node as unknown as { _filSyncWidgetSockets: () => void })._filSyncWidgetSockets();
    expect(node.widgets[0].y).toBe(102);
    wrapper.unmount();
  });
});

describe("widget sockets read the node through the panel's reactive state", () => {
  it("anchors the dot from the real node geometry, not the zeros a proxy reads", () => {
    // The node sits at canvas y 100 and its seed field is centred at 212, so
    // the dot belongs on row 102. Through a proxy `pos` reads 0 and the row
    // comes out at 202.
    installCanvas();
    const node = makeNode();
    const rawState = {} as Record<string, unknown>;
    Object.defineProperty(rawState, "node", { value: node, enumerable: false, configurable: true });
    const state = reactive(rawState) as unknown as FilNodeState;

    const Panel = defineComponent({
      setup() {
        const sockets = useWidgetSockets(state, ["seed"]);
        return () =>
          h("div", { class: "fil-vue-host" }, [
            h("div", {
              ref: (el: unknown) => {
                if (!el) return;
                (el as HTMLElement).getBoundingClientRect = () => rectAt(200, 24);
                sockets.setFieldEl("seed", el);
              },
            }),
          ]);
      },
    });

    const wrapper = mount(Panel, { attachTo: document.body });
    expect(node.widgets[0].y).toBe(102);
    wrapper.unmount();
  });
});
