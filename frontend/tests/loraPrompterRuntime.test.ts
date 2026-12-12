import { describe, expect, it, vi } from "vitest";
import { loraPrompterNode } from "@/nodes2/nodes/lora_prompter";
import { createNode } from "./fakes/comfyHost";

vi.mock("@/nodes2/domWidgetHost", () => ({
  addFilDomWidget: () => null,
  unmountAllFilWidgets: () => {},
}));

interface Registrable {
  prototype: {
    onNodeCreated?: (...args: unknown[]) => unknown;
    onExecuted?: (...args: unknown[]) => unknown;
  };
}

describe("FiL LoRA Prompter runtime triggers", () => {
  it("updates the panel from the trigger string the node actually received", () => {
    const nodeType = { prototype: {} } as Registrable;
    loraPrompterNode.register(nodeType as never, { name: "FiLLoraPrompter" } as never);
    const node = createNode({
      comfyClass: "FiLLoraPrompter",
      id: 1,
      widgets: [
        { name: "prompt", value: "portrait" },
        { name: "triggers", value: "" },
      ],
    });

    nodeType.prototype.onNodeCreated?.call(node);
    nodeType.prototype.onExecuted?.call(node, {
      fil_lora_prompter: [{ triggers: "smoke style, neon eyes" }],
    });

    const state = (node as unknown as {
      _filLoraPrompterState?: { ui: Record<string, unknown> };
    })._filLoraPrompterState;
    expect(state?.ui.runtimeTriggers).toBe("smoke style, neon eyes");
    expect(JSON.stringify(state?.ui)).not.toContain("runtimeTriggers");

    nodeType.prototype.onExecuted?.call(node, { fil_lora_prompter: [{ triggers: "" }] });
    expect(state?.ui.runtimeTriggers).toBe("");
  });
});
