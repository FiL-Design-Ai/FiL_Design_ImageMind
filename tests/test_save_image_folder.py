import asyncio
import os
import subprocess
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from FiL_Design_ImageMind.common.save_image_folder import PICKER_POLICY, PICKER_SCRIPT, initial_folder, selected_folder
from FiL_Design_ImageMind.nodes import node_save_image


def test_picker_paths_use_output_relative_names(tmp_path):
    child = tmp_path / "Экспорт"
    child.mkdir()
    assert initial_folder("output/Экспорт/{date}", tmp_path) == child
    assert initial_folder("output/Экспорт/missing", tmp_path) == child
    assert selected_folder(str(child), tmp_path) == "output/Экспорт"
    assert selected_folder(str(tmp_path), tmp_path) == "output"
    with pytest.raises(ValueError, match="inside the configured ComfyUI output"):
        selected_folder(str(tmp_path.parent), tmp_path)
    with pytest.raises(ValueError, match="no longer available"):
        selected_folder(str(tmp_path / "missing"), tmp_path)


@pytest.mark.skipif(os.name != "nt", reason="Uses Windows directory attributes and PowerShell")
def test_native_picker_policy_roots_navigation_and_creation(tmp_path):
    root = tmp_path / "output"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    script = PICKER_POLICY + r"""
$null = [scriptblock]::Create($env:FIL_TEST_PICKER_SCRIPT)
$null = New-Item -ItemType Junction -Path (Join-Path $root 'link') -Target $env:FIL_TEST_OUTSIDE

function Assert-Rejected([scriptblock]$action) {
    try { & $action }
    catch { return }
    throw 'The folder policy permitted an invalid operation.'
}

$valid = New-OutputSubfolder $root 'Экспорт'
if ($valid -ne (Join-Path $root 'Экспорт')) { throw 'Incorrect path' }
Assert-Rejected { Assert-OutputFolder $env:FIL_TEST_OUTSIDE }
Assert-Rejected { Assert-OutputFolder (Join-Path $root 'link') }
Assert-Rejected { New-OutputSubfolder (Join-Path $root 'link') 'escaped' }
Assert-Rejected { New-OutputSubfolder $root '../escaped' }
Assert-Rejected { New-OutputSubfolder $root 'CON.txt' }
Assert-Rejected { New-OutputSubfolder $root 'Export{date}' }
"""
    powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run(
        [str(powershell), "-NoProfile", "-NonInteractive", "-Command", script],
        env={
            **os.environ,
            "FIL_SAVE_IMAGE_PICKER_ROOT": str(root),
            "FIL_TEST_OUTSIDE": str(outside),
            "FIL_TEST_PICKER_SCRIPT": PICKER_SCRIPT,
        },
        capture_output=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr.decode(errors="replace")
    assert (root / "Экспорт").is_dir()
    assert list(outside.iterdir()) == []
    assert not (tmp_path / "escaped").exists()


def test_picker_route_guards_selection_and_cancellation(tmp_path, monkeypatch):
    child = tmp_path / "Экспорт"
    child.mkdir()
    local = True
    picker = AsyncMock(side_effect=[str(child), None, str(tmp_path.parent), asyncio.TimeoutError()])
    monkeypatch.setattr(node_save_image, "pick_folder", picker)
    monkeypatch.setattr(node_save_image, "local_windows_client", lambda request: local)
    monkeypatch.setattr(node_save_image.folder_paths, "get_output_directory", lambda: str(tmp_path))

    async def exercise():
        nonlocal local
        routes = web.RouteTableDef()
        node_save_image.register_save_image_routes(routes, "/save_image", lambda request: "X-Cross-Site" in request.headers)
        app = web.Application()
        app.add_routes(routes)
        async with TestClient(TestServer(app)) as client:
            path = "/save_image/pick_folder"
            args = {"json": {"folder": "output/Экспорт/missing"}}
            response = await client.post(path, headers={"X-Cross-Site": "1"}, **args)
            assert response.status == 403
            local = False
            response = await client.post(path, **args)
            assert response.status == 403
            local = True
            assert (await client.post(path, json={"folder": True})).status == 400
            assert picker.await_count == 0
            response = await client.post(path, **args)
            assert response.status == 200
            assert await response.json() == {"folder": "output/Экспорт"}
            picker.assert_awaited_once_with(child, tmp_path.resolve())
            response = await client.post(path, **args)
            assert response.status == 200
            assert await response.json() == {"folder": None}
            response = await client.post(path, **args)
            assert response.status == 400
            assert "inside the configured ComfyUI output" in (await response.json())["error"]
            response = await client.post(path, **args)
            assert response.status == 500
            assert (await response.json())["error"] == "Could not open the folder selection dialog."

    asyncio.run(exercise())
