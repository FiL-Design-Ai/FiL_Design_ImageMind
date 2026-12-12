"""Live end-to-end verification of all models with Google Gemini (gemini-3.5-flash-lite)."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMFY_ROOT = ROOT.parents[1]
for p in (str(ROOT.parent), str(COMFY_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")

from FiL_Design_ImageMind.nodes.node_scanner import FiLOpticScanner

def test_model(name, model_type, response_format, prompt):
    print("\n" + "=" * 70)
    print(f"🚀 LIVE TEST: {name} (model_type='{model_type}', response_format='{response_format}')")
    print("=" * 70)
    
    config = {
        "provider": "google",
        "model": "gemini-3.5-flash-lite",
        "temperature": 0.7,
        "max_tokens": 0,
        "rate_limit_ms": 200,
        "max_image_side": 1024,
        "unload_llm": False,
        "timeout": 60,
    }

    out = FiLOpticScanner.execute(
        config=config,
        prompt=prompt,
        model_type=model_type,
        response_format=response_format,
        language="en",
        detail_level="normal",
        width=1024,
        height=1024,
    )

    prompt_result = out.args[0]
    meta_json = out.args[1]
    
    print("\n--- GENERATED PROMPT OUTPUT ---")
    print(prompt_result)
    print("\n--- METADATA JSON SUMMARY ---")
    meta = json.loads(meta_json)
    print(f"Target model: {meta.get('model_type')}, format: {meta.get('response_format')}, time: {meta.get('elapsed_seconds'):.2f}s")
    return prompt_result, meta

def main():
    test_prompt = 'A vintage coffee shop at twilight with neon sign "WARM BEANS", rain on window'
    
    # 1. Ideogram 4 (JSON mode)
    p1, m1 = test_model("Ideogram 4 JSON", "Ideogram 4", "json", test_prompt)
    parsed1 = json.loads(p1)
    assert "high_level_description" in parsed1, "Ideogram 4 missing high_level_description"
    assert "style_description" in parsed1, "Ideogram 4 missing style_description"
    assert "compositional_deconstruction" in parsed1, "Ideogram 4 missing compositional_deconstruction"
    print("✅ Ideogram 4 JSON PASSED")

    # 2. FLUX (JSON mode)
    p2, m2 = test_model("FLUX JSON", "FLUX", "json", test_prompt)
    parsed2 = json.loads(p2)
    assert any(k in parsed2 for k in ("scene", "subjects", "style", "lighting")), "FLUX JSON missing core fields"
    print("✅ FLUX JSON PASSED")

    # 3. Moss Image (Text mode)
    p3, m3 = test_model("Moss Image Text", "Moss Image", "text", test_prompt)
    assert isinstance(p3, str) and len(p3) > 50, "Moss Image text prompt too short"
    assert "{" not in p3[:10], "Moss Image text prompt returned raw JSON instead of prose"
    print("✅ Moss Image Text PASSED")

    # 4. SDXL (Generic JSON mode)
    p4, m4 = test_model("SDXL JSON", "SDXL", "json", test_prompt)
    parsed4 = json.loads(p4)
    assert isinstance(parsed4, dict), "SDXL JSON is not a valid dict"
    print("✅ SDXL JSON PASSED")

    # 5. MiniMax H3 (Video timeline blocks)
    p5, m5 = test_model("MiniMax H3 Video", "MiniMax H3", "text", "A sports car drifting through neon wet streets at night")
    assert isinstance(p5, str) and len(p5) > 30, "MiniMax H3 prompt too short"
    print("✅ MiniMax H3 Video PASSED")

    print("\n" + "=" * 70)
    print("🎉 ALL 5 LIVE TESTS COMPLETED AND VERIFIED 100%!")
    print("=" * 70)

if __name__ == "__main__":
    main()
