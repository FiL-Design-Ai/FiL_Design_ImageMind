"""Route handlers, called the way aiohttp calls them.

`tests/test_model_cycler.py::test_sort_models_logic` was named after the
`/sort_models` route and never touched it: it re-implemented the sorting inside
the test and asserted on its own copy. It passed for as long as it existed
while the real handler raised `NameError` on the first line it reached, because
`re` and `os` were used there and imported nowhere — seven F821s that `ruff`
reported the whole time, in a job failing on unrelated noise.

So the handlers are exercised here instead. `register_routes()` builds them as
closures inside a `PromptServer.instance`, which is why nothing reached them
before; `_handlers()` supplies a stand-in server that records what gets
registered, which is the same trick `frontend/tests/fakes/comfyHost.ts` uses on
the other side of the seam.
"""

from __future__ import annotations

import asyncio
import json

import pytest


class _Recorder:
    """Stands in for `PromptServer.instance.routes`, keeping what it is handed.

    aiohttp's decorators return the function unchanged, so stacked routes on one
    handler (`/model_preview` and `/model_preview/{mode}`) register it twice —
    recorded under both, which is what the real router does too.
    """

    def __init__(self) -> None:
        self.handlers: dict[str, object] = {}

    def __getattr__(self, verb: str):
        # get / post / delete / put — whatever a route is declared with. Written
        # as `__getattr__` rather than a list so a handler added under a new verb
        # is recorded instead of raising AttributeError halfway through
        # registration, which is what a hand-listed `get = post = ...` did.
        if verb.startswith("_"):
            raise AttributeError(verb)

        def route(_path):
            def decorate(handler):
                self.handlers[handler.__name__] = handler
                return handler

            return decorate

        return route


class _Server:
    def __init__(self) -> None:
        self.routes = _Recorder()


class _Request:
    """The parts of `aiohttp.web.Request` these handlers read."""

    def __init__(self, payload=None, query=None, headers=None):
        self._payload = payload
        self.query = query or {}
        self.headers = headers or {}
        self.match_info: dict[str, str] = {}

    async def json(self):
        if self._payload is None:
            raise ValueError("no body")
        return self._payload


def _handlers() -> dict[str, object]:
    """Every route handler `register_routes()` declares."""
    import FiL_Design_ImageMind.server_routes as routes

    server = _Server()
    # `register_routes()` returns early unless it can reach a real PromptServer,
    # and sets a module-level flag so it only ever runs once. Neither helps a
    # test, so the body is re-run against the stand-in.
    original = routes._ROUTES_REGISTERED
    routes._ROUTES_REGISTERED = False
    try:
        import sys
        import types

        stub = types.ModuleType("server")
        stub.PromptServer = type("PromptServer", (), {"instance": server})
        previous = sys.modules.get("server")
        sys.modules["server"] = stub
        try:
            routes.register_routes()
        finally:
            if previous is None:
                del sys.modules["server"]
            else:
                sys.modules["server"] = previous
    finally:
        routes._ROUTES_REGISTERED = original
    return server.routes.handlers


def _body(response) -> dict:
    return json.loads(response.body.decode("utf-8"))


@pytest.fixture
def handlers(monkeypatch):
    # The mutating routes refuse a cross-site request; a test has no Origin at
    # all, which the guard already treats as a non-browser caller, but the
    # escape hatch keeps this independent of that decision.
    monkeypatch.setenv("FIL_ALLOW_CROSS_SITE", "1")
    return _handlers()


def test_register_routes_declares_the_documented_endpoints(handlers):
    for name in ("health", "sort_models", "node_contracts", "list_providers"):
        assert name in handlers, f"{name} is not registered: {sorted(handlers)}"


@pytest.mark.parametrize("operation", ["rephrase", "densify", "expand"])
@pytest.mark.parametrize("unload", [{}, {"unload_llm": False}, {"unload_llm": True}])
def test_prompter_assist_keeps_literal_text_and_honors_unload(handlers, monkeypatch, operation, unload):
    from FiL_Design_ImageMind.common import director_assist

    model = "qwen.safetensors"
    result = 'A cream card reads "#42 / CAFÉ – 東京".'
    calls = []

    def generate(**kwargs):
        calls.append(("generate", kwargs["provider"], kwargs["model"]))
        return result

    monkeypatch.setattr(director_assist._model_client, "generate", generate)
    monkeypatch.setattr(
        "FiL_Design_ImageMind.common.provider_runtime.local_llm.unload",
        lambda name: calls.append(("unload", name)),
    )
    response = asyncio.run(handlers["director_assist"](_Request({
        "operation": operation,
        "context": "prompt",
        "text": result,
        "provider": "comfy_local",
        "model": model,
        **unload,
    })))

    assert response.status == 200
    expected_calls = [("generate", "comfy_local", model)]
    if unload.get("unload_llm"):
        expected_calls.append(("unload", model))
    assert calls == expected_calls
    assert _body(response) == {"result": result}


def test_prompter_assist_unloads_after_generation_fails(handlers, monkeypatch):
    from FiL_Design_ImageMind.common import director_assist
    from FiL_Design_ImageMind.common.base import InferenceError

    model = "qwen.safetensors"
    unloaded = []

    def fail(**_kwargs):
        raise InferenceError("Generation failed.")

    monkeypatch.setattr(director_assist._model_client, "generate", fail)
    monkeypatch.setattr("FiL_Design_ImageMind.common.provider_runtime.local_llm.unload", unloaded.append)
    response = asyncio.run(handlers["director_assist"](_Request({
        "operation": "expand",
        "context": "prompt",
        "text": "A cream card.",
        "provider": "comfy_local",
        "model": model,
        "unload_llm": True,
    })))

    assert response.status == 502
    assert _body(response) == {"error": "Generation failed."}
    assert unloaded == [model]


def test_scanner_conflicts_rejects_invalid_maps_without_echoing_private_text(handlers):
    for data in ([], {"scene_map": "private text"}, {"scene_map": "read:v3:123"}):
        response = asyncio.run(handlers["scanner_conflicts"](_Request(data)))
        assert response.status == 400
        assert _body(response) == {"error": "invalid Scene Map"}


def test_model_sizes_only_stats_the_requested_local_models(handlers, monkeypatch, tmp_path):
    import sys
    from types import SimpleNamespace

    import FiL_Design_ImageMind.server_routes as routes

    model = tmp_path / "model.safetensors"
    model.write_bytes(b"model")
    outside = tmp_path / "outside.safetensors"
    outside.write_bytes(b"outside")
    calls = []

    def resolve(mode, name):
        calls.append((mode, name))
        return {"Krea2/model.safetensors": str(model), "outside.safetensors": str(outside)}.get(name)

    monkeypatch.setitem(sys.modules, "folder_paths", SimpleNamespace(get_full_path=resolve))
    monkeypatch.setattr(routes, "_ensure_extra_model_paths", lambda: None)
    monkeypatch.setattr(routes, "_inside_model_roots", lambda path: path == str(model))
    selected = r"Krea2\model.safetensors"
    response = asyncio.run(handlers["model_sizes"](_Request({
        "mode": "diffusion_models",
        "models": [selected, selected, "missing.safetensors", "outside.safetensors"],
    })))

    assert response.status == 200
    assert _body(response) == {"size_bytes": {selected: 5}}
    assert calls == [
        ("diffusion_models", "Krea2/model.safetensors"),
        ("diffusion_models", "missing.safetensors"),
        ("diffusion_models", "outside.safetensors"),
    ]


@pytest.mark.parametrize("mode,other_mode", [
    ("controlnet", "upscale_models"),
    ("upscale_models", "controlnet"),
])
def test_hires_model_preview_is_local_and_category_scoped(handlers, monkeypatch, tmp_path, mode, other_mode):
    import folder_paths
    from aiohttp.web import FileResponse

    import FiL_Design_ImageMind.server_routes as routes

    model_dir = tmp_path / mode
    nested = model_dir / "nested"
    other_dir = tmp_path / other_mode
    nested.mkdir(parents=True)
    other_dir.mkdir()
    (nested / "model.safetensors").write_bytes(b"model")
    (nested / "model.preview.webp").write_bytes(b"chosen preview")
    (nested / "model.png").write_bytes(b"fallback preview")
    (model_dir / "no-preview.safetensors").write_bytes(b"model")
    (other_dir / "other.safetensors").write_bytes(b"model")
    (other_dir / "other.preview.webp").write_bytes(b"other preview")
    monkeypatch.setattr(folder_paths, "folder_names_and_paths", {
        mode: ([str(model_dir)], {".safetensors"}),
        other_mode: ([str(other_dir)], {".safetensors"}),
    })
    monkeypatch.setattr(routes, "_ensure_extra_model_paths", lambda: None)

    def fail_inspection(*_args):
        pytest.fail("A thumbnail request must not run the model inspector for these categories")

    monkeypatch.setattr(routes, "_inspect_model_file", fail_inspection)

    def preview(path):
        request = _Request(query={"path": path, "fetch": "1"})
        request.match_info = {"mode": mode}
        return asyncio.run(handlers["model_preview"](request))

    chosen = preview(r"nested\model.safetensors")
    assert isinstance(chosen, FileResponse)
    assert chosen.headers["Content-Type"] == "image/webp"
    assert preview("no-preview.safetensors").status == 404
    assert preview("other.safetensors").status == 404
    assert preview(f"../{other_mode}/other.safetensors").status == 404
    assert preview(str(other_dir / "other.safetensors")).status == 404


def test_sort_models_sorts_by_name(handlers):
    """The case the old test only pretended to cover."""
    response = asyncio.run(handlers["sort_models"](_Request({
        "mode": "checkpoints",
        "sort_by": "name_asc",
        "models": ["# zebra.safetensors", "beta.safetensors", "alpha.safetensors"],
    })))

    assert response.status == 200
    assert _body(response)["sorted_models"] == [
        "alpha.safetensors",
        "beta.safetensors",
        "# zebra.safetensors",
    ]


def test_sort_models_puts_enabled_first(handlers):
    """A `#` prefix is how the cycler spells "skip this one"."""
    response = asyncio.run(handlers["sort_models"](_Request({
        "sort_by": "enabled_first",
        "models": ["# off.safetensors", "on.safetensors"],
    })))

    assert _body(response)["sorted_models"] == ["on.safetensors", "# off.safetensors"]


def test_sort_models_keeps_the_commented_prefix_it_was_given(handlers):
    """`clean` is for comparing; what goes back is the caller's own string.

    Returning the stripped name would silently re-enable every disabled model
    in the queue.
    """
    response = asyncio.run(handlers["sort_models"](_Request({
        "sort_by": "name_asc",
        "models": ["#  spaced.safetensors"],
    })))

    assert _body(response)["sorted_models"] == ["#  spaced.safetensors"]


def test_sort_models_rejects_a_models_field_that_is_not_a_list(handlers):
    response = asyncio.run(handlers["sort_models"](_Request({"models": "everything"})))
    assert response.status == 400


def test_sort_models_rejects_an_unparseable_body(handlers):
    response = asyncio.run(handlers["sort_models"](_Request(None)))
    assert response.status == 400


def test_new_feature_routes_are_registered(handlers):
    for name in ("get_local_status", "get_workflow_templates", "get_workflow_template_by_id", "resolve_wireless"):
        assert name in handlers, f"{name} is not registered: {sorted(handlers)}"


def test_resolve_wireless_route(handlers):
    req = _Request({
        "prompt": {
            "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "model.safetensors"}},
            "2": {"class_type": "FiLChannel", "inputs": {"value0": ["1", 0]}},
            "3": {"class_type": "KSampler", "inputs": {"model": ["2", 0]}},
        }
    })
    response = asyncio.run(handlers["resolve_wireless"](req))
    assert response.status == 200
    body = _body(response)
    assert body["status"] == "ok"
    assert body["prompt"]["3"]["inputs"]["model"] == ["1", 0]


def test_resolve_wireless_workflow_resolves_legacy_name_and_rejects_lost_source(handlers):
    prompt = {
        "1": {"class_type": "EmptyImage", "inputs": {}},
        "3": {"class_type": "PreviewImage", "inputs": {}},
    }
    wireless = {"subs": {"images": "PHOTO"}}
    workflow = {
        "nodes": [
            {"id": 1, "type": "EmptyImage", "outputs": [{"name": "IMAGE", "type": "IMAGE"}]},
            {"id": 2, "type": "FiLChannel", "inputs": [{"name": "value.value0", "link": 10, "label": "PHOTO"}]},
            {"id": 3, "type": "PreviewImage", "inputs": [{"name": "images", "type": "IMAGE"}],
             "properties": {"fil_wireless": wireless}},
        ],
        "links": [[10, 1, 0, 2, 0, "IMAGE"]],
    }
    request = _Request({"prompt": prompt, "workflow": workflow})
    response = asyncio.run(handlers["resolve_wireless"](request))
    assert response.status == 200
    assert _body(response)["prompt"]["3"]["inputs"]["images"] == ["1", 0]
    assert prompt["3"]["inputs"] == {}

    wireless["sources"] = {"images": '["9","20","8",0]'}
    response = asyncio.run(handlers["resolve_wireless"](request))
    assert response.status == 400
    assert "unavailable" in _body(response)["error"]


def test_list_template_workflows_returns_templates(handlers):
    response = asyncio.run(handlers["get_workflow_templates"](_Request()))
    assert response.status == 200
    body = _body(response)
    assert "templates" in body
    assert isinstance(body["templates"], list)
    assert len(body["templates"]) > 0
    first = body["templates"][0]
    assert "id" in first
    assert "title" in first


def test_load_template_workflow_data(handlers):
    list_res = asyncio.run(handlers["get_workflow_templates"](_Request()))
    first_id = _body(list_res)["templates"][0]["id"]
    req = _Request()
    req.match_info["id"] = first_id
    response = asyncio.run(handlers["get_workflow_template_by_id"](req))
    assert response.status == 200
    body = _body(response)
    assert isinstance(body, dict)
    assert "nodes" in body



def test_check_local_provider_status(handlers):
    response = asyncio.run(handlers["get_local_status"](_Request()))
    assert response.status == 200
    body = _body(response)
    assert "local_providers" in body
    for prov in ("ollama", "lmstudio", "vllm", "llamacpp"):
        assert prov in body["local_providers"]
        assert isinstance(body["local_providers"][prov], bool)


def test_preset_routes_preserve_unreadable_data(handlers, tmp_path, monkeypatch):
    from FiL_Design_ImageMind.common import lora_presets

    path = tmp_path / "presets.json"
    monkeypatch.setattr(lora_presets, "PRESET_FILE", path)
    request = _Request({"name": "A", "loras": []})
    request.match_info["name"] = "A"
    assert asyncio.run(handlers["save_lora_cycler_preset"](request)).status == 200
    assert _body(asyncio.run(handlers["get_lora_cycler_presets"](request)))["presets"][0]["name"] == "A"
    assert asyncio.run(handlers["save_lora_cycler_preset"](_Request([]))).status == 400
    path.write_bytes(b"{")
    for action in ("get_lora_cycler_presets", "delete_lora_cycler_preset", "save_lora_cycler_preset"):
        assert asyncio.run(handlers[action](request)).status == 500
        assert path.read_bytes() == b"{"


def test_live_router_backfills_both_methods_and_aliases():
    from aiohttp import web
    from FiL_Design_ImageMind.server_routes import ROUTE_SLUG, _attach_routes, _register_preset_routes

    routes = web.RouteTableDef()
    _register_preset_routes(routes)
    router = web.Application().router
    path = f"/{ROUTE_SLUG}/lora_cycler_presets"
    router.add_route("GET", path, routes[0].handler)
    _attach_routes(routes, router)
    _attach_routes(routes, router)
    pairs = [(r.method, r.resource.canonical) for r in router.routes()]
    for base in (path, "/api" + path):
        for method in ("GET", "POST"):
            assert pairs.count((method, base)) == 1
        assert pairs.count(("DELETE", base + "/{name}")) == 1


def test_contracts_serialized_once(handlers, monkeypatch):
    from FiL_Design_ImageMind import server_routes

    calls = []
    server_routes._contract_bytes.cache_clear()
    monkeypatch.setattr(server_routes, "public_node_contracts_v2", lambda: calls.append(1) or {"version": 1})
    try:
        for _ in range(2):
            assert _body(asyncio.run(handlers["node_contracts"](_Request()))) == {"version": 1}
        assert calls == [1]
    finally:
        server_routes._contract_bytes.cache_clear()
