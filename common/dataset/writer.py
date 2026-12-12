"""On-disk layout for a LoRA dataset: images, caption sidecars, TOML, manifest.

Two layouts, chosen per run:

* ``kohya`` — ``<root>/<name>/img/<repeats>_<trigger> <class>/`` plus a
  ``dataset.toml`` that sd-scripts can be pointed at directly. kohya reads the
  repeat count and class tokens out of that folder name, and prefers the
  ``.txt`` sidecars over it when they exist.
* ``flat``  — ``<root>/<name>/``, image + sidecar side by side. What
  OneTrainer / ai-toolkit / Civitai uploads expect.

A ``manifest.json`` is written for both, and is the only record of what got
cropped, bucketed or upscaled.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from tempfile import mkdtemp
from threading import Lock
from typing import Any, Iterable, Iterator

from PIL import Image

LAYOUTS: tuple[str, ...] = ("kohya", "flat")
WRITE_MODES: tuple[str, ...] = ("append", "overwrite")
CAPTION_EXTENSIONS: tuple[str, ...] = (".txt", ".caption")
IMAGE_FORMATS: tuple[str, ...] = ("png", "jpg")

_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
_DATASET_SUFFIXES = _IMAGE_SUFFIXES | set(CAPTION_EXTENSIONS)
# Filenames `write_dataset` produces — the `%05d` stem and nothing else.
_OWNED_STEM = re.compile(r"[0-9]{5,}")
# Dataset/folder names land in a filesystem path, so they are restricted to a
# conservative allowlist rather than merely having ".." stripped.
_NAME_ALLOWED = re.compile(r"[^A-Za-z0-9._-]+")
# Trigger/class tokens additionally allow spaces — kohya's own folder
# convention is `10_ohwx woman`.
_TOKEN_ALLOWED = re.compile(r"[^A-Za-z0-9._\- ]+")
_WRITE_LOCK = Lock()


@contextmanager
def dataset_write(dataset_dir: Path, image_dir: Path, *, dry_run: bool) -> Iterator[Path]:
    """Keep the plan and publication consistent with other Forge runs in this process."""
    with _WRITE_LOCK:
        relative = image_dir.relative_to(dataset_dir)
        directory = dataset_dir
        for part in ("", *relative.parts):
            directory /= part
            is_junction = getattr(directory, "is_junction", None)
            if directory.is_symlink() or (is_junction and is_junction()):
                raise OSError(f"Dataset directory cannot be a link: {directory}")
            if directory.exists() and not directory.is_dir():
                raise NotADirectoryError(directory)
        if dry_run:
            yield dataset_dir
            return

        dataset_dir.parent.mkdir(parents=True, exist_ok=True)
        parent = dataset_dir.parent.resolve()
        workspace = Path(mkdtemp(prefix=".fil-dataset-", dir=parent))
        try:
            yield workspace / "new"
        finally:
            if workspace.resolve().parent == parent and not (workspace / "recovery-required").exists():
                shutil.rmtree(workspace, ignore_errors=True)


def publish_dataset(staged: Path, dataset_dir: Path, old_files: list[Path]) -> None:
    """Install complete staged files, restoring the previous version if any move fails."""
    prepared = sorted(path for path in staged.rglob("*") if path.is_file())
    destinations = [dataset_dir / path.relative_to(staged) for path in prepared]
    backup = staged.parent / "backup"
    displaced: list[tuple[Path, Path]] = []
    installed: list[Path] = []
    try:
        for target in dict.fromkeys([*old_files, *destinations]):
            if target.is_file() or target.is_symlink():
                saved = backup / target.relative_to(dataset_dir)
                saved.parent.mkdir(parents=True, exist_ok=True)
                target.replace(saved)
                displaced.append((saved, target))
        for source, target in zip(prepared, destinations, strict=True):
            target.parent.mkdir(parents=True, exist_ok=True)
            source.replace(target)
            installed.append(target)
    except BaseException:
        try:
            for target in reversed(installed):
                target.unlink()
            for saved, target in reversed(displaced):
                saved.replace(target)
        except OSError as error:
            (staged.parent / "recovery-required").touch()
            raise RuntimeError(f"Dataset rollback failed; recover the previous files from {backup}") from error
        raise


def sanitize_name(name: str, fallback: str = "dataset") -> str:
    """Filesystem-safe single path segment. Never empty, never traversing."""
    cleaned = _NAME_ALLOWED.sub("_", str(name or "").strip())
    cleaned = cleaned.strip("._ ")
    return cleaned or fallback


def sanitize_token(token: str) -> str:
    """Trigger word / class token as it may appear in a kohya folder name."""
    cleaned = _TOKEN_ALLOWED.sub("", str(token or "")).strip()
    return re.sub(r"\s{2,}", " ", cleaned)


def default_output_root() -> Path:
    """``ComfyUI/output/datasets``, or a CWD-relative fallback outside ComfyUI."""
    try:
        import folder_paths

        return Path(folder_paths.get_output_directory()) / "datasets"
    except Exception:
        return Path.cwd() / "output" / "datasets"


def concept_folder_name(repeats: int, trigger_word: str, class_token: str) -> str:
    """kohya's ``<repeats>_<trigger> <class>`` concept folder name."""
    tokens = " ".join(t for t in (sanitize_token(trigger_word), sanitize_token(class_token)) if t)
    return f"{max(1, int(repeats))}_{tokens or 'concept'}"


def resolve_dirs(
    dataset_name: str,
    layout: str = "kohya",
    repeats: int = 10,
    trigger_word: str = "",
    class_token: str = "",
    root: Path | str | None = None,
) -> tuple[Path, Path]:
    """``(dataset_dir, image_dir)`` for the requested layout.

    Nothing is created here — `dry_run` needs the paths without touching disk.
    """
    base = Path(root) if root is not None else default_output_root()
    dataset_dir = base / sanitize_name(dataset_name)
    if layout == "flat":
        return dataset_dir, dataset_dir
    return dataset_dir, dataset_dir / "img" / concept_folder_name(repeats, trigger_word, class_token)


@dataclass
class DatasetItem:
    """One prepared frame on its way to disk."""

    image: Image.Image
    caption: str
    bucket: tuple[int, int]
    meta: dict[str, Any] = field(default_factory=dict)


def existing_dataset_files(image_dir: Path, caption_extension: str = ".txt") -> list[Path]:
    """Image + caption sidecar files this node itself wrote in `image_dir`.

    Ownership needs the ``NNNNN`` stem, not just a matching suffix. The `flat`
    layout puts captions in the same folder the user picked, so "every .txt
    here is mine" would have deleted a `readme.txt` sitting next to the
    dataset — which is exactly what `clear_dataset_files` promises not to do.
    """
    if not image_dir.is_dir():
        return []
    owned = _IMAGE_SUFFIXES | {caption_extension, *CAPTION_EXTENSIONS}
    return sorted(
        p for p in image_dir.iterdir()
        if p.is_file() and p.suffix.lower() in owned and _OWNED_STEM.fullmatch(p.stem)
    )


def clear_dataset_files(image_dir: Path, caption_extension: str = ".txt") -> list[str]:
    """Delete the image/caption pairs in `image_dir` — and nothing else.

    `overwrite` mode deliberately does not `rmtree` the folder: users point
    this node at directories that also hold their own notes, backups or a
    previous `manifest.json`, and a stray sibling file is not ours to remove.
    """
    removed: list[str] = []
    for path in existing_dataset_files(image_dir, caption_extension):
        path.unlink()
        removed.append(path.name)
    return removed


def next_index(image_dir: Path) -> int:
    """First free numeric filename index in `image_dir` (1-based).

    Deliberately looser than `existing_dataset_files`: a leading-digits match
    also counts `00042_backup.png`, so appending starts past anything that
    could collide. The two rules err in opposite directions on purpose —
    ownership stays narrow so deletion can't overreach, numbering stays wide
    so writing can't clobber.
    """
    highest = 0
    if image_dir.is_dir():
        for path in image_dir.iterdir():
            if path.is_file() and path.suffix.lower() in _DATASET_SUFFIXES:
                match = re.match(r"^(\d+)", path.stem)
                if match:
                    highest = max(highest, int(match.group(1)))
    return highest + 1


def write_dataset(
    items: Iterable[DatasetItem],
    image_dir: Path,
    *,
    caption_extension: str = ".txt",
    image_format: str = "png",
    jpg_quality: int = 95,
    start_index: int = 1,
    dry_run: bool = False,
) -> list[dict[str, Any]]:
    """Write every item as ``NNNNN.<ext>`` plus its caption sidecar.

    Returns one record per pair, for the manifest. With `dry_run` the same
    records are produced (minus the file hash) and nothing touches disk, so the
    node's preview report describes exactly what a real run would write.

    An empty caption gets no sidecar at all. kohya only falls back to the
    concept folder name (`10_ohwx woman`) when the `.txt` is *missing* — an
    empty one is read as an empty caption, so writing it would silently turn
    a trigger-word-only dataset into an uncaptioned one.
    """
    suffix = ".jpg" if image_format == "jpg" else ".png"
    if caption_extension not in CAPTION_EXTENSIONS:
        caption_extension = ".txt"
    if not dry_run:
        image_dir.mkdir(parents=True, exist_ok=True)

    records: list[dict[str, Any]] = []
    for offset, item in enumerate(items):
        stem = f"{start_index + offset:05d}"
        image_path = image_dir / f"{stem}{suffix}"
        caption_path = image_dir / f"{stem}{caption_extension}"

        has_caption = bool(item.caption.strip())
        sha1 = ""
        if not dry_run:
            if suffix == ".jpg":
                item.image.convert("RGB").save(image_path, format="JPEG", quality=int(jpg_quality), subsampling=0)
            else:
                item.image.save(image_path, format="PNG")
            if has_caption:
                caption_path.write_text(item.caption, encoding="utf-8")
            elif caption_path.exists():
                # An `overwrite` run that re-numbers onto an older pair would
                # otherwise leave that pair's caption attached to a new image.
                caption_path.unlink()
            sha1 = hashlib.sha1(image_path.read_bytes(), usedforsecurity=False).hexdigest()

        records.append({
            "file": image_path.name,
            "caption_file": caption_path.name if has_caption else "",
            "caption": item.caption,
            "bucket": [int(item.bucket[0]), int(item.bucket[1])],
            "sha1": sha1,
            **item.meta,
        })
    return records


def _toml_escape(value: str) -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"')


def build_dataset_toml(
    image_dir: Path,
    *,
    resolution: int,
    repeats: int,
    caption_extension: str = ".txt",
    batch_size: int = 1,
    min_bucket_reso: int = 256,
    max_bucket_reso: int = 2048,
    class_tokens: str = "",
) -> str:
    """sd-scripts dataset config — ``accelerate launch ... --dataset_config``."""
    lines = [
        "# Generated by FiL Design ImageMind — 📚 LoRA Dataset Forge",
        "[general]",
        f'caption_extension = "{_toml_escape(caption_extension)}"',
        "shuffle_caption = false",
        "keep_tokens = 1",
        "",
        "[[datasets]]",
        f"resolution = {int(resolution)}",
        f"batch_size = {int(batch_size)}",
        "enable_bucket = true",
        "bucket_no_upscale = false",
        f"min_bucket_reso = {int(min_bucket_reso)}",
        f"max_bucket_reso = {int(max_bucket_reso)}",
        "",
        "  [[datasets.subsets]]",
        f'  image_dir = "{_toml_escape(image_dir.as_posix())}"',
        f"  num_repeats = {max(1, int(repeats))}",
    ]
    if class_tokens:
        lines.append(f'  class_tokens = "{_toml_escape(class_tokens)}"')
    return "\n".join(lines) + "\n"


def _read_manifest(dataset_dir: Path) -> dict[str, Any]:
    path = dataset_dir / "manifest.json"
    if path.is_symlink() or not path.is_file():
        return {}
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return manifest if isinstance(manifest, dict) else {}


def _manifest_items(manifest: dict[str, Any], image_dir: Path) -> list[dict[str, Any]]:
    items = manifest.get("items")
    if not isinstance(items, list):
        return []
    return [
        item for item in items
        if isinstance(item, dict)
        and isinstance(name := item.get("file"), str)
        and name and Path(name).name == name
        and (image_dir / name).is_file()
    ]


def destination_conflict(dataset_dir: Path, image_dir: Path, caption_extension: str, *, overwrite: bool) -> str | None:
    """Keep the one manifest/TOML attached to a single image folder and caption format."""
    manifest = _read_manifest(dataset_dir)
    if manifest.get("generator") != "FiL Design ImageMind / FiLDatasetForge":
        return None
    try:
        relative = Path(manifest["image_dir"]).relative_to(Path(manifest["dataset_dir"]))
    except (KeyError, TypeError, ValueError):
        return None
    if ".." in relative.parts:
        return None
    previous_dir = dataset_dir / relative
    previous = _manifest_items(manifest, previous_dir)
    if previous and previous_dir != image_dir:
        return "DATASET_FOLDER_CONFLICT"
    if not overwrite and any(
        (sidecar := item.get("caption_file")) and isinstance(sidecar, str)
        and Path(sidecar).name == sidecar and Path(sidecar).suffix.lower() != caption_extension
        and (previous_dir / sidecar).is_file()
        for item in previous
    ):
        return "CAPTION_EXTENSION_CONFLICT"
    return None


def load_previous_records(dataset_dir: Path, image_dir: Path, new_files: set[str]) -> list[dict[str, Any]]:
    """Records from an earlier run that are still on disk.

    `append` writes the manifest afresh every run, so without this the manifest
    would describe only the last batch while the folder holds everything —
    a dataset of 40 images reporting `image_count: 3`. Entries whose image is
    gone (or that this run just replaced) are dropped.
    """
    return [item for item in _manifest_items(_read_manifest(dataset_dir), image_dir) if item["file"] not in new_files]


def build_manifest(
    records: list[dict[str, Any]],
    *,
    dataset_dir: Path,
    image_dir: Path,
    layout: str,
    base_resolution: int,
    buckets: list[tuple[int, int]],
    repeats: int,
    trigger_word: str,
    class_token: str,
    caption_source: str,
    provider: str = "",
    model: str = "",
) -> dict[str, Any]:
    histogram: dict[str, int] = {}
    for record in records:
        key = f"{record['bucket'][0]}x{record['bucket'][1]}"
        histogram[key] = histogram.get(key, 0) + 1

    return {
        "generator": "FiL Design ImageMind / FiLDatasetForge",
        "created": datetime.now(timezone.utc).isoformat(),
        "dataset_dir": dataset_dir.as_posix(),
        "image_dir": image_dir.as_posix(),
        "layout": layout,
        "base_resolution": int(base_resolution),
        "available_buckets": [[int(w), int(h)] for w, h in buckets],
        "bucket_histogram": histogram,
        "repeats": max(1, int(repeats)),
        "trigger_word": trigger_word,
        "class_token": class_token,
        "caption_source": caption_source,
        "provider": provider,
        "model": model,
        "image_count": len(records),
        "upscaled_count": sum(1 for r in records if r.get("upscaled")),
        "items": records,
    }


def write_sidecars(
    dataset_dir: Path,
    manifest: dict[str, Any],
    toml_text: str = "",
) -> dict[str, str]:
    """Write ``manifest.json`` (always) and ``dataset.toml`` (kohya only)."""
    dataset_dir.mkdir(parents=True, exist_ok=True)
    written: dict[str, str] = {}

    manifest_path = dataset_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    written["manifest"] = manifest_path.as_posix()

    if toml_text:
        toml_path = dataset_dir / "dataset.toml"
        toml_path.write_text(toml_text, encoding="utf-8")
        written["toml"] = toml_path.as_posix()
    return written
