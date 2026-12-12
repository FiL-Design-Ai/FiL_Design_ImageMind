"""Single-stage Euler refinement with channel-normalized Gaussian noise."""

import torch
from comfy.model_management import supports_fp64
from comfy.model_sampling import CONST


def _gaussian(shape, device, generator):
    dtype = torch.float64 if supports_fp64(device) else torch.float32
    noise = torch.randn(shape, generator=generator, device=device, dtype=dtype)
    if noise.numel() < 2:
        return torch.zeros_like(noise)
    noise = (noise - noise.mean()) / noise.std()
    if shape[-1] * shape[-2] > 1:
        noise.sub_(noise.mean(dim=(-2, -1), keepdim=True))
        noise.div_(noise.std(dim=(-2, -1), keepdim=True).clamp_min(torch.finfo(dtype).tiny))
    return noise


def initial_noise(samples, seed):
    if samples.is_nested:
        from comfy.nested_tensor import NestedTensor

        return NestedTensor([initial_noise(part, (seed + i) % (1 << 64)) for i, part in enumerate(samples.unbind())])
    generator = torch.Generator(device=samples.device).manual_seed(seed)
    noise = _gaussian(samples.shape, samples.device, generator)
    return (noise - noise.mean()).float()


def sample_linear_euler(model, x, sigmas, extra_args=None, callback=None, disable=None, eta=1.0):
    extra_args = extra_args or {}
    if len(sigmas) < 2:
        return x
    sampling = model.inner_model.inner_model.model_sampling
    dtype = torch.float64 if supports_fp64(x.device) else torch.float32
    schedule = torch.unique_consecutive(sigmas.to(device=x.device, dtype=dtype))
    if len(schedule) < 2:
        return x
    if (schedule[1:] > schedule[:-1]).any():
        raise ValueError("linear/euler requires descending sigmas for refinement.")
    minimum = sampling.sigma_min.to(schedule)
    finish = schedule[-1].item() == 0
    if finish:
        # Several requested tail steps may all fall below the model's training
        # minimum. Merge them before computing the Euler slopes.
        schedule = torch.unique_consecutive(schedule[:-1].clamp_min(minimum))
        if schedule[-1] > minimum + 1e-4:
            schedule = torch.cat((schedule, minimum.reshape(1)))
        else:
            schedule[-1] = minimum
    generator = torch.Generator(device=x.device).manual_seed((int(extra_args.get("seed", 0)) + 1) % (1 << 64))
    flow = isinstance(sampling, CONST)
    # Eta schedules use float32 entries even when sigma arithmetic uses float64.
    eta = torch.tensor(eta, dtype=torch.float32, device="cpu").item()
    sigma_max = sampling.sigma_max.to(schedule)
    batch = x.new_ones([x.shape[0]], dtype=torch.float32)
    if len(schedule) == 1:
        clean = model(x.float(), schedule[0] * batch, **extra_args)
        if callback:
            callback(dict(i=0, x=x, sigma=schedule[0], sigma_hat=schedule[0], denoised=clean))
        return clean

    for i, (sigma, target) in enumerate(zip(schedule[:-1], schedule[1:])):
        x = x.float()
        prediction = model(x, sigma * batch, **extra_args)
        slope = (x - prediction) / sigma
        landing = x + (target - sigma) * slope
        # Reconstruct the endpoint at each stage in latent precision. The
        # reconstructed slope also supplies the final projection at sigma_min.
        for _ in range(2):
            slope = (x - landing) / (sigma - target)
            landing = (x - sigma * slope) + target * slope
        slope = (x - landing) / (sigma - target)
        clean = x - sigma * slope
        if eta:
            up = target * (0.9999 if flow and eta >= 1.0 else eta)
            residual = (target.square() - up.square()).clamp_min(0).sqrt()
            scale = sigma_max - target + residual if flow else torch.ones_like(target)
            down = residual / scale
            if not flow and eta > 1:
                down = target
            noise = _gaussian(x.shape, x.device, generator)
            landing = scale * (clean + down * slope) + up * noise
        x = landing
        if finish and i == len(schedule) - 2:
            x = sampling.calculate_denoised(minimum.to(x).reshape((1,) * x.ndim), slope, x)
        if callback:
            callback(dict(i=i, x=x, sigma=sigma, sigma_hat=sigma, denoised=prediction))
    return x
