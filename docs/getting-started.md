# Getting started

## Updating to 1.2.0

Back up existing workflows and move the old installation outside `custom_nodes` before extracting the new pack. Classic and Nodes 2.0 share one FiL interface. In a copy of each affected graph, replace the exact JSON value `"FiLTwoStageSampler"` with `"FiLTwoStageSamplerV2"`. Check model links, seed, stage settings and outputs after reloading. The new ID uses the same sampling algorithm and port order.

## Provider setup

1. Restart ComfyUI after installing or updating FiL_Design_ImageMind.
2. Open `Settings → FiL_Design_ImageMind → Providers and API keys`.
3. Configure a cloud API key or start Ollama/LM Studio locally.
4. Add `Provider Loader`, choose the provider, and refresh its model list.

Credentials stay in `data/auth.json` or environment configuration. They are not written to workflows or returned by the loader.

## Image to prompt

1. Add `Load Image`, `Provider Loader`, and `Optic Scanner`.
2. Connect Loader `config` to Scanner `config`.
3. Connect the image to Scanner `image`.
4. Choose a vision-capable model and queue the workflow.

The image remains the source of truth for subject, count, pose, action, composition, and focal anchor.

## Text to prompt

Use the same Loader and Scanner, leave `image` disconnected, and enter the source idea in `prompt`. A text-only model is sufficient.

## Utility nodes

- `Seed`: fixed seed or random value when set to `-1`.
- `Cleaner`: optional VRAM/RAM cleanup with value passthrough.
- `Cyber Switch`: gate a signal on/off; off passes nothing downstream.
- `Channel`: broadcast a value wirelessly to same-type inputs across the graph.
- `Upscaler`: tile, grid, latent-size, denoise, and warning calculation.

All nodes are available under the `🎨 FiL Design/` category in the node browser.
