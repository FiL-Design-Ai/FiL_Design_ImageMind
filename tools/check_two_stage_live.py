"""Run matched Krea two-stage workflows on a local, idle ComfyUI server.

No downloads, server restart or queue interruption. Exports all API workflows
before checking availability, so blocked runs remain reproducible.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import time
import uuid
from pathlib import Path
from urllib.request import Request, urlopen


def request(url, data=None):
    body = None if data is None else json.dumps(data).encode()
    with urlopen(Request(url, data=body, headers={"Content-Type": "application/json"}), timeout=15) as response:
        return json.load(response)


def workflow(kind, seed, resize, percent=20, batch=1):
    prompt = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "Krea2\\RAW\\krea2RawInt8_v10.safetensors", "weight_dtype": "default"}},
        "2": {"class_type": "CLIPLoader", "inputs": {"clip_name": "Krea2\\qwen3vl_4b_fp8_scaled.safetensors", "type": "krea2", "device": "default"}},
        "3": {"class_type": "VAELoader", "inputs": {"vae_name": "Wan2_1_VAE_fp32.safetensors"}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": "A red ceramic cup on a wooden table, soft daylight."}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["2", 0], "text": ""}},
        "6": {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": "Krea2\\krea2_turbo_distill_r256.safetensors", "strength_model": 1.0}},
        "7": {"class_type": "Krea2ModelSampling", "inputs": {"model": ["1", 0], "sampling_mode": "raw_dynamic", "width": 512, "height": 512, "manual_shift": 1.15}},
        "8": {"class_type": "Krea2ModelSampling", "inputs": {"model": ["6", 0], "sampling_mode": "turbo_fixed", "width": 768 if resize else 512, "height": 768 if resize else 512, "manual_shift": 1.15}},
        "9": {"class_type": "EmptyLatentImage", "inputs": {"width": 512, "height": 512, "batch_size": batch}},
    }
    inputs = dict(stage1_model=["7", 0], stage2_model=["8", 0], positive=["4", 0], negative=["5", 0],
                  seed=seed, handoff_percent=percent, stage1_steps=52, stage1_cfg=3.5,
                  stage1_sampler_name="euler", stage1_scheduler="simple", stage2_steps=8,
                  stage2_cfg=1.0, stage2_sampler_name="euler", stage2_scheduler="simple",
                  final_width=768 if resize else 0, final_height=768 if resize else 0, upscale_method="bislerp")
    if kind == "fil":
        inputs.update(latent=["9", 0], vae=["3", 0], preview_method="auto", zero_negative_stage2=True)
        prompt["10"] = {"class_type": "FiLTwoStageSamplerV2", "inputs": inputs}
        image_link = ["10", 3]
        prompt["13"] = {"class_type": "FiLShowAny", "inputs": {"source": ["10", 2], "text": ""}}
    else:
        inputs["latent_image"] = ["9", 0]
        prompt["10"] = {"class_type": "KreaTwoStageSampler", "inputs": inputs}
        prompt["11"] = {"class_type": "VAEDecode", "inputs": {"samples": ["10", 0], "vae": ["3", 0]}}
        image_link = ["11", 0]
    prompt["12"] = {"class_type": "SaveImage", "inputs": {"images": image_link,
                    "filename_prefix": f"two_stage_acceptance/{kind}_{seed}_{int(resize)}_{percent}_{batch}"}}
    return prompt


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8188")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--export-only", action="store_true")
    cfg = parser.parse_args()
    cfg.output.mkdir(parents=True, exist_ok=False)
    cases = [("warmup_fil", "fil", 11, False), ("warmup_upstream", "upstream", 11, False)]
    cases += [(f"{kind}_{seed}_{int(resize)}", kind, seed, resize)
              for resize in (False, True) for seed in (21, 42, 84) for kind in ("fil", "upstream")]
    workflows = {name: workflow(kind, seed, resize) for name, kind, seed, resize in cases}
    workflows["fil_stage2_only"] = workflow("fil", 21, False, percent=0)
    workflows["fil_stage1_only"] = workflow("fil", 21, True, percent=100)
    workflows["fil_batch"] = workflow("fil", 21, False, batch=2)
    workflows["fil_fixed_repeat"] = workflow("fil", 21, False)
    # An all-ones mask exercises the masked sampling path without changing the prompt.
    masked = copy.deepcopy(workflows["fil_21_0"])
    masked["14"] = {"class_type": "SolidMask", "inputs": {"value": 1.0, "width": 512, "height": 512}}
    masked["15"] = {"class_type": "SetLatentNoiseMask", "inputs": {"samples": ["9", 0], "mask": ["14", 0]}}
    masked["10"]["inputs"]["latent"] = ["15", 0]
    workflows["fil_noise_mask"] = masked
    for name, graph in workflows.items():
        (cfg.output / f"{name}.api.json").write_text(json.dumps(graph, indent=2), encoding="utf-8")
    results = []
    result_path = cfg.output / "results.json"
    if cfg.export_only:
        result_path.write_text(json.dumps({"status": "EXPORTED_NOT_RUN", "workflows": list(workflows)}, indent=2), encoding="utf-8")
        return
    import websocket

    try:
        schema = request(cfg.url + "/object_info/FiLTwoStageSamplerV2")["FiLTwoStageSamplerV2"]
        if "no placeholder" not in schema["output_tooltips"][3]:
            raise RuntimeError("Restart ComfyUI to load the hardened sampler before running acceptance.")
        for name, graph in workflows.items():
            queue = request(cfg.url + "/queue")
            if queue["queue_running"] or queue["queue_pending"]:
                raise RuntimeError("ComfyUI queue is busy; no test job was submitted.")
            client_id = str(uuid.uuid4())
            ws_url = cfg.url.replace("http://", "ws://").replace("https://", "wss://")
            socket = websocket.create_connection(ws_url + "/ws?clientId=" + client_id, timeout=15)
            started = time.perf_counter()
            prompt_id = request(cfg.url + "/prompt", {"prompt": graph, "client_id": client_id})["prompt_id"]
            preview_packets = 0
            observed_memory = []
            try:
                while True:
                    history = request(cfg.url + "/history/" + prompt_id)
                    if prompt_id in history:
                        entry = history[prompt_id]
                        break
                    try:
                        event = socket.recv()
                        if isinstance(event, bytes):
                            preview_packets += 1
                    except websocket.WebSocketTimeoutException:
                        pass
                    stats = request(cfg.url + "/system_stats")
                    observed_memory.extend(device.get("torch_vram_total", 0) for device in stats.get("devices", []))
            finally:
                socket.close()
            record = {"case": name, "prompt_id": prompt_id, "wall_seconds": time.perf_counter() - started,
                      "preview_packets": preview_packets, "status": entry["status"],
                      "observed_torch_vram_max": max(observed_memory, default=0),
                      "memory_note": "Polled memory, not exact CUDA peak allocation.", "outputs": entry["outputs"]}
            record["image_hashes"] = []
            for output in entry["outputs"].values():
                for image in output.get("images", []):
                    from urllib.parse import urlencode
                    with urlopen(cfg.url + "/view?" + urlencode(image), timeout=30) as response:
                        from io import BytesIO
                        from PIL import Image
                        decoded = Image.open(BytesIO(response.read())).convert("RGB")
                        record["image_hashes"].append(hashlib.sha256(decoded.tobytes()).hexdigest())
            results.append(record)
            result_path.write_text(json.dumps({"status": "IN_PROGRESS", "results": results}, indent=2), encoding="utf-8")
            print(f"{name}: {entry['status']['status_str']}, {record['wall_seconds']:.2f}s, preview={preview_packets}", flush=True)
            if entry["status"]["status_str"] != "success":
                raise RuntimeError(f"Acceptance failed: {name}")
        result_path.write_text(json.dumps({"status": "GENERATED_REVIEW_REQUIRED", "results": results}, indent=2), encoding="utf-8")
    except Exception as exc:
        result_path.write_text(json.dumps({"status": "INCOMPLETE", "reason": str(exc), "results": results}, indent=2), encoding="utf-8")
        raise


if __name__ == "__main__":
    main()
