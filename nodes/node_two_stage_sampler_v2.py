"""ComfyUI registration for Two Stage Sampler V2."""

from ..common.two_stage_node import TwoStageSamplerBase


class FiLTwoStageSamplerV2(TwoStageSamplerBase):
    @classmethod
    def define_schema(cls):
        return cls.build_schema(node_id="FiLTwoStageSamplerV2", display_name="🎲 Two Stage Sampler V2")
