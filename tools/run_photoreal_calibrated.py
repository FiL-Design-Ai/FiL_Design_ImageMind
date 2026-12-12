"""Calibrated studio portrait generation without burned highlights or harsh laser stripes."""
import json
import urllib.request
import urllib.error
import time

COMFY_URL = "http://127.0.0.1:8188"

# Calibrated editorial prompt: soft gobo chiaroscuro, natural porcelain tones, zero burnout
POSITIVE_PROMPT = """A high-fashion vertical studio portrait of an elegant woman, shot at eye-level from the chest up with quiet intensity.
Her dark hair is pulled back into an immaculate, sleek low ponytail, cleanly defining the contour of her neck and the structured collar of her attire.
Refined, natural porcelain skin with delicate micro-texture, fine natural pores, subtle healthy sheen, and smooth tonal gradations.
Atmospheric studio chiaroscuro lighting: a subtle warm directional key light projected through horizontal venetian blinds creates soft, elegant diagonal shadow patterns across her cheekbone and jawline, with natural soft penumbra edges and smooth transitions.
Gentle warm amber warmth softly kisses her nose, lips, and cheek, while the rest melts into smooth, rich shadows with preserved shadow detail and zero clipping.
Haute couture makeup: understated warm terracotta eyeshadow, and lustrous glossy deep berry-red lips with natural lip texture and glassy specular reflections.
Architectural geometric drop earrings composed of tiered rectangular brushed gold segments set with pavé diamonds that catch delicate discrete sparkles.
Tailored black blazer with structured lapels in rich matte wool crepe fabric with visible fine weave.
Background is a deep, smooth matte crimson studio backdrop with soft, diffused shadow lines.
Shot on Hasselblad H6D-100c with an 85mm f/1.4 prime lens at f/2.8, beautiful optical depth of field, sharp focus on the dark irises and long eyelashes, exquisite dynamic range, cinematic editorial grading, no burned highlights, natural film color science."""

NEGATIVE_PROMPT = """harsh red glow, burnt highlights, oversaturated, clipped shadows, solarized, neon orange skin, sunburn, harsh zebra stripes, laser lines, burning heater grille, light leak, overexposed, blown out highlights, extreme contrast, plastic doll, cgi, 3d render, cartoon, blurry, deformed eyes"""

DETAIL_UPSCALE_PROMPT = """macro detail, ultra-high resolution photography, sharp optical clarity, authentic human skin pores and micro-grain, crisp specular reflections on glossy deep red lips, crystalline facets on diamond jewelry, tactile textured wool fabric weave, Hasselblad 100MP sharpness, smooth tonal gradations, 8k uhd"""

def build_workflow():
    return {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {
                "unet_name": "Krea2\\realismByStableYogi_v30INT8Q8Extended.safetensors",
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
                "vae_name": "krea2RealVae_v10.safetensors"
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
            "class_type": "Krea2ModelSampling",
            "inputs": {
                "model": ["1", 0],
                "sampling_mode": "manual",
                "width": 1024,
                "height": 1536,
                "manual_shift": 1.05
            }
        },
        "7": {
            "class_type": "EmptyLatentImage",
            "inputs": {
                "width": 1024,
                "height": 1536,
                "batch_size": 1
            }
        },
        "8": {
            "class_type": "KSampler",
            "inputs": {
                "model": ["6", 0],
                "positive": ["4", 0],
                "negative": ["5", 0],
                "latent_image": ["7", 0],
                "seed": 551942,
                "steps": 12,
                "cfg": 1.2,
                "sampler_name": "euler",
                "scheduler": "simple",
                "denoise": 1.0
            }
        },
        "9": {
            "class_type": "VAEDecode",
            "inputs": {
                "samples": ["8", 0],
                "vae": ["3", 0]
            }
        },
        "10": {
            "class_type": "UpscaleModelLoader",
            "inputs": {
                "model_name": "4xRealWebPhoto_v4_dat2.pth"
            }
        },
        "11": {
            "class_type": "CLIPTextEncode",
            "inputs": {
                "clip": ["2", 0],
                "text": DETAIL_UPSCALE_PROMPT
            }
        },
        "12": {
            "class_type": "FiLUltimateUpscale",
            "inputs": {
                "image": ["9", 0],
                "upscale_model": ["10", 0],
                "model": ["6", 0],
                "positive": ["11", 0],
                "negative": ["5", 0],
                "vae": ["3", 0],
                "scale_by": 2.0,
                "tile_size": 1024,
                "overlap": 96,
                "denoise": 0.30,
                "steps": 12,
                "cfg": 1.2,
                "sampler_name": "euler",
                "scheduler": "simple",
                "seed": 551942,
                "traversal_mode": "Chess",
                "seam_fix_mode": "Half Tile",
                "seam_fix_denoise": 0.16,
                "seam_fix_width": 64,
                "batch_size": 1
            }
        },
        "13": {
            "class_type": "SaveImage",
            "inputs": {
                "images": ["9", 0],
                "filename_prefix": "FiL_Krea2_Calibrated/01_Base_1024x1536"
            }
        },
        "14": {
            "class_type": "SaveImage",
            "inputs": {
                "images": ["12", 0],
                "filename_prefix": "FiL_Krea2_Calibrated/02_Ultimate_Upscale_2048x3072"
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
        print("HTTP Error detail:", e.read().decode("utf-8"))
        raise

def wait_for_completion(prompt_id):
    print(f"Waiting for prompt {prompt_id}...")
    start = time.time()
    while True:
        try:
            req = urllib.request.Request(f"{COMFY_URL}/history/{prompt_id}")
            with urllib.request.urlopen(req) as resp:
                history = json.loads(resp.read().decode("utf-8"))
                if prompt_id in history:
                    data = history[prompt_id]
                    status = data.get("status", {})
                    if status.get("completed", False):
                        print(f"Completed in {time.time() - start:.1f}s!")
                        return data
                    elif status.get("status_str") == "error":
                        print("Execution failed with error:", data.get("status", {}))
                        return data
        except Exception:
            pass
        time.sleep(2)

if __name__ == "__main__":
    wf = build_workflow()
    res = queue_prompt(wf)
    pid = res["prompt_id"]
    print("Queued prompt ID:", pid)
    result = wait_for_completion(pid)
    print("Outputs:", result.get("outputs", {}))
