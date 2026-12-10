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
