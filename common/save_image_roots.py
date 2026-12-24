"""Server-owned save destinations for FiL Save Image."""

import json
import logging
import os
import re
import stat
from pathlib import Path

import folder_paths

from .config import get_config

DEFAULT_ROOT = "output"
UNKNOWN_ROOT = "The selected save location is not authorized."
UNAVAILABLE_ROOT = "The selected save location is unavailable."
ROOT_NAME = re.compile(r"[\w][\w .-]{0,63}")
LOGGER = logging.getLogger(__name__)


def reject_links(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError("Symbolic links and junctions are not allowed in save paths.")


def _configured_roots():
    override = os.environ.get("FIL_SAVE_IMAGE_ROOTS")
    try:
        config = json.loads(override) if override is not None else get_config().get("save_image.roots", {})
    except ValueError:
        LOGGER.warning("FIL_SAVE_IMAGE_ROOTS must contain a JSON object of names and paths.")
        return {}
    if not isinstance(config, dict):
        LOGGER.warning("Save Image roots must be an object of names and paths.")
        return {}
    roots = {}
    for name, value in config.items():
        if not isinstance(name, str) or name.casefold() == DEFAULT_ROOT or not ROOT_NAME.fullmatch(name):
            LOGGER.warning("Ignoring an invalid Save Image root name.")
            continue
        if isinstance(value, str) and value.strip() and "\0" not in value:
            path = Path(value)
            if path.is_absolute() and ".." not in path.parts and not path.anchor.startswith(("\\\\?\\", "\\\\.\\")):
                roots[name] = path
                continue
        LOGGER.warning("Ignoring a Save Image root without a valid absolute path.")
    return roots


def save_roots():
    """List configured destinations, including drives that are currently offline."""
    roots = {DEFAULT_ROOT: save_root(DEFAULT_ROOT), **_configured_roots()}
    return [{"id": name, "label": name, "path": str(path)} for name, path in roots.items()]


def save_root(name):
    if name == DEFAULT_ROOT:
        return Path(folder_paths.get_output_directory()).resolve()
    root = _configured_roots().get(name)
    if root is None:
        raise ValueError(UNKNOWN_ROOT)
    # Inspect before resolving, so a redirected configured root or ancestor
    # cannot authorize a different directory.
    for part in reversed(root.parents):
        reject_links(part)
    reject_links(root)
    if not root.is_dir():
        raise ValueError(UNAVAILABLE_ROOT)
    return root
