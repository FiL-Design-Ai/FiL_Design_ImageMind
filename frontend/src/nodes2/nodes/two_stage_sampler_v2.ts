import { defineComponent } from "vue";
import type { NodeModule } from "@/nodes2/nodeRegistry";
import { registerTwoStageSampler } from "@/nodes2/twoStageSamplerRegistration";

// The shared panel attaches directly to the host in both canvas modes.
const StageHost = defineComponent({ render: () => null });

export const twoStageSamplerV2Node: NodeModule = {
  id: "FiLTwoStageSamplerV2",
  register(nodeType) {
    const options = { badges: [{ text: "two-stage", color: "#7aa2f7", text_color: "#0b0e14" }] };
    registerTwoStageSampler(nodeType, StageHost, options.badges);
  },
};
