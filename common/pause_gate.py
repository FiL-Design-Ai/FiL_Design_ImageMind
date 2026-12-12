"""Select execution targets for Pause nodes in a submitted ComfyUI prompt."""

from collections import defaultdict, deque

from comfy_execution.graph_utils import is_link

from .contracts.nodes.pause import CONTRACT

REGENERATE = "regenerate"
DATA_INPUTS = ("image", "latent")


def _descendants(children, seeds: set[str]) -> set[str]:
    reached = set()
    pending = deque(seeds)
    while pending:
        for node_id in children.get(pending.popleft(), ()):
            if node_id not in reached:
                reached.add(node_id)
                pending.append(node_id)
    return reached


def prepare_pause_prompt(request: dict) -> dict:
    prompt = request.get("prompt")
    if not isinstance(prompt, dict):
        return request
    gates = {
        node_id: node["inputs"]
        for node_id, node in prompt.items()
        if isinstance(node, dict)
        and node.get("class_type") == CONTRACT.id
        and isinstance(node.get("inputs"), dict)
    }
    if not gates:
        return request

    resume = set()
    regenerate = set()
    pauses = set()
    unwired = set()
    children = defaultdict(set)
    parents = defaultdict(set)
    for node_id, inputs in gates.items():
        # Older frontend builds could wire private controls in saved workflows.
        if is_link(inputs.get("mode")):
            inputs["mode"] = "pause"
        if is_link(inputs.get("action")):
            inputs.pop("action")
        action = inputs.get("action")
        if isinstance(action, str) and action and action != REGENERATE:
            resume.add(node_id)
            for name in DATA_INPUTS:
                inputs.pop(name, None)
            continue
        if not any(name in inputs for name in DATA_INPUTS):
            unwired.add(node_id)
        if action == REGENERATE:
            regenerate.add(node_id)
        if action == REGENERATE or inputs.get("mode", "pause") == "pause":
            pauses.add(node_id)

    if not (pauses or resume or unwired):
        return request

    for node_id, node in prompt.items():
        if not isinstance(node, dict) or not isinstance(node.get("inputs"), dict):
            continue
        for value in node["inputs"].values():
            if is_link(value) and value[0] in prompt:
                children[value[0]].add(node_id)
                parents[node_id].add(value[0])

    # A spare node on the canvas is inert. A wired output with no matching
    # source still gets the node's normal validation message when selected.
    idle = {node_id for node_id in unwired if not children[node_id]} - regenerate
    explicit = request.get("partial_execution_targets")
    # ComfyUI intersects the submitted target list with its registered output nodes.
    targets = set(prompt) if explicit is None else set(explicit) & prompt.keys()
    if regenerate:
        targets = regenerate
    elif resume:
        targets &= resume | _descendants(children, resume)
        targets |= resume
    else:
        targets -= idle

    # Keep independent outputs and replace downstream targets with the first
    # pause on their path. Leave the graph intact for metadata and history.
    relevant_pauses = pauses & (targets | _descendants(parents, targets))
    blocked = _descendants(children, relevant_pauses)
    targets = (targets | relevant_pauses) - blocked
    if targets or idle:
        request["partial_execution_targets"] = [node_id for node_id in prompt if node_id in targets]
    return request
