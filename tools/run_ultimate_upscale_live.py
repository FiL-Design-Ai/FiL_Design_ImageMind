"""Live test script for 👑 FiL Ultimate Upscale with Krea 2 on local ComfyUI.

Generates a base vertical editorial portrait (768x1152) using Krea 2 two-stage sampling,
then upscales to 1536x2304 with FiLUltimateUpscale (DAT-2 + Krea2 tile diffusion, Chess traversal, Half Tile seam fix).
"""
import json
import time
import urllib.request
import urllib.error

COMFY_URL = "http://127.0.0.1:8188"

POSITIVE_PROMPT = """A vertical high-fashion editorial portrait of a striking woman, captured from the chest up with level, unblinking intensity. Her dark hair is pulled back into an immaculate, sleek low ponytail, cleanly exposing the elegant curve of her neck and the structured collar of her garment. Her skin features refined porcelain micro-texture with authentic visible pores, fine skin grain under directional lighting, and soft subsurface scattering glowing along the shadow edges.
Theatrical cinematic lighting casts sharp diagonal bands of deep shadow across her cheekbone and jawline, created by horizontal venetian blind slats. Saturated amber-orange and crimson light illuminates her cheek, nose, and the inner contours of her eyes, while the rest plunges into obsidian black shadows. Her eyelids are subtly washed with warm russet pigment, and her lips are coated in a glossy, deep blood-red lacquer that catches the light like polished glass.
She wears architectural geometric earrings composed of stacked rectangular gold segments, each encrusted with pavé-set reflective diamonds that emit sharp prismatic glints. The left earring catches direct key light. She is dressed in a tailored black blazer with rigid structured lapels and a high neckline, showing the fine weave of premium matte wool crepe.
The background is a flat, deep crimson-maroon studio wall with crisp diagonal shadow bands slicing through the frame. Shot on Hasselblad H6D-100c with an 85mm f/1.4 prime lens, shallow depth of field, razor-sharp focus on the irises, rich tonal contrast, sculptural light and shadow."""

NEGATIVE_PROMPT = "blurry, smooth plastic doll skin, cgi, 3d render, illustration, cartoon, low resolution, deformed eyes, extra fingers, text, watermark, bad anatomy, overexposed"

DETAIL_PROMPT = "ultra-sharp macro texture, authentic visible skin pores, fine natural skin grain, crisp specular highlights on glossy red lips, diamond facets on gold jewelry, crisp fabric weave of tailored blazer, 8k uhd, flawless editorial photography"

def build_workflow():
    return {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {
                "unet_name": "Krea2\\RAW\\krea2RawInt8_v10.safetensors",
                "weight_dtype": "default"
            }
        },
        "2": {
            "class_type": "CLIPLoader",
            "inputs": {
                "clip_name": "Krea2\\qwen3vl_4b_fp8_scaled.safetensors",
                "type": "krea2",
                "device": "default"
            }
        },
        "3": {
            "class_type": "VAELoader",
            "inputs": {
                "vae_name": "qwen_image_vae.safetensors"
            }
        },
        "4": {
            "class_type": "CLIPTextEncode",
            "inputs": {
                "clip": ["2", 0],
                "text": POSITIVE_PROMPT
            }
        },
        "5": {
            "class_type": "CLIPTextEncode",
            "inputs": {
                "clip": ["2", 0],
                "text": NEGATIVE_PROMPT
            }
        },
        "6": {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {
                "model": ["1", 0],
                "lora_name": "Krea2\\krea2_turbo_distill_r256.safetensors",
                "strength_model": 1.0
            }
        },
        "7": {
            "class_type": "Krea2ModelSampling",
            "inputs": {
                "model": ["1", 0],
                "sampling_mode": "raw_dynamic",
                "width": 768,
                "height": 1152,
                "manual_shift": 1.15
            }
        },
        "8": {
            "class_type": "Krea2ModelSampling",
            "inputs": {
                "model": ["6", 0],
                "sampling_mode": "turbo_fixed",
                "width": 768,
                "height": 1152,
                "manual_shift": 1.15
            }
        },
        "9": {
            "class_type": "EmptyLatentImage",
            "inputs": {
                "width": 768,
                "height": 1152,
                "batch_size": 1
            }
        },
        "10": {
            "class_type": "FiLTwoStageSamplerV2",
            "inputs": {
                "stage1_model": ["7", 0],
                "stage2_model": ["8", 0],
                "positive": ["4", 0],
                "negative": ["5", 0],
                "seed": 884102,
                "handoff_percent": 20,
                "stage1_steps": 40,
                "stage1_cfg": 3.5,
                "stage1_sampler_name": "euler",
                "stage1_scheduler": "simple",
                "stage2_steps": 8,
                "stage2_cfg": 1.0,
                "stage2_sampler_name": "euler",
                "stage2_scheduler": "simple",
                "final_width": 0,
                "final_height": 0,
                "upscale_by": 1.0,
                "upscale_method": "bicubic",
                "latent": ["9", 0],
                "vae": ["3", 0],
                "preview_method": "none",
                "zero_negative_stage2": True,
                "settings_mode": "manual",
                "auto_profile": "maximum_detail"
            }
        },
        "11": {
            "class_type": "UpscaleModelLoader",
            "inputs": {
                "model_name": "4xRealWebPhoto_v4_dat2.pth"
            }
        },
        "12": {
            "class_type": "CLIPTextEncode",
            "inputs": {
                "clip": ["2", 0],
                "text": DETAIL_PROMPT
            }
        },
        "13": {
            "class_type": "FiLUltimateUpscale",
            "inputs": {
                "image": ["10", 0],
                "upscale_model": ["11", 0],
                "model": ["8", 0],
                "positive": ["12", 0],
                "negative": ["5", 0],
                "vae": ["3", 0],
                "scale_by": 2.0,
                "tile_size": 1024,
                "overlap": 64,
                "denoise": 0.28,
                "steps": 12,
                "cfg": 2.5,
                "sampler_name": "euler",
                "scheduler": "simple",
                "seed": 884102,
                "traversal_mode": "Chess",
                "seam_fix_mode": "Half Tile",
                "seam_fix_denoise": 0.18,
                "seam_fix_width": 64,
                "batch_size": 1
            }
        },
        "14": {
            "class_type": "SaveImage",
            "inputs": {
                "images": ["10", 0],
                "filename_prefix": "FiL_Krea2_Live/01_Base_768x1152"
            }
        },
        "15": {
            "class_type": "SaveImage",
            "inputs": {
                "images": ["13", 0],
                "filename_prefix": "FiL_Krea2_Live/02_Ultimate_Upscale_1536x2304"
            }
        }
    }

def queue_prompt(workflow):
    data = json.dumps({"prompt": workflow}).encode("utf-8")
    req = urllib.request.Request(f"{COMFY_URL}/prompt", data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        print("HTTP Error 400 detail:", e.read().decode("utf-8"))
        raise

def wait_for_completion(prompt_id):
    print(f"Waiting for prompt {prompt_id} to finish execution...")
    while True:
        try:
            req = urllib.request.Request(f"{COMFY_URL}/history/{prompt_id}")
            with urllib.request.urlopen(req) as resp:
                history = json.loads(resp.read().decode("utf-8"))
                if prompt_id in history:
                    data = history[prompt_id]
                    status = data.get("status", {})
                    if status.get("completed", False):
                        print("Execution completed successfully!")
                        return data
                    if status.get("status_str") == "error":
                        print("Execution finished with error:", status)
                        return data
        except Exception as e:
            print("Poll error:", e)
        time.sleep(2)

if __name__ == "__main__":
    wf = build_workflow()
    print("Submitting workflow to ComfyUI...")
    res = queue_prompt(wf)
    p_id = res.get("prompt_id")
    print(f"Prompt queued! ID: {p_id}")
    history_data = wait_for_completion(p_id)
    outputs = history_data.get("outputs", {})
    for node_id, node_out in outputs.items():
        if "images" in node_out:
            for img in node_out["images"]:
                print(f"Generated Image: {img.get('subfolder')}/{img.get('filename')}")
