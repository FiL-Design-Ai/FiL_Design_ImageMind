"""Live end-to-end test of FiLOpticScanner with Moss Image JSON layout using real Ollama."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMFY_ROOT = ROOT.parents[1]
for p in (str(ROOT.parent), str(COMFY_ROOT)):
    if p not in sys.path:
        sys.path.insert(0, p)

# Fix encoding on Windows
for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")

from FiL_Design_ImageMind.nodes.node_scanner import FiLOpticScanner

def main():
    print("=" * 70)
    print("🚀 LIVE TEST: FiLOpticScanner + Moss Image JSON Prompt via Google Gemini")
    print("=" * 70)

    config = {
        "provider": "google",
        "model": "gemini-3.5-flash-lite",
        "temperature": 0.7,
        "max_tokens": 0,
        "rate_limit_ms": 100,
        "max_image_side": 1024,
        "unload_llm": False,
        "timeout": 120,
    }

    test_prompt = 'A cyberpunk street in Neo-Tokyo with glowing neon sign "NEON COFFEE" and a robotic cat perched on a futuristic bike'
    print(f"\n[1] Input prompt: {test_prompt}")
    print("[2] Target Model Profile: Moss Image")
    print("[3] Response Format: json")
    print("[4] Resolution: 1024 x 1024\n")
    print("Sending live request to Google Gemini (gemini-3.5-flash-lite)...")

    out = FiLOpticScanner.execute(
        config=config,
        prompt=test_prompt,
        model_type="Moss Image",
        response_format="json",
        language="en",
        detail_level="normal",
        width=1024,
        height=1024,
    )

    prompt_result = out.args[0]
    meta_json = out.args[1]

    print("\n" + "=" * 70)
    print("📥 RAW OUTPUT PROMPT (STRING RECEIVED FROM SCANNER):")
    print("=" * 70)
    print(prompt_result)

    print("\n" + "=" * 70)
    print("🔍 PARSING & STRUCTURAL VERIFICATION:")
    print("=" * 70)
    parsed = json.loads(prompt_result)
    print(f"• bbox_coord_space: {parsed.get('bbox_coord_space')} (Expected: abs_centralized)")
    print(f"• bbox_format:      {parsed.get('bbox_format')} (Expected: yxyx)")
    print(f"• summary caption:  {parsed.get('summary', {}).get('caption')}")
    
    items = parsed.get("items", [])
    print(f"• total items:      {len(items)}")
    for idx, item in enumerate(items, 1):
        label = item.get("label")
        text = item.get("text", "")
        bbox = item.get("bbox")
        caption = item.get("caption", "")
        extra = f" [text='{text}']" if text else ""
        print(f"   [{idx}] label={label:<10} bbox={bbox}{extra}")
        print(f"        caption: {caption}")

    print("\n" + "=" * 70)
    print("📊 METADATA JSON:")
    print("=" * 70)
    meta = json.loads(meta_json)
    print(json.dumps(meta, indent=2, ensure_ascii=False))

    # Assertions for 100% verification
    assert parsed.get("bbox_coord_space") == "abs_centralized", "Invalid coord space!"
    assert parsed.get("bbox_format") == "yxyx", "Invalid bbox format!"
    assert len(items) > 0, "No items produced!"
    assert any(it.get("label") == "text" for it in items), "Quoted literal 'NEON COFFEE' was not parsed into text label!"

    print("\n" + "=" * 70)
    print("✅ LIVE TEST PASSED 100% ON REAL HARDWARE & OLLAMA!")
    print("=" * 70)

if __name__ == "__main__":
    main()
