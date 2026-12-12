"""Run backend tests, including from the Windows embedded Python."""

import runpy
import sys
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))

    # The embedded runtime ignores PYTHONPATH. Keep test packages on this
    # process's path and leave ComfyUI's own libraries ahead of them.
    test_tools = Path(sys.executable).parent / "imagemind-test-tools"
    if test_tools.is_dir():
        sys.path.append(str(test_tools))

    runpy.run_module("pytest", run_name="__main__")


if __name__ == "__main__":
    main()
