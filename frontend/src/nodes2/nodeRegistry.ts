/**
 * Per-node frontend registration modules.
 *
 * Each module exports `{ id, register(nodeType, nodeData) }`.
 * `id` must match the Python `NODE_CLASS_MAPPINGS` key exactly.
 * `register` is called from `beforeRegisterNodeDef` in filExtension.ts.
 */
import type { ComfyNodeData, LGraphNodeType } from "@/types/comfy";
import { seedNode } from "@/nodes2/nodes/seed";
import { providerNode } from "@/nodes2/nodes/provider";
import { scannerNode } from "@/nodes2/nodes/scanner";
import { photoReconstructionNode } from "@/nodes2/nodes/photo_reconstruction";
import { cleanerNode } from "@/nodes2/nodes/cleaner";
import { upscaleNode } from "@/nodes2/nodes/upscale";
import { upscaleSimpleNode } from "@/nodes2/nodes/upscale_simple";
import { tileAssemblyNode } from "@/nodes2/nodes/tile_assembly";
import { ksamplerNode } from "@/nodes2/nodes/ksampler";
import { twoStageSamplerV2Node } from "@/nodes2/nodes/two_stage_sampler_v2";
import { saveImageNode } from "@/nodes2/nodes/save_image";
import { hiresfixNode } from "@/nodes2/nodes/hiresfix";
import { noiseControlNode } from "@/nodes2/nodes/noise_control";
import { decomposerNode } from "@/nodes2/nodes/decomposer";
import { styleMixerNode } from "@/nodes2/nodes/style_mixer";
import { cinemaRigNode } from "@/nodes2/nodes/cinema_rig";
import { colorWizardNode } from "@/nodes2/nodes/color_wizard";
import { switchNode } from "@/nodes2/nodes/switch";
import { datasetForgeNode } from "@/nodes2/nodes/dataset";
import { channelNode } from "@/nodes2/nodes/channel";
import { modelCyclerNode } from "@/nodes2/nodes/model_cycler";
import { loraLoaderNode } from "@/nodes2/nodes/lora_loader";
import { editEncoderNode } from "@/nodes2/nodes/edit_encoder";
import { promptDirectorNode } from "@/nodes2/nodes/prompt_director";
import { prompterNode } from "@/nodes2/nodes/prompter";
import { showAnyNode } from "@/nodes2/nodes/show_any";
import { pauseNode } from "@/nodes2/nodes/pause";
import { krea2TiledDiffusionNode } from "@/nodes2/nodes/krea2_tiled_diffusion";
import { latentUpscaleProNode } from "@/nodes2/nodes/latent_upscale_pro";
import { loraPrompterNode } from "@/nodes2/nodes/lora_prompter";
import { ultimateUpscaleNode } from "@/nodes2/nodes/ultimate_upscale";
import { modelResolutionNode } from "@/nodes2/nodes/model_resolution";

export interface NodeModule {
  id: string;
  register(nodeType: LGraphNodeType, nodeData: ComfyNodeData): void | Promise<void>;
}

const modules: NodeModule[] = [
  seedNode,
  providerNode,
  scannerNode,
  photoReconstructionNode,
  cleanerNode,
  upscaleNode,
  upscaleSimpleNode,
  tileAssemblyNode,
  ksamplerNode,
  twoStageSamplerV2Node,
  saveImageNode,
  hiresfixNode,
  noiseControlNode,
  decomposerNode,
  styleMixerNode,
  cinemaRigNode,
  colorWizardNode,
  switchNode,
  datasetForgeNode,
  channelNode,
  modelCyclerNode,
  loraLoaderNode,
  editEncoderNode,
  promptDirectorNode,
  prompterNode,
  showAnyNode,
  pauseNode,
  krea2TiledDiffusionNode,
  latentUpscaleProNode,
  loraPrompterNode,
  ultimateUpscaleNode,
  modelResolutionNode,
];

export const NODE_MODULES: Record<string, NodeModule> = Object.fromEntries(
  modules.map((nodeModule) => [nodeModule.id, nodeModule]),
);
