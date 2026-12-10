"""Workflow templates: find them, load them, override parameters, validate them."""

import copy
import json
from pathlib import Path

from . import config


class WorkflowError(Exception):
    pass


def list_templates() -> list[Path]:
    directory = config.workflows_dir()
    if not directory.is_dir():
        return []
    return sorted(p for p in directory.glob("*.json"))


def find(name: str) -> Path:
    """Resolve a workflow name or path to a JSON file in API format."""
    candidate = Path(name).expanduser()
    if candidate.is_file():
        return candidate
    directory = config.workflows_dir()
    for path in (directory / f"{name}.json", directory / name):
        if path.is_file():
            return path
    raise WorkflowError(
        f"no workflow named {name!r}; looked in {directory} (see: unire-comfy workflows)"
    )


def load(name: str) -> dict:
    path = find(name)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except json.JSONDecodeError as error:
        raise WorkflowError(f"{path} is not valid JSON: {error}") from error
    if not isinstance(data, dict):
        raise WorkflowError(
            f"{path} is not a workflow object (API format JSON expected)"
        )
    return data


def parse_value(text: str):
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def apply_overrides(workflow: dict, sets: list[str]) -> tuple[dict, list[str]]:
    """Apply --set specs to a workflow; return (workflow, changes made).

    A spec is `path=value` where path is either a dotted path into the JSON
    ("3.inputs.seed", "nodes.0.parameters.steps") or a bare input name
    ("seed", "steps") that is set on every node that has that input.
    """
    workflow = copy.deepcopy(workflow)
    changes: list[str] = []
    for spec in sets:
        if "=" not in spec:
            raise WorkflowError(f"bad --set spec {spec!r}; expected path=value")
        path, _, raw = spec.partition("=")
        path = path.strip()
        value = parse_value(raw)
        if not path:
            raise WorkflowError(f"bad --set spec {spec!r}: empty path")
        if "." in path:
            parts = path.split(".")
            node = workflow
            try:
                for part in parts[:-1]:
                    if isinstance(node, list):
                        node = node[int(part)]
                    else:
                        node = node[part]
                last = parts[-1]
                if isinstance(node, list):
                    node[int(last)] = value
                elif isinstance(node, dict):
                    if last not in node:
                        raise WorkflowError(
                            f"--set path {path!r} does not exist in the workflow"
                        )
                    node[last] = value
                else:
                    raise WorkflowError(
                        f"--set path {path!r} does not exist in the workflow"
                    )
            except (KeyError, IndexError, ValueError, TypeError) as error:
                raise WorkflowError(
                    f"--set path {path!r} does not exist in the workflow ({error})"
                ) from error
            changes.append(f"{path} = {raw}")
            continue
        # Bare input name: set it everywhere it appears as a node input.
        hits = 0
        for node in workflow.values():
            inputs = node.get("inputs") if isinstance(node, dict) else None
            if isinstance(inputs, dict) and path in inputs:
                inputs[path] = value
                hits += 1
        if hits == 0:
            raise WorkflowError(f"no node in the workflow has an input named {path!r}")
        changes.append(f"{path} = {raw} ({hits} node{'s' if hits != 1 else ''})")
    return workflow, changes


def _is_link(value) -> bool:
    """True for an API-format link reference like ["4", 1]."""
    return (
        isinstance(value, list)
        and len(value) == 2
        and isinstance(value[0], (str, int))
        and not isinstance(value[0], bool)
        and isinstance(value[1], int)
        and not isinstance(value[1], bool)
    )


def _topological_order(nodes: dict, deps: dict) -> list[int]:
    """Node ids ordered so every producer comes before its consumers."""
    remaining = {nid: set(prerequisites) for nid, prerequisites in deps.items()}
    order: list[int] = []
    ready = sorted(nid for nid, prerequisites in remaining.items() if not prerequisites)
    while ready:
        nid = ready.pop(0)
        order.append(nid)
        for other, prerequisites in list(remaining.items()):
            if nid in prerequisites:
                prerequisites.discard(nid)
                if not prerequisites and other not in ready:
                    ready.append(other)
        ready.sort()
    if len(order) != len(nodes):
        stuck = sorted(set(nodes) - set(order))
        raise WorkflowError(
            "the workflow has a cycle between nodes "
            + ", ".join(str(nid) for nid in stuck)
        )
    return order


def to_ui_format(workflow: dict) -> dict:
    """Convert API-format workflow JSON to the UI graph format that
    ComfyUI's frontend loads (what "Open" and drag-and-drop expect), so a
    person can see, edit and run the workflow in their own ComfyUI window.

    Node and link types are not part of the API format, so they are filled
    with "*" placeholders; the frontend repairs them from its own node
    definitions when it loads the graph.
    """
    nodes: dict[int, dict] = {}
    for key, node in workflow.items():
        try:
            node_id = int(key)
        except (TypeError, ValueError):
            raise WorkflowError(
                f"node id {key!r} is not a number; API-format workflows use "
                "numeric string ids"
            ) from None
        if not isinstance(node, dict) or "class_type" not in node:
            raise WorkflowError(f"node {key}: missing class_type")
        nodes[node_id] = node

    links: list[list] = []
    outgoing: dict[int, dict[int, int]] = {}
    deps: dict[int, set[int]] = {nid: set() for nid in nodes}
    ui_nodes: dict[int, dict] = {}
    next_link_id = 1
    for node_id in sorted(nodes):
        node = nodes[node_id]
        inputs = node.get("inputs") or {}
        input_list: list[dict] = []
        widget_values: list = []
        for index, (name, value) in enumerate(inputs.items()):
            if _is_link(value):
                origin_id = int(value[0])
                origin_slot = value[1]
                if origin_id not in nodes:
                    raise WorkflowError(
                        f"node {node_id}: input {name!r} links to missing "
                        f"node {origin_id}"
                    )
                links.append(
                    [next_link_id, origin_id, origin_slot, node_id, "*", index]
                )
                input_list.append({"name": name, "type": "*", "link": next_link_id})
                outgoing.setdefault(origin_id, {})
                outgoing[origin_id].setdefault(origin_slot, 0)
                deps[node_id].add(origin_id)
                next_link_id += 1
            else:
                input_list.append({"name": name, "type": "*", "link": None})
                widget_values.append(value)
        slots = sorted(outgoing.get(node_id, {}))
        output_list = [{"name": "*", "type": "*", "links": []} for _ in slots]
        ui_nodes[node_id] = {
            "id": node_id,
            "type": node["class_type"],
            "pos": [0, 0],
            "size": [300, 150],
            "flags": {},
            "order": 0,
            "mode": 0,
            "properties": {},
            "inputs": input_list,
            "outputs": output_list,
            "widgets_values": widget_values,
        }

    for link in links:
        _link_id, origin_id, origin_slot, _target_id, _type, _target_slot = link
        outputs = ui_nodes[origin_id]["outputs"]
        while len(outputs) <= origin_slot:
            outputs.append({"name": "*", "type": "*", "links": []})
        outputs[origin_slot]["links"].append(link[0])

    order = _topological_order(nodes, deps)
    order_index = {nid: position for position, nid in enumerate(order)}
    depth: dict[int, int] = {}
    rows: dict[int, int] = {}
    for nid in order:
        level = 0
        for prerequisite in deps[nid]:
            level = max(level, depth[prerequisite] + 1)
        depth[nid] = level
        row = rows.get(level, 0)
        rows[level] = row + 1
        ui_nodes[nid]["order"] = order_index[nid]
        ui_nodes[nid]["pos"] = [40 + level * 360, 40 + row * 220]

    return {
        "last_node_id": max(nodes) if nodes else 0,
        "last_link_id": next_link_id - 1 if links else 0,
        "nodes": [ui_nodes[nid] for nid in sorted(ui_nodes)],
        "links": links,
        "groups": [],
        "config": {},
        "extra": {},
        "version": 0.4,
    }


def validate_against(workflow: dict, object_info: dict) -> list[str]:
    """Return a list of problems; empty means the workflow's nodes all exist."""
    problems = []
    for node_id, node in workflow.items():
        if not isinstance(node, dict) or "class_type" not in node:
            problems.append(f"node {node_id}: missing class_type")
            continue
        class_type = node["class_type"]
        if class_type not in object_info:
            problems.append(
                f"node {node_id}: unknown node type {class_type!r} "
                "(missing custom node?)"
            )
    return problems
