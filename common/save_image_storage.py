"""Storage and collision handling for FiL Save Image."""

import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PureWindowsPath
from threading import RLock

from PIL import Image, PngImagePlugin

from .save_image_roots import DEFAULT_ROOT, UNKNOWN_ROOT, reject_links, save_root

try:
    import pillow_jxl  # noqa: F401, optional Pillow format registration
except ImportError:
    pass

FORMATS = {"PNG": "PNG", "JPG": "JPEG", "WEBP": "WEBP", "JXL": "JXL"}
DATE_STYLES = {
    "YYYY-MM-DD": "%Y-%m-%d",
    "DD-MM-YYYY": "%d-%m-%Y",
    "MM-DD-YYYY": "%m-%d-%Y",
}
DEFAULTS = {
    "auto": True, "workflow": True, "txt": False, "meta": False,
    "civitai": False, "strip": False, "print": False, "lossWeb": False,
    "lossJxl": True, "subfolders": False,
    "fmt": "PNG", "q": 95, "root": DEFAULT_ROOT, "folder": "output", "autoDir": "",
    "pattern": "Orbit_{seed}_{counter}", "dateStyle": "YYYY-MM-DD",
    "digits": 4, "conflict": "Next counter", "project": "Space", "model": "Flux",
    "text": "",
}
TOKEN = re.compile(r"\{([a-z]+)\}")
FORBIDDEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
TAKEN_LOCK = RLock()


def supported_formats():
    Image.init()
    return [label for label, codec in FORMATS.items() if codec in Image.SAVE]


def read_settings(raw):
    if isinstance(raw, str):
        if len(raw) > 65536:
            raise ValueError("Save settings exceed 64 KiB.")
        raw = json.loads(raw)
    if not isinstance(raw, dict):
        raise ValueError("Save settings must be an object.")
    if "root" in raw and not isinstance(raw["root"], str):
        raise ValueError(UNKNOWN_ROOT)
    settings = DEFAULTS.copy()
    for key, default in DEFAULTS.items():
        value = raw.get(key, default)
        if type(value) is type(default):
            settings[key] = value
    settings["digits"] = max(1, min(8, settings["digits"]))
    settings["q"] = max(1, min(100, settings["q"]))
    settings["fmt"] = settings["fmt"].upper()
    if settings["fmt"] not in FORMATS:
        raise ValueError("Unknown image format.")
    if settings["conflict"] not in ("Next counter", "Skip", "Overwrite"):
        raise ValueError("Unknown collision policy.")
    if any(len(settings[key]) > 1200 for key in ("folder", "autoDir", "pattern", "project", "model")):
        raise ValueError("The file name or folder template is too long.")
    return settings


def safe_parts(value):
    """Split an explicitly relative path without silently accepting traversal."""
    if not value:
        return []
    windows = PureWindowsPath(value)
    if windows.anchor or value.startswith(("/", "\\")):
        raise ValueError("Folder and filename must be relative to ComfyUI output.")
    parts = re.split(r"[/\\]", value)
    if any(
        not part or part in {".", ".."} or part.rstrip(" .") != part
        or FORBIDDEN.search(part) or PureWindowsPath(part).is_reserved()
        or len(part.encode("utf-8")) > 240
        for part in parts
    ):
        raise ValueError("Invalid folder or filename component.")
    return parts


def token_text(text, fallback=""):
    """Make values intended for one path component safe for substitution."""
    return FORBIDDEN.sub("_", str(text)).strip(" .")[:140] or fallback


def safe_directory(root, parts):
    path = root
    for part in parts:
        path = path / part
        reject_links(path)
        path.mkdir(exist_ok=True)
        reject_links(path)
        if not path.resolve().is_relative_to(root):
            raise ValueError("Output directory escapes ComfyUI output.")
    return path


def output_folder_parts(value, root, *, outside_message=None):
    """Translate a local absolute directory into safe parts within output."""
    relative = Path(value)
    if not relative.is_absolute() or ".." in relative.parts:
        raise ValueError(outside_message or "The save folder must be inside the configured ComfyUI output directory.")
    try:
        relative = relative.relative_to(root)
    except ValueError:
        raise ValueError(
            outside_message or "The save folder must be inside the configured ComfyUI output directory."
        ) from None
    parts = [] if relative == Path(".") else safe_parts(relative.as_posix())
    current = root
    for part in parts:
        current = current / part
        reject_links(current)
    return parts


def branch(prompt, node_id):
    """Read dependencies of this node's IMAGE input nearest to farthest."""
    if not isinstance(prompt, dict):
        return []
    def walk_links(inputs):
        return [
            str(value[0]) for value in inputs.values()
            if isinstance(value, list) and len(value) == 2 and isinstance(value[1], int)
            and str(value[0]) in prompt
        ]
    node = prompt.get(str(node_id), {}).get("inputs", {})
    queue = walk_links({"images": node.get("images")})
    seen = set()
    result = []
    for identifier in queue:
        if identifier in seen:
            continue
        seen.add(identifier)
        linked = prompt[identifier]
        result.append(linked)
        queue.extend(walk_links(linked.get("inputs", {})))
    return result


def scalar(prompt, value, keys):
    """Resolve constants and common one-value helper nodes without executing them."""
    seen = set()
    while isinstance(value, list) and len(value) == 2:
        key = str(value[0])
        if key in seen:
            return None
        seen.add(key)
        inputs = prompt.get(key, {}).get("inputs", {})
        value = next((inputs[k] for k in keys if k in inputs), None)
    if isinstance(value, (str, int, float)):
        return value
    return None


def generation_data(prompt, node_id):
    nodes = branch(prompt, node_id)
    if not nodes:
        return {}
    def first(*keys):
        for node in nodes:
            inputs = node.get("inputs", {})
            for key in keys:
                if key in inputs:
                    value = scalar(prompt, inputs[key], (*keys, "text", "value"))
                    if value is not None:
                        return value
        return None

    values = {
        "seed": first("seed", "noise_seed"),
        "steps": first("steps"),
        "cfg": first("cfg"),
        "sampler": first("sampler_name"),
        "scheduler": first("scheduler"),
        "model": first("ckpt_name", "unet_name", "model_name"),
        "positive": first("positive"),
        "negative": first("negative"),
    }
    return {key: value for key, value in values.items() if value is not None}


@dataclass
class Frame:
    token: str
    preview: Path
    index: int
    batch_id: str
    width: int
    height: int
    name: str
    caption: str
    settings: dict
    prompt: dict | None
    extra: dict | None
    generation: dict
    date: datetime = field(default_factory=datetime.now)
    last_location: tuple[str, Path] | None = None

    def result(self, status, path="", bytes_on_disk=None, *, root_id=DEFAULT_ROOT, file_path=None):
        result = {
            "token": self.token,
            "filename": self.preview.name,
            "subfolder": self.preview.parent.name,
            "type": "temp",
            "path": path,
            "bytes": bytes_on_disk if bytes_on_disk is not None else self.preview.stat().st_size,
            "width": self.width,
            "height": self.height,
            "status": status,
            "seed": str(self.generation["seed"]) if "seed" in self.generation else None,
            "name": self.name,
        }
        if root_id != DEFAULT_ROOT:
            result.update(root_id=root_id, file_path=str(file_path))
        return result


def render_path(frame, settings, serial, *, output_root=None):
    name = frame.name.strip().replace("\\", "/")
    if name:
        name_parts = safe_parts(name)
        extension = Path(name_parts[-1]).suffix.lower().lstrip(".")
        if extension in {"png", "jpg", "jpeg", "webp", "jxl"}:
            name_parts[-1] = Path(name_parts[-1]).stem
        name = "/".join(name_parts) if settings["subfolders"] else "_".join(name_parts)
    mapped = {
        "seed": str(frame.generation.get("seed", "unknown")),
        "size": f"{frame.width}x{frame.height}",
        "input": name or "Image",
        "batch": str(frame.index + 1),
        "date": frame.date.strftime(DATE_STYLES.get(settings["dateStyle"], DATE_STYLES["YYYY-MM-DD"])),
        "model": token_text(settings["model"], token_text(frame.generation.get("model", "Model"))),
        "project": token_text(settings["project"], "Project"),
        "counter": str(serial).zfill(settings["digits"]),
    }

    def replace(token):
        name = token.group(1)
        if name not in mapped:
            raise ValueError(f"Unknown filename tag {token.group()}.")
        return mapped[name]

    folder = settings["folder"].strip()
    root_id = settings.get("root", DEFAULT_ROOT)
    if Path(folder).is_absolute():
        root = output_root if output_root is not None else save_root(root_id)
        outside = None if root_id == DEFAULT_ROOT else "Select a folder inside the selected save location."
        parts = output_folder_parts(folder, root, outside_message=outside)
    else:
        if folder.startswith(("/", "\\")):
            raise ValueError("Folder must be relative to ComfyUI output.")
        parts = safe_parts(TOKEN.sub(replace, folder.rstrip("/\\")))
        if parts and parts[0].lower() == "output":
            parts.pop(0)
    auto = TOKEN.sub(replace, settings["autoDir"].strip())
    pattern = settings["pattern"].strip() or ("{input}" if frame.name else "Image")
    basename = TOKEN.sub(replace, pattern)
    if serial > frame.index + 1 and not any("{counter}" in value for value in (folder, auto, pattern)):
        basename += "_" + mapped["counter"]
    return parts + safe_parts(auto) + safe_parts(basename + "." + settings["fmt"].lower())


def metadata(frame, settings, global_disabled=False):
    if global_disabled or settings["strip"]:
        return {}
    data = {}
    if settings["workflow"]:
        data.update(frame.extra or {})
        if frame.prompt:
            data["prompt"] = frame.prompt
    if settings["civitai"]:
        readable = {"steps": "Steps", "sampler": "Sampler", "scheduler": "Schedule type",
                    "cfg": "CFG scale", "seed": "Seed", "model": "Model"}
        params = [f"{label}: {frame.generation[key]}" for key, label in readable.items() if key in frame.generation]
        params.append(f"Size: {frame.width}x{frame.height}")
        data["parameters"] = "\n".join(filter(None, [
            str(frame.generation.get("positive") or frame.caption),
            "Negative prompt: " + str(frame.generation["negative"]) if "negative" in frame.generation else "",
            ", ".join(params),
        ]))
    return data


def write_image(source, target, settings, embed):
    codec = FORMATS[settings["fmt"]]
    options = {}
    if codec == "PNG":
        pnginfo = PngImagePlugin.PngInfo()
        for key, value in embed.items():
            pnginfo.add_text(key, value if key == "parameters" else json.dumps(value, ensure_ascii=False))
        options["pnginfo"] = pnginfo
    elif codec in ("WEBP", "JPEG"):
        exif = Image.Exif()
        if codec == "WEBP":
            if "workflow" in embed:
                exif[0x010E] = "Workflow:" + json.dumps(embed["workflow"])
            if "prompt" in embed:
                exif[0x010F] = "Prompt:" + json.dumps(embed["prompt"])
        if "parameters" in embed:
            comment = embed["parameters"].encode("utf-8")
            # EXIF UserComment has an 8-byte encoding prefix.
            exif.get_ifd(0x8769)[0x9286] = b"UNICODE\0" + comment.decode("utf-8").encode("utf-16-be")
        if exif or exif.get_ifd(0x8769):
            exif[0x8769] = exif.get_ifd(0x8769)
            options["exif"] = exif.tobytes()
        options["quality"] = settings["q"]
    if codec in ("PNG", "JPEG") and settings["print"]:
        options["dpi"] = (300, 300)
    if codec == "WEBP":
        options["lossless"] = settings["lossWeb"]
    if codec == "JXL":
        options.update(lossless=settings["lossJxl"], quality=settings["q"])
    with Image.open(source) as image:
        if codec == "JPEG" and image.mode != "RGB":
            image = image.convert("RGB")
        image.save(target, codec, **options)


def save_frame(frame, settings, *, confirmed=False, global_disabled=False):
    if settings["fmt"] not in supported_formats():
        raise ValueError(f"{settings['fmt']} encoder is unavailable on this server.")
    root_id = settings.get("root", DEFAULT_ROOT)
    root = save_root(root_id)
    if root_id == DEFAULT_ROOT:
        root.mkdir(exist_ok=True, parents=True)
    embed = metadata(frame, settings, global_disabled=global_disabled)
    caption = frame.caption if frame.caption else settings["text"]
    with TAKEN_LOCK:
        for index in range(frame.index + 1, frame.index + 10001):
            parts = render_path(frame, settings, index, output_root=root)
            path = safe_directory(root, parts[:-1]) / parts[-1]
            rel = path.relative_to(root).as_posix()
            result_path = {"root_id": root_id, "file_path": path}
            sidecars = {}
            if settings["txt"] and caption.strip():
                sidecars[path.with_suffix(".txt")] = caption
            if settings["meta"]:
                sidecars[path.with_suffix(".json")] = json.dumps({
                    "file_path": rel, "width": frame.width, "height": frame.height,
                    "generation": frame.generation, **embed,
                }, ensure_ascii=False, indent=2)
            targets = [path, *sidecars]
            for target in targets:
                reject_links(target)
                if target.exists() and not target.is_file():
                    raise ValueError("The output path is not a regular file.")
            collision = any(target.exists() for target in targets)
            if collision and settings["conflict"] == "Skip":
                return frame.result("skipped", rel, **result_path)
            overwrite = collision and settings["conflict"] == "Overwrite"
            if overwrite and not confirmed:
                return frame.result("confirm", rel, **result_path)
            if collision and not overwrite:
                continue
            with tempfile.TemporaryDirectory(prefix=".fil-save-", dir=path.parent) as temp:
                staged_path = Path(temp) / path.name
                write_image(frame.preview, staged_path, settings, embed)
                for sidecar, content in sidecars.items():
                    (Path(temp) / sidecar.name).write_text(content, encoding="utf-8")
                committed = []
                try:
                    for final in [*sidecars, path]:
                        staged = Path(temp) / final.name
                        reject_links(final)
                        if overwrite:
                            staged.replace(final)
                        elif os.name == "nt":
                            # Same-volume Windows rename fails when the target exists and also works on exFAT.
                            staged.rename(final)
                        else:
                            os.link(staged, final)
                        committed.append(final)
                except OSError as error:
                    if not overwrite:
                        for final in committed:
                            final.unlink(missing_ok=True)
                    if isinstance(error, FileExistsError):
                        if settings["conflict"] == "Next counter":
                            continue
                        if settings["conflict"] == "Skip":
                            return frame.result("skipped", rel, **result_path)
                        return frame.result("confirm", rel, **result_path)
                    raise
            frame.last_location = (root_id, path.parent)
            return frame.result("saved", rel, path.stat().st_size, **result_path)
    raise ValueError("Could not find a free output filename.")
