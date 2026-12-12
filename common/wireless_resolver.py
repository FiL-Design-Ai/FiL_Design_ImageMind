"""Resolve explicit Channel subscriptions for ComfyUI API clients."""

from __future__ import annotations

import copy
import json
import re
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

CHANNEL_NODE_TYPE = "FiLChannel"
VALUE_SLOT = re.compile(r"(?:value\.)?value(\d+)$")
Link = tuple[str, int]


class WirelessResolutionError(ValueError):
    """The supplied workflow cannot be resolved without guessing."""

    def __init__(self, client_message: str) -> None:
        super().__init__(client_message)
        self.client_message = client_message


def _link(value: Any) -> Link | None:
    if (
        isinstance(value, list) and len(value) == 2
        and isinstance(value[0], (str, int)) and type(value[1]) is int and value[1] >= 0
    ):
        return str(value[0]), value[1]
    return None


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _records(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, list):
        yield from (row for row in value if isinstance(row, dict))


def _inputs(node: dict[str, Any]) -> dict[str, Any]:
    return _mapping(node.get("inputs"))


def _scope_id(prefix: str, node_id: Any) -> str:
    return f"{prefix}{node_id}"


def _find_origin(link: Link, prompt: dict[str, Any]) -> Link:
    visited: set[Link] = set()
    while True:
        node_id, slot = link
        node = prompt.get(node_id)
        if not isinstance(node, dict):
            raise WirelessResolutionError(f"Channel source node {node_id} is missing from the prompt")
        if node.get("class_type") != CHANNEL_NODE_TYPE:
            return link
        if link in visited:
            raise WirelessResolutionError(f"Channel dependency cycle at node {node_id}, slot {slot}")
        visited.add(link)
        value = next((
            _link(value) for name, value in _inputs(node).items()
            if (match := VALUE_SLOT.fullmatch(name)) and int(match[1]) == slot
        ), None)
        if value is None:
            raise WirelessResolutionError(f"Channel node {node_id} has no source at slot {slot}")
        link = value


@dataclass(frozen=True)
class WorkflowChannel:
    name: str
    source_key: str
    type: str
    transmitter: str
    input_name: str
    origin: Link


def _properties(node: dict[str, Any]) -> dict[str, Any]:
    return _mapping(node.get("properties"))


def _slot_value(slots: Any, index: int) -> dict[str, Any]:
    if isinstance(slots, list) and 0 <= index < len(slots) and isinstance(slots[index], dict):
        return slots[index]
    return {}


def _nodes(graph: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(node["id"]): node for node in _records(graph.get("nodes")) if "id" in node}


def _scopes(workflow: dict[str, Any]) -> Iterator[tuple[str, dict[str, Any]]]:
    """The same definition can have multiple instances in a flattened API prompt."""
    definitions: dict[str, dict[str, Any]] = {}

    def visit(graph: dict[str, Any], prefix: str, ancestors: set[str]):
        children = _records(_mapping(graph.get("definitions")).get("subgraphs"))
        definitions.update((str(child["id"]), child) for child in children if "id" in child)
        yield prefix, graph
        for node_id, node in _nodes(graph).items():
            definition_id = str(node.get("type"))
            if definition_id in definitions and definition_id not in ancestors:
                yield from visit(
                    definitions[definition_id], _scope_id(prefix, f"{node_id}:"), ancestors | {definition_id}
                )

    yield from visit(workflow, "", set())


def _workflow_links(graph: dict[str, Any]) -> dict[str, tuple[str, int, str]]:
    links = {}
    serialized_links = graph.get("links")
    for link in serialized_links if isinstance(serialized_links, list) else []:
        if isinstance(link, list) and len(link) >= 6:
            link_id, origin, output, _, _, link_type = link[:6]
        elif isinstance(link, dict):
            link_id, origin, output, link_type = (link.get(key) for key in ("id", "origin_id", "origin_slot", "type"))
        else:
            continue
        if link_id is not None and origin is not None and type(output) is int:
            links[str(link_id)] = str(origin), output, str(link_type or "*")
    return links


def _channels(graph: dict[str, Any], nodes: dict[str, Any], prefix: str) -> list[WorkflowChannel]:
    links = _workflow_links(graph)
    channels = []
    counts: dict[str, int] = defaultdict(int)
    # Legacy frontend suffixes are assigned in transmitter id and slot order.
    for node_id in sorted(nodes, key=lambda value: (not value.isdecimal(), int(value) if value.isdecimal() else value)):
        node = nodes[node_id]
        if node.get("type") != CHANNEL_NODE_TYPE:
            continue
        props = _properties(node)
        for slot in _records(node.get("inputs")):
            input_name = str(slot.get("name", ""))
            match = VALUE_SLOT.fullmatch(input_name)
            link_id = str(slot.get("link"))
            if not match or link_id not in links:
                continue
            origin, output, link_type = links[link_id]
            origin_slot = _slot_value(nodes.get(origin, {}).get("outputs"), output)
            link_type = str(origin_slot.get("type") or link_type)
            label = str(slot.get("label") or "").strip()
            default_label = f"value{match[1]}"
            if not label or label in (default_label, _mapping(props.get("fil_channel_auto")).get(input_name)):
                label = str(_mapping(props.get("fil_channel_names")).get(input_name) or "").strip()
            origin_name = str(origin_slot.get("name") or "").strip()
            origin_label = str(origin_slot.get("label") or "").strip()
            if not label:
                label = origin_label if origin_label and origin_label != origin_name else ""
            base = label or (origin_name if origin_name.upper() != link_type.upper() else "") or link_type
            counts[base] += 1
            name = base if counts[base] == 1 else f"{base} {counts[base]}"
            key = json.dumps([node_id, link_id, origin, output], ensure_ascii=False, separators=(",", ":"))
            channels.append(WorkflowChannel(
                name, key, link_type, _scope_id(prefix, node_id), input_name, (_scope_id(prefix, origin), output)
            ))
    return channels


def _named_edges(prompt: dict[str, Any], workflow: dict[str, Any]) -> Iterator[tuple[str, str, Link]]:
    for prefix, graph in _scopes(workflow):
        nodes = _nodes(graph)
        channels = _channels(graph, nodes, prefix)
        for node_id, node in nodes.items():
            target_id = _scope_id(prefix, node_id)
            target = prompt.get(target_id)
            if not isinstance(target, dict) or node.get("type") == CHANNEL_NODE_TYPE:
                continue
            wireless = _mapping(_properties(node).get("fil_wireless"))
            sources = _mapping(wireless.get("sources"))
            slots = {str(slot.get("name")): slot for slot in _records(node.get("inputs"))}
            for input_name, name in _mapping(wireless.get("subs")).items():
                slot = slots.get(input_name, {})
                current = _link(_inputs(target).get(input_name))
                if slot.get("link") is not None or (current and current[0] in prompt):
                    continue
                matches = (
                    [channel for channel in channels if channel.source_key == sources[input_name]]
                    if input_name in sources else [channel for channel in channels if channel.name == name]
                )
                if len(matches) != 1:
                    issue = "ambiguous" if matches else "unavailable"
                    raise WirelessResolutionError(f"Channel {name!r} is {issue} for node {target_id}, input {input_name}")
                channel = matches[0]
                if slot.get("type") not in (None, "*", channel.type) and channel.type != "*":
                    raise WirelessResolutionError(f"Channel {name!r} has an incompatible type for node {target_id}, input {input_name}")
                origin = channel.origin
                if origin[0] not in prompt:
                    # For a subgraph port or a virtual node, use the execution
                    # link already resolved by the host for the transmitter.
                    tx_inputs = _inputs(_mapping(prompt.get(channel.transmitter)))
                    origin = _link(tx_inputs.get(channel.input_name)) or origin
                yield target_id, input_name, _find_origin(origin, prompt)


def _check_cycles(prompt: dict[str, Any], edges: dict[tuple[str, str], Link]) -> None:
    dependencies: dict[str, list[str]] = defaultdict(list)
    for node_id, node in prompt.items():
        if isinstance(node, dict):
            for value in _inputs(node).values():
                if (link := _link(value)) and link[0] in prompt:
                    dependencies[node_id].append(link[0])
    for (target, input_name), (origin, _) in edges.items():
        pending = [origin]
        seen = set()
        while pending:
            node_id = pending.pop()
            if node_id == target:
                raise WirelessResolutionError(f"Channel dependency cycle at node {target}, input {input_name}")
            if node_id not in seen:
                seen.add(node_id)
                pending.extend(dependencies[node_id])


def resolve_wireless_prompt(
    prompt: dict[str, Any],
    workflow: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compile explicit subscriptions and legacy indexed references into API links."""
    resolved = copy.deepcopy(prompt)
    edges = {}
    for node_id, node in resolved.items():
        if not isinstance(node, dict) or node.get("class_type") == CHANNEL_NODE_TYPE:
            continue
        for name, value in _inputs(node).items():
            link = _link(value)
            if link and isinstance(source := resolved.get(link[0]), dict) and source.get("class_type") == CHANNEL_NODE_TYPE:
                edges[node_id, name] = _find_origin(link, resolved)
    if workflow:
        for node_id, name, origin in _named_edges(resolved, workflow):
            edges[node_id, name] = origin
    if edges:
        for (node_id, name), (origin, output) in edges.items():
            node = resolved[node_id]
            node["inputs"] = _inputs(node)
            node["inputs"][name] = [origin, output]
        _check_cycles(resolved, edges)
    return resolved
