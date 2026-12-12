"""Run the same Optic Scanner fixtures against two package snapshots."""
import argparse
import importlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("package", type=Path)
    parser.add_argument("comfy", type=Path)
    parser.add_argument("--check-fixtures", action="store_true")
    parser.add_argument("--provider", choices=("ollama", "google"), default="ollama")
    parser.add_argument("--blind", action="store_true", help="Use images without descriptive text prompts")
    parser.add_argument("--mode", choices=("Hybrid", "Two-Stage"), default="Hybrid")
    cli = parser.parse_args()
    package = cli.package.resolve()
    sys.path[:0] = [str(package.parent), str(cli.comfy.resolve())]
    import comfy.options
    comfy.options.enable_args_parsing(False)
    from comfy.cli_args import args
    args.cpu = True
    import numpy as np
    import torch
    from PIL import Image, ImageDraw, ImageFont
    from skimage import data

    scanner = importlib.import_module(f"{package.name}.nodes.node_scanner")
    models = importlib.import_module(f"{package.name}.common.models")
    timeline = "Timeline (H3)" if "Timeline (H3)" in scanner.MODEL_TYPE_OPTIONS else "MiniMax H3"

    def tensor(image):
        return torch.tensor(np.asarray(image, dtype=np.float32) / 255)[None]

    def frame(kind):
        image = Image.new("RGB", (224, 224), "#e6e5df")
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 145, 224, 224), fill="#d7b897")
        if kind == "helicopter":
            draw.ellipse((130, 99, 188, 136), fill="#ef720f")
            draw.line((165, 99, 165, 79), fill="black", width=3)
            draw.line((127, 79, 201, 79), fill="black", width=4)
            draw.line((174, 122, 211, 105), fill="#ef720f", width=8)
            draw.line((143, 141, 183, 141), fill="black", width=3)
        else:
            for x in ([27, 83] if kind == "cups" else [37]):
                draw.polygon(((x, 150), (x+37, 150), (x+78, 184), (x+64, 194)), fill="#946e50")
                draw.ellipse((x+30, 112, x+54, 145), outline="#a71f27", width=6)
                draw.rounded_rectangle((x, 106, x+37, 155), radius=8, fill="#c8252a")
                draw.ellipse((x, 102, x+37, 114), fill="#7b2529")
        if kind == "card":
            draw.rectangle((149, 177, 213, 210), fill="white")
            draw.text((157, 183), "#42", fill="black", font=ImageFont.truetype("arial.ttf", 20))
        if kind == "video":
            draw.rectangle((117, 22, 215, 136), fill="#7c9eb6")
            for x, y in ((132, 40), (164, 62), (186, 45), (193, 91), (145, 100)):
                draw.line((x, y, x-3, y+10), fill="#ecf3f6", width=3)
        return tensor(image)

    cases = [
        ("portrait", tensor(Image.fromarray(data.astronaut()).resize((224, 224))),
         "Keep the astronaut and original framing.", {}),
        ("card", frame("card"),
         "Preserve the red cup at left, exactly '#42' on the card at lower right, and hard daylight from the left. Do not add a candle.", {}),
        ("batch", torch.cat([frame("cups"), frame("helicopter")]), "", {}),
        ("video", frame("video"), "Static camera. Red cup stays still. Raindrops move down the window.",
         {"model_type": timeline, "video_duration": 8, "video_aspect": "1:1", "video_sound": "Off"}),
    ]
    if cli.provider == "google":
        cases.insert(1, ("coffee", tensor(Image.fromarray(data.coffee()).resize((224, 224))),
                         "Describe the actual objects, count and placement. Preserve the handle direction.", {}))
    if cli.blind:
        cases = [
            ("portrait", tensor(Image.fromarray(data.astronaut())), "", {}),
            ("coffee", tensor(Image.fromarray(data.coffee())), "", {}),
            ("motorcycle", tensor(Image.fromarray(data.stereo_motorcycle()[0])), "", {}),
            ("card", frame("card"), "", {}),
        ]
    if cli.check_fixtures:
        import hashlib
        for label, image, _, _ in cases:
            print(label, hashlib.sha256(image.numpy().tobytes()).hexdigest())
        return
    model = {"ollama": "qwen3-vl:2b-instruct", "google": "gemini-3.5-flash-lite"}[cli.provider]
    config = dict(provider=cli.provider, model=model, temperature=0.2,
                  timeout=60, max_tokens=320 if cli.blind else 240,
                  max_image_side=768 if cli.blind else 224, rate_limit_ms=100)
    get_provider_base_url = models.get_provider_base_url
    with patch.object(scanner.FiLOpticScanner, "hidden", SimpleNamespace(unique_id="scanner-benchmark")), patch.object(
        models, "get_provider_base_url", side_effect=lambda provider: (
            "http://127.0.0.1:11434" if provider == "ollama" else get_provider_base_url(provider)
        )
    ), patch.object(
        scanner.FilProgress, "update"
    ), patch.object(
        scanner._model_client._cache, "get", return_value=None
    ), patch.object(scanner._model_client._cache, "set"):
        for label, image, prompt, extra in cases:
            try:
                out = scanner.FiLOpticScanner.execute(
                    config=config, image=image, prompt=prompt, prompt_mode=cli.mode,
                    detail_level="short", language="en", response_format="text", seed=4817,
                    custom_style="Subtle film grain, keep the source composition and lighting direction.", **extra,
                )
                meta = out.args[2]
                if isinstance(meta, str):
                    meta = json.loads(meta)
                actual_models = {meta.get("actual_model")} - {None}
                for run in meta.get("image_runs", []):
                    actual = run.get("sent_prompt", {}).get("model")
                    if actual:
                        actual_models.add(actual)
                if cli.provider == "google" and actual_models != {model}:
                    raise RuntimeError(f"Expected {model}, got {sorted(actual_models)}")
                result = {"text": out.args[0], "actual_models": sorted(actual_models),
                          "fallback": meta.get("fallback_reason")}
            except Exception as exc:
                result = {"error": str(exc)}
            print(json.dumps({"case": label, "mode": cli.mode, **result}, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    main()
