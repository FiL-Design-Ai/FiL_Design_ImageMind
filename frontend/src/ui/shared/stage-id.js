export const STAGE_V2 = "FiLTwoStageSamplerV2";

export function isStagePreview(node) {
  return node.type === STAGE_V2;
}
