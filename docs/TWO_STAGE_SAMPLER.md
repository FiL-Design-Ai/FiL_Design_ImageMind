# 🎲 Two-Stage Sampler

Native ComfyUI V3 image sampler in `FiL Design ImageMind/Sampling`.
Adapted from the locally installed Auryg Krea sampler; its MIT notice is
retained in `docs/licenses/Krea-Two-Stage-MIT.txt`. No new Python dependencies.

## Wiring

Connect the base/raw model to `stage1_model`, its compatible turbo/LoRA model
to `stage2_model`, conditioning to `positive`/`negative`, and an empty image
latent to `latent`. Connect the matching VAE to optional `vae`, then connect
the new `image` output directly to Save Image or Preview Image. Alternatively,
connect the final `latent` to a separate VAE Decode and Save Image.
The outputs are `latent`, `stage1_latent`, `report`, `image` in that order
(`image` is index 3). Without a connected VAE,
only the IMAGE branch is blocked with an actionable message; LATENT outputs
continue working. No placeholder image is generated.
The VAE and text encoding must match the models. Krea-specific sampling shift
patches remain an upstream model configuration; this node does not apply them.
The installed Krea `Krea Dual Resolution Selector` can calculate base/final
dimensions from aspect ratio and megapixels; connect its base dimensions to the
latent and Raw sampling setup, and its final dimensions to this sampler. The
`Krea 2 Model Sampling` node already calculates Raw shift from the connected
dimensions and uses the fixed Turbo shift. This reuses Krea's existing nodes
instead of duplicating their model-specific logic.
Both models must use compatible latent properties and conversions. The check
compares channels, dimensions, spatial downscale and representative process_in /
process_out conversions, rather than class names. It does not guarantee arbitrary
checkpoint compatibility: `compatibility_status` explicitly records that limit.
Video, audio and direct handoffs between model families are unsupported.

Stage 2 inherits conditioning unless `stage2_positive` or `stage2_negative`
is connected. At CFG=1, negative conditioning is retained as supplied; enable
`zero_negative_stage2` for upstream-style explicit zero conditioning. Custom
CFG hooks may use this distinction even when ordinary CFG ignores negatives.

## Handoff and resizing

`Stage 1 schedule steps` and `Stage 2 schedule steps` define full schedules,
not numbers of executed steps. `Handoff position` selects the first schedule's
split index. The second schedule starts at exactly the same sigma; `Run report`
gives the actual step counts.
0% runs only stage 2; 100% runs only stage 1 and ignores target size.

Set `settings_mode=auto` to select a valid boundary from the actual model sigma
schedules. `auto_profile` requests 12 (`fast`), 16 (`balanced`) or 20
(`maximum_detail`) total executed steps. The highest default profile is
`maximum_detail`; manual mode remains the default so older saved workflows keep
their endpoint and handoff behavior. Auto sets the Turbo full schedule to 8
steps for Fast/Balanced and 12 for Maximum Details. With `final_width` and `final_height` both 0, Auto scales the input latent by
1x (`fast`), 1.5x (`balanced`) or 2x (`maximum_detail`) while preserving its
aspect ratio. Exact width/height values take priority; one zero dimension
preserves aspect ratio. In Manual, both zero keeps the input size. The report
records `auto_resolution_scale` and the resolved pixel size. Auto selects the nearest valid sigma boundary to its
executed-step budget. A controlled 512→1024 portrait comparison confirmed
visibly finer eyelashes, flyaway hairs and knit texture at 20 executed steps
(10 Raw + 10 Turbo) than 512→768 at 18 steps. The report records requested and
resolved size, selected handoff, schedule lengths and actual stage counts. Auto
applies the Krea 2 defaults (CFG 3.5/1.0, Euler/simple);
`resolved_stage_settings` lists the chosen values. The Raw full schedule remains
adjustable. The Krea selector separately computes dimensions and the Raw
model's resolution-dependent shift when its outputs are connected as described
above. This does not promise universal quality improvement; 2x resolution
substantially increases VRAM use and generation time. Visual review remains
useful for each model and prompt.

A local portrait run at 768x768 RAW base -> 1536x1536 Turbo-LoRA refinement
completed in about 61 seconds with 10 RAW + 9 Turbo steps. ComfyUI's sampled
VRAM headroom fell to about 0.94 GiB on a 12 GiB GPU, so this is an optional
maximum-detail example and may be too close to the memory limit when other GPU
applications are active. A standalone pass with the installed Turbo-distilled
LoRA on the RAW checkpoint produced severe mosaic artifacts; it is not a valid
substitute for the separate official Turbo checkpoint, which is not installed.

Krea 2's reference inference uses the Qwen Image VAE. The example therefore
uses the installed `qwen_image_vae.safetensors` rather than the previously
configured Wan VAE. A same-seed, same-schedule 1536px decode comparison completed
with both VAEs (20 executed steps, identical handoff); they render the same
generation with visible tonal and texture differences. Use the matching Qwen
VAE as the default for Krea 2 rather than treating a mismatched decoder as a
detail enhancer.

With `final_width=final_height=0`, resolution is preserved and stage 2 receives
the partially denoised latent without fresh initial noise. With a changed size,
stage 1 terminates at zero sigma, the clean estimate is resized, and stage 2
adds seeded noise at the handoff sigma. One zero dimension preserves aspect
ratio. Dimensions are rounded to the model's latent grid, and actual latent
dimensions are included in the report. Changing resolution during denoising
can change details; this is not an artifact-free upscale guarantee.

Batch indices, noise masks and other latent metadata are retained. ComfyUI
resizes noise masks while sampling. Spatial conditioning (areas, ControlNet,
reference data) may require corresponding preparation for the final size;
use separate stage 2 conditioning where needed.

`stage1_latent` is the output before resizing. Without resizing it still has
residual noise; decoding it is not a clean first-pass preview. At 0% it is
the original input. At 100% it is also the final output.

The report includes `stage1_latent_state` (input / residual_noise / clean),
full and executed schedule lengths, split indices, total steps, stage sigma
ranges, requested and actual pixel dimensions, latent width/height and
`image_status`. The existing `output_latent_size` array is preserved for old
consumers; the new named size objects remove width/height ambiguity.

Live preview is configured only while preparing each stage's callback. The
previous global ComfyUI method is restored before sampling begins, including
when callback creation fails. A Krea/Wan21 image latent with one temporal frame
is supported in its native shape; multi-frame video is unsupported.

## Live acceptance runner

`tools/check_two_stage_live.py --output <new_directory> --export-only` exports
matched FiL/upstream API workflows using models confirmed on this installation.
Remove `--export-only` to submit them to an idle local ComfyUI after restarting
it with the hardened node. The script refuses a busy queue, never restarts the
server and records failures/partial results. It uses three seeds with and
without resize, single-stage endpoints, batch, noise mask and a fixed-seed repeat.
Saved pixel hashes exclude PNG metadata. Timings include execution of each graph;
polled VRAM is explicitly not an exact CUDA peak measurement. Browser appearance,
quality assessment and precise peak profiling require separate acceptance.

## Validation (2026-10-01)

Targeted Python tests cover the exact sigma boundary, invalid schedules,
noise injection, endpoints, conditioning, masks, batch indices, latent-format
rejection and ComfyUI sample-call arguments. Frontend generation, typechecking,
build and registry checks are also run. Live CPU ComfyUI registration was
verified through `/object_info/FiLTwoStageSampler` with only this worktree loaded.
The temporary server was stopped afterwards.

IMAGE-output follow-up: 60 targeted Python tests passed, including VAE routing
and no-VAE decoding suppression. Frontend build, contract generation and bundle
hash checks passed. A new isolated CPU ComfyUI session with an in-memory database
confirmed `LATENT,LATENT,STRING,IMAGE` and the optional `vae` input through the
live schema endpoint, then was stopped. Actual checkpoint/VAE image generation
remains NOT RUN.

Real checkpoint/GPU generation, visual canvas acceptance, speed and image
quality comparisons are NOT RUN. Test success does not prove those boundaries.
The temporary server also logged an existing ComfyUI database lock; the object
schema endpoint remained available. This was not a clean database smoke.

## Rollback

Original files are preserved under `_backups/2026-10-01_two_stage_211103/`.
The later IMAGE-output change has a separate backup under
`_backups/2026-10-01_two_stage_image_212432/`; restore that snapshot to undo
only image decoding while retaining the three-output sampler.
Copy each backed-up tracked file to the same relative path in the repository,
overwriting only files changed by this task. Restore the entire saved
`frontend/dist` directory as a unit.
Then remove these task-created files to completely undo the feature:

- `common/two_stage_sampling.py`
- `nodes/node_two_stage_sampler.py`
- `common/contracts/nodes/two_stage_sampler.py`
- `frontend/src/nodes2/nodes/two_stage_sampler.ts`
- `tests/test_two_stage_sampler.py`
- `docs/TWO_STAGE_SAMPLER.md`
- `docs/licenses/Krea-Two-Stage-MIT.txt`

Backups are local evidence, not release package contents. The installed
ImageMind copy under `D:/Ai/ComfyUI-Easy-Install/ComfyUI/custom_nodes` was not edited.

## GPU validation limits (2026-10-02)

Live Krea Raw/Turbo generation, Image, resize, batch, mask, preview packets,
and latent continuation without VAE passed. Owner confirmed browser preview works on 2026-10-02.
Full pixel parity with Auryg is not established: matched preview=none gives
4/6 exact pairs; seed 42 differs at both tested sizes. Switching auto/none also
changes some tested outputs. The underlying cause remains unresolved. Keep
preview settings fixed for reproducibility; quality/speed superiority is not claimed.
See TWO_STAGE_HARDENING_RESULTS.md for evidence and open acceptance items.

## Native ComfyUI reference and example

Additional GPU checks on seed42 at 512x512 and 768x768 matched the native
KSamplerAdvanced -> optional LatentUpscale -> SamplerCustom chain exactly,
including stage1 and final latent. Upstream equivalence remains unproven.
Changing only the attention backend to PyTorch did not resolve all differences.

Load `workflows/FiL_Two_Stage_Krea2.json` into ComfyUI as a standard UI workflow.
Its `.api.json` companion is for API execution. The example uses installed Raw
INT8, Turbo distillation LoRA, Qwen3VL FP8 encoder, Qwen Image VAE, a 768x768 RAW base,
Auto Maximum Detail at 1536x1536, 52-step RAW ceiling and preview auto. The
local 768->1536 run completed, but left little VRAM headroom; it is a tested
quality-oriented starting point for this 12 GiB device rather than a universal
preset. Its Krea-specific example uses `bicubic` latent resizing after a matched two-seed portrait A/B against `bislerp`: bicubic showed slightly more pronounced skin and knit microtexture in these samples, but that is a visual preference rather than a universal win; the generic node default remains `bislerp`. Reset `final_width` and `final_height` to 0 if you choose another base
size and want the Auto profile to derive the final dimensions. Current attention
backend is inherited. Workflow widgets/links were checked against live schema;
browser import/layout was not tested. The neutral test prompt is separate from
owner workflows.
