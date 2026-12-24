import asyncio
import json
import os
import subprocess
from contextlib import suppress
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image

from FiL_Design_ImageMind.common.save_image_folder import (
    PICKER_POLICY,
    PICKER_SCRIPT,
    folder_view,
    initial_folder,
    selected_folder,
)
from FiL_Design_ImageMind.common.save_image_roots import save_root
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
def test_native_picker_policy_roots_navigation_and_creation(tmp_path, monkeypatch):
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
    link = root / "link"
    try:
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
        assert folder_view(root, "output")["folders"] == ["Экспорт"]
        with pytest.raises(ValueError, match="Symbolic links and junctions"):
            folder_view(root, "output/link", name="escaped")
        with pytest.raises(ValueError, match="Symbolic links and junctions"):
            folder_view(root, str(link))
        monkeypatch.setenv("FIL_SAVE_IMAGE_ROOTS", json.dumps({
            "redirected": str(link), "redirected child": str(link / "child"),
        }))
        for root_id in ("redirected", "redirected child"):
            with pytest.raises(ValueError, match="Symbolic links and junctions"):
                save_root(root_id)
        assert list(outside.iterdir()) == []
        assert not (tmp_path / "escaped").exists()
    finally:
        with suppress(FileNotFoundError):
            link.rmdir()  # Removes the junction itself, without entering its target.


def test_folder_view_lists_only_selectable_directories(tmp_path):
    child = tmp_path / "Экспорт"
    child.mkdir()
    (child / "preview.png").write_bytes(b"")
    (child / "zeta").mkdir()
    (child / "Alpha").mkdir()
    (child / "Export{date}").mkdir()
    expected = {"folder": "output/Экспорт", "root": str(tmp_path), "folders": ["Alpha", "zeta"]}
    assert folder_view(tmp_path, "output\\Экспорт\\") == expected
    assert folder_view(tmp_path, str(child)) == expected
    assert folder_view(tmp_path, "output/Экспорт/{date}", initial=True) == expected
    with pytest.raises(ValueError, match="no longer available"):
        folder_view(tmp_path, "output/Экспорт/missing")
    with pytest.raises(ValueError, match="Invalid folder"):
        folder_view(tmp_path, "output/Экспорт/../Alpha")
    with pytest.raises(ValueError, match="inside the configured ComfyUI output"):
        folder_view(tmp_path, str(tmp_path.parent))


@pytest.mark.parametrize("name", ["", "../escaped", "nested/folder", "CON.txt", "Export{date}", "end."])
def test_folder_view_rejects_unsafe_creation(tmp_path, name):
    with pytest.raises(ValueError):
        folder_view(tmp_path, "output", name=name)
    assert not list(tmp_path.iterdir())


def test_folders_route_guards_reads_and_creates_under_configured_output(tmp_path, monkeypatch):
    out = tmp_path / "output"
    child = out / "Серия 07"
    child.mkdir(parents=True)
    (child / "Финалы").mkdir()
    local = True
    monkeypatch.setattr(node_save_image, "local_windows_client", lambda request: local)
    archive = tmp_path / "archive"
    archive.mkdir()
    monkeypatch.setenv("FIL_SAVE_IMAGE_ROOTS", json.dumps({
        "Archive": str(archive), "output": str(archive), "Bad": "../other", "Offline": str(tmp_path / "offline"),
    }))
    monkeypatch.setattr(node_save_image.folder_paths, "get_output_directory", lambda: str(out))

    async def exercise():
        nonlocal local
        routes = web.RouteTableDef()
        node_save_image.register_save_image_routes(routes, "/save_image", lambda request: "X-Cross-Site" in request.headers)
        app = web.Application()
        app.add_routes(routes)
        path = "/save_image/folders"
        create = {"folder": "output/Серия 07", "name": "Новая папка"}
        async with TestClient(TestServer(app)) as client:
            assert (await client.get("/save_image/roots", headers={"X-Cross-Site": "1"})).status == 403
            response = await client.post(path, headers={"X-Cross-Site": "1"}, json=create)
            assert response.status == 403
            local = False
            assert (await client.get("/save_image/roots")).status == 403
            assert (await client.post(path, json=create)).status == 403
            local = True
            response = await client.get("/save_image/roots")
            assert response.status == 200
            assert (await response.json())["roots"] == [
                {"id": "output", "label": "output", "path": str(out.resolve())},
                {"id": "Archive", "label": "Archive", "path": str(archive)},
                {"id": "Offline", "label": "Offline", "path": str(tmp_path / "offline")},
            ]
            assert not (child / create["name"]).exists()
            assert (await client.post(path, data="output")).status == 415
            assert (await client.post(path, json={**create, "initial": True})).status == 400
            assert (await client.post(path, json={**create, "folder": str(tmp_path.parent)})).status == 400

            response = await client.post(path, json={"folder": str(child)})
            assert response.status == 200
            assert await response.json() == {
                "folder": "output/Серия 07", "root": str(out.resolve()), "folders": ["Финалы"],
            }
            response = await client.post(path, json=create)
            assert response.status == 200
            assert await response.json() == {
                "folder": "output/Серия 07/Новая папка", "root": str(out.resolve()), "folders": [],
            }
            assert (child / create["name"]).is_dir()
            assert (await client.post(path, json=create)).status == 409
            body = {"root": "Archive", "folder": "output", "name": "Финалы"}
            response = await client.post(path, json=body)
            assert response.status == 200
            assert await response.json() == {"folder": "output/Финалы", "root": str(archive), "folders": []}
            assert (archive / "Финалы").is_dir()
            assert not (out / "Финалы").exists()
            for root in ("Offline", "not registered", str(archive), None):
                assert (await client.post(path, json={**body, "root": root})).status == 400
            response = await client.post(path, json={**body, "folder": str(out)})
            assert response.status == 400
            assert (await response.json())["error"] == "Select a folder inside the selected save location."

    asyncio.run(exercise())


def test_open_uses_last_authorized_save_location(tmp_path, monkeypatch):
    preview = tmp_path / "preview.png"
    Image.new("RGB", (4, 4), "green").save(preview)
    archive = tmp_path / "archive"
    archive.mkdir()
    frame = node_save_image.Frame("preview", preview, 0, "batch", 4, 4, "", "", {}, None, None, {})
    monkeypatch.setattr(node_save_image, "get_frame", lambda key: frame if key == "preview" else None)
    monkeypatch.setenv("FIL_SAVE_IMAGE_ROOTS", json.dumps({"Archive": str(archive)}))
    opened = []
    monkeypatch.setattr(node_save_image.os, "startfile", opened.append, raising=False)

    async def exercise():
        routes = web.RouteTableDef()
        node_save_image.register_save_image_routes(routes, "/save_image", lambda _: False)
        app = web.Application()
        app.add_routes(routes)
        async with TestClient(TestServer(app)) as client:
            args = {"token": "preview"}
            assert (await client.post("/save_image/open", json=args)).status == 404
            response = await client.post("/save_image/save", json={
                **args, "settings": {"root": "Archive", "folder": "output/Готово", "pattern": "image"},
            })
            assert response.status == 200
            result = await response.json()
            assert result["path"] == "Готово/image.png"
            assert Path(result["file_path"]) == archive / result["path"]
            assert (await client.post("/save_image/open", json=args)).status == 200
            assert opened == [str(archive / "Готово")]
            monkeypatch.setenv("FIL_SAVE_IMAGE_ROOTS", "{}")
            assert (await client.post("/save_image/open", json=args)).status == 404
            assert len(opened) == 1

    asyncio.run(exercise())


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
