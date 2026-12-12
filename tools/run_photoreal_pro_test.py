"""Test generating a truly breathtaking editorial portrait with Krea2 Realism by Stable Yogi."""
import json
import urllib.request
import urllib.error
import time

COMFY_URL = "http://127.0.0.1:8188"

# Elite fashion editorial prompt for DiT Krea2
POSITIVE_PROMPT = """A masterpiece high-fashion editorial photograph of a striking woman, captured from the chest up at eye-level with piercing, unblinking intensity.
Her dark espresso hair is pulled back into a severe, immaculate low ponytail, exposing the sculptural curve of her neck and the sharp architectural collar of her blazer.
Her complexion is breathtakingly real — authentic human skin texture with microscopic visible pores, delicate dermal grain, subtle natural sheen along the cheekbones, and soft organic subsurface scattering where intense light meets deep shadow.
Theatrical chiaroscuro lighting cuts across the frame: sharp, razor-defined diagonal bands of deep black shadow from horizontal venetian blinds alternate with vivid, saturated amber-red and warm incandescent light washing across her cheek, nose bridge, and the inner corners of her eyes.
Her makeup is deliberate and haute couture: eyelids lightly dusted with warm terra-cotta pigment, and her lips coated in a rich, glossy blood-red lacquer that reflects light like polished mirror glass, revealing natural micro-textures of the lips.
She wears large geometric statement earrings made of stacked rectangular gold tiers, each encrusted with pavé-set diamond crystals that catch the key light in sharp, discrete optical glints and prismatic sparkles.
Her attire is an architectural black blazer with structured rigid lapels, tailored in heavyweight textured matte wool crepe with subtle visible fabric weave.
The background is a flat, deep crimson-burgundy studio wall sliced diagonally by the sharp venetian blind shadows.
Shot on Hasselblad H6D-100c with an 85mm f/1.4 prime lens at f/2.2, crisp focus locked onto the moist irises with distinct catchlights, shallow depth of field, sculptural tonal contrast, cinematic color grading, authentic photographic film grain, raw tangible reality."""

NEGATIVE_PROMPT = "smooth plastic doll skin, waxy mannequin, 3d render, cgi, anime, cartoon, airbrushed, digital painting, blurry, deformed eyes, bad anatomy, overexposed, washed out, low contrast"

DETAIL_UPSCALE_PROMPT = """extreme macro detail, ultra-high resolution photography, sharp optical clarity, authentic human skin pores and micro-grain, crisp specular reflections on glossy deep red lips, crystalline facets on diamond jewelry, tactile textured wool fabric weave, Hasselblad 100MP sharpness, 8k uhd"""

def build_workflow(unet_name, vae_name, steps=14, cfg=1.6, denoise=0.36, upscale_scale=2.0):
    return {
        "1": {
            "class_type": "UNETLoader",
            "inputs": {
                "unet_name": unet_name,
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
                "vae_name": vae_name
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
                "sampling_mode": "raw_dynamic",
                "width": 1024,
                "height": 1536,
                "manual_shift": 1.15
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
                "seed": 923841,
                "steps": steps,
                "cfg": cfg,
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
                "scale_by": upscale_scale,
                "tile_size": 1024,
                "overlap": 96,
                "denoise": denoise,
                "steps": 12,
                "cfg": cfg,
                "sampler_name": "euler",
                "scheduler": "simple",
                "seed": 923841,
                "traversal_mode": "Chess",
                "seam_fix_mode": "Half Tile",
                "seam_fix_denoise": 0.20,
                "seam_fix_width": 64,
                "batch_size": 1
            }
        },
        "13": {
            "class_type": "SaveImage",
            "inputs": {
                "images": ["9", 0],
                "filename_prefix": "FiL_Krea2_Pro/01_Base_1024x1536"
            }
        },
        "14": {
            "class_type": "SaveImage",
            "inputs": {
                "images": ["12", 0],
                "filename_prefix": "FiL_Krea2_Pro/02_Ultimate_Upscale_2048x3072"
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
    unet = "Krea2\\realismByStableYogi_v30INT8Q8Extended.safetensors"
    vae = "krea2RealVae_v10.safetensors"
    wf = build_workflow(unet, vae, steps=14, cfg=1.5, denoise=0.38, upscale_scale=2.0)
    res = queue_prompt(wf)
    pid = res["prompt_id"]
    print("Queued prompt ID:", pid)
    result = wait_for_completion(pid)
    print("Outputs:", result.get("outputs", {}))
