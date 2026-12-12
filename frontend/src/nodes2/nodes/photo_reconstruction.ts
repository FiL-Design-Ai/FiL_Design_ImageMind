import { NODE_CONTRACTS } from "@/api/contracts";
import type { NodeModule } from "@/nodes2/nodeRegistry";
import { registerStyledNode } from "@/nodes2/nodeStyle";

const contract = NODE_CONTRACTS.FiLPhotoReconstruction;

export const photoReconstructionNode: NodeModule = {
  id: "FiLPhotoReconstruction",
  register(nodeType) {
    registerStyledNode(nodeType, {
      family: contract.family ?? "llm",
      description: contract.description ?? "",
      badges: [{ text: "Gemini", color: "#818cf8" }],
    });
  },
};
