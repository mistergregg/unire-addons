"""unire-comfy: command line control for ComfyUI."""

import argparse
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path

from . import client as client_mod
from . import config, server, workflows


def _client(args) -> client_mod.ComfyClient:
    return client_mod.ComfyClient(config.url(args.url), config.timeout(args.timeout))


def _fail(message: str) -> int:
    print(f"unire-comfy: {message}", file=sys.stderr)
    return 1


def _print_json(data) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def _fmt_queue(queue_data) -> str:
    data = queue_data or {}
    lines = []
    if "queue_pending" in data or "queue_running" in data:
        running = data.get("queue_running") or []
        pending = data.get("queue_pending") or []
        lines.append(f"queue: {len(running)} running, {len(pending)} pending")
        for item in running:
            lines.append(f"  running  #{item[0]}  {item[1]}")
        for item in pending:
            lines.append(f"  pending  #{item[0]}  {item[1]}")
        return "\n".join(lines)
    exec_info = data.get("exec_info", {})
    remaining = exec_info.get("queue_remaining", "?")
    lines.append(f"queue remaining: {remaining}")
    queue = data.get("queue") or []
    if queue:
        lines.append("pending:")
        for item in queue:
            number, prompt_id = item[0], item[1]
            lines.append(f"  #{number}  {prompt_id}")
    else:
        lines.append("pending: (nothing)")
    executing = data.get("executing")
    if executing:
        lines.append(
            f"executing: {executing[1] if isinstance(executing, list) and len(executing) > 1 else executing}"
        )
    return "\n".join(lines)


def cmd_config(args) -> int:
    data = config.load()
    if args.config_command == "show":
        shown = {
            "url": config.url(),
            "timeout": config.timeout(),
            "comfy_path": config.comfy_path() or "(not set)",
            "workflows_dir": str(config.workflows_dir()),
            "runs_dir": str(config.runs_dir()),
            "config_file": str(config.config_path()),
        }
        _print_json(shown)
        return 0
    if args.config_command == "set":
        key, value = args.key, args.value
        if key not in ("url", "timeout", "comfy_path", "workflows_dir", "runs_dir"):
            return _fail(
                "unknown setting "
                f"{key!r}; use url, timeout, comfy_path, workflows_dir or runs_dir"
            )
        data[key] = value
        config.save(data)
        print(f"set {key} = {value}")
        return 0
    return _fail("usage: unire-comfy config show|set <key> <value>")


def cmd_status(args) -> int:
    try:
        stats = _client(args).system_stats()
    except client_mod.ComfyError as error:
        return _fail(str(error))
    if args.json:
        _print_json(stats)
        return 0
    system = stats.get("system", {}) if isinstance(stats, dict) else {}
    print(f"ComfyUI at {config.url(args.url)}: up")
    for key in ("comfyui_version", "python_version", "embedded_python_version"):
        if isinstance(system, dict) and system.get(key):
            print(f"  {key}: {system[key]}")
    devices = stats.get("devices") if isinstance(stats, dict) else None
    for device in devices or []:
        name = device.get("name", "?")
        total = device.get("vram_total") or 0
        free = device.get("vram_free") or 0
        if total:
            print(f"  {name}: {free / 2**30:.1f} GiB free of {total / 2**30:.1f} GiB")
        else:
            print(f"  {name}")
    return 0


def cmd_queue(args) -> int:
    try:
        data = _client(args).queue()
    except client_mod.ComfyError as error:
        return _fail(str(error))
    if args.json:
        _print_json(data)
    else:
        print(_fmt_queue(data))
    return 0


def cmd_clear(args) -> int:
    try:
        _client(args).clear_queue()
        print("queue cleared")
        return 0
    except client_mod.ComfyError as error:
        return _fail(str(error))


def cmd_interrupt(args) -> int:
    try:
        _client(args).interrupt()
        print("interrupt sent")
        return 0
    except client_mod.ComfyError as error:
        return _fail(str(error))


def cmd_history(args) -> int:
    try:
        data = _client(args).history()
    except client_mod.ComfyError as error:
        return _fail(str(error))
    entries = list(data.items())
    if args.prompt_id:
        entry = data.get(args.prompt_id)
        if entry is None:
            return _fail(f"no history entry for {args.prompt_id}")
        entries = [(args.prompt_id, entry)]
    if args.json:
        _print_json({pid: entry for pid, entry in entries})
        return 0
    entries = entries[-args.count :]
    if not entries:
        print("(no history)")
        return 0
    for prompt_id, entry in entries:
        status = (entry.get("status") or {}).get("status_str", "?")
        files = [item.get("filename") for item in _output_items(entry)]
        print(
            f"{prompt_id}  {status}  outputs: {', '.join(files) if files else '(none)'}"
        )
    return 0


def _output_items(entry) -> list:
    """The downloadable output items of a history entry.

    Servers differ in shape: outputs may be {node_id: [item, ...]} or
    {node_id: {output_name: [item, ...]}}; flatten both to items.
    """
    outputs = (entry or {}).get("outputs") or {}
    items = []
    for node_outputs in outputs.values():
        groups = (
            node_outputs.values() if isinstance(node_outputs, dict) else [node_outputs]
        )
        for group in groups:
            for item in group or []:
                if isinstance(item, dict) and item.get("filename"):
                    items.append(item)
    return items


def cmd_save(args) -> int:
    try:
        comfy = _client(args)
        entry = comfy.get_history(args.prompt_id)
        if not entry:
            return _fail(f"no history entry for {args.prompt_id}")
        dest = Path(args.outdir).expanduser()
        dest.mkdir(parents=True, exist_ok=True)
        saved = []
        for item in _output_items(entry):
            blob = comfy.view(
                item["filename"],
                item.get("subfolder", ""),
                item.get("type", "output"),
            )
            target = dest / item["filename"]
            target.write_bytes(blob)
            saved.append(target)
        if not saved:
            return _fail("that run has no downloadable outputs")
        for path in saved:
            print(path)
        return 0
    except client_mod.ComfyError as error:
        return _fail(str(error))


def cmd_upload(args) -> int:
    try:
        result = _client(args).upload_image(
            args.file,
            subfolder=args.subfolder or "",
            img_type=args.type or "input",
            overwrite=args.overwrite,
            name=args.name,
        )
    except client_mod.ComfyError as error:
        return _fail(str(error))
    if args.json:
        _print_json(result)
    else:
        name = result.get("name") if isinstance(result, dict) else args.file
        print(f"uploaded as: {name}")
    return 0


def _save_run_workflow(source: str, workflow: dict) -> Path:
    """Write the exact JSON a run queued into the runs folder."""
    stem = re.sub(r"[^A-Za-z0-9._-]", "_", Path(source).stem or "workflow")
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    directory = config.runs_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{stem}-{stamp}.json"
    counter = 2
    while path.exists():
        path = directory / f"{stem}-{stamp}-{counter}.json"
        counter += 1
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(workflow, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    return path


def cmd_run(args) -> int:
    try:
        workflow = workflows.load(args.workflow)
        workflow, changes = workflows.apply_overrides(workflow, args.set or [])
    except workflows.WorkflowError as error:
        return _fail(str(error))
    try:
        saved = _save_run_workflow(args.workflow, workflow)
    except OSError as error:
        saved = None
        print(f"warning: could not save the workflow ({error})", file=sys.stderr)
    if saved is not None:
        print(f"saved workflow: {saved}")
    try:
        client_id = str(uuid.uuid4())
        prompt_id = _client(args).queue_prompt(workflow, client_id)
    except client_mod.ComfyError as error:
        return _fail(str(error))
    print(f"queued: {prompt_id}")
    for change in changes:
        print(f"  set {change}")
    if args.wait:
        try:
            entry = _client(args).wait_for_prompt(prompt_id, timeout=args.timeout)
        except client_mod.ComfyError as error:
            return _fail(str(error))
        status = (entry.get("status") or {}).get("status_str", "?")
        print(f"finished: {status}")
        for item in _output_items(entry):
            print(f"  output: {item.get('filename')}")
        return 0 if status == "success" else 1
    return 0


def cmd_get_workflow(args) -> int:
    """Save the workflow a past run actually used, from the server's history."""
    try:
        entry = _client(args).get_history(args.prompt_id)
    except client_mod.ComfyError as error:
        return _fail(str(error))
    if not entry:
        return _fail(f"no history entry for {args.prompt_id}")
    prompt = entry.get("prompt")
    workflow = None
    if isinstance(prompt, list) and len(prompt) >= 3 and isinstance(prompt[2], dict):
        workflow = prompt[2]
    elif isinstance(prompt, dict):
        workflow = prompt
    if workflow is None:
        return _fail("the server's history for that run has no workflow to save")
    if args.out:
        path = Path(args.out).expanduser()
    else:
        safe_id = re.sub(r"[^A-Za-z0-9._-]", "_", args.prompt_id)
        path = config.runs_dir() / f"{safe_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(workflow, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
    print(path)
    return 0


def cmd_to_ui(args) -> int:
    """Convert API-format workflow JSON to the UI graph format the
    ComfyUI frontend loads, so the owner can open and edit it."""
    try:
        workflow = workflows.load(args.workflow)
        ui = workflows.to_ui_format(workflow)
    except workflows.WorkflowError as error:
        return _fail(str(error))
    text = json.dumps(ui, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        path = Path(args.out).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        print(path)
    else:
        sys.stdout.write(text)
    return 0


def cmd_watch(args) -> int:
    client_id = args.client_id or str(uuid.uuid4())

    def on_event(kind, data):
        if kind == "executing":
            node = data.get("node")
            node_type = data.get("node_type", "")
            if node is None:
                print("execution finished" if not args.quiet else "")
            else:
                print(f"executing node {node} {node_type}".rstrip())
        elif kind == "progress":
            key = data.get("node")
            value, maximum = data.get("value"), data.get("max")
            if maximum:
                percent = 100.0 * value / maximum
                print(f"  progress node {key}: {percent:.0f}% ({value}/{maximum})")
        elif kind == "execution_error":
            print(
                f"ERROR: {data.get('node_type', '?')}: {data.get('exception_message', data)}",
                file=sys.stderr,
            )
        elif kind in (
            "execution_start",
            "execution_cached",
            "executed",
            "status",
            "progress_state",
            "b_preview",
            "markdown",
        ):
            pass
        elif args.verbose:
            print(f"[{kind}] {json.dumps(data)[:200]}")

    try:
        result = _client(args).watch(
            client_id, on_event, timeout=args.timeout, prompt_id=args.prompt_id
        )
    except client_mod.ComfyError as error:
        return _fail(str(error))
    except KeyboardInterrupt:
        return 130
    if result["state"] == "error":
        return 1
    if result["state"] == "timeout":
        print("timed out still waiting", file=sys.stderr)
        return 1
    return 0


def cmd_validate(args) -> int:
    try:
        workflow = workflows.load(args.workflow)
        object_info = _client(args).object_info()
    except (workflows.WorkflowError, client_mod.ComfyError) as error:
        return _fail(str(error))
    problems = workflows.validate_against(workflow, object_info)
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        return 1
    print("ok: every node type in the workflow exists on the server")
    return 0


def cmd_workflows(args) -> int:
    templates = workflows.list_templates()
    directory = config.workflows_dir()
    if args.json:
        _print_json([str(p) for p in templates])
        return 0
    if not templates:
        print(
            f"(no workflow templates in {directory}; drop API-format JSON files there)"
        )
        return 0
    print(f"templates in {directory}:")
    for path in templates:
        print(f"  {path.stem}")
    return 0


def cmd_nodes(args) -> int:
    try:
        object_info = _client(args).object_info()
    except client_mod.ComfyError as error:
        return _fail(str(error))
    if args.class_type:
        entry = object_info.get(args.class_type)
        if entry is None:
            return _fail(f"no node type {args.class_type!r} on the server")
        _print_json(entry)
        return 0
    names = sorted(object_info.keys())
    if args.json:
        _print_json(names)
        return 0
    for name in names:
        print(name)
    return 0


def cmd_logs(args) -> int:
    path = server.log_file()
    if not path.is_file():
        return _fail(f"no log file at {path} (has ComfyUI been started here?)")
    if not args.follow:
        sys.stdout.write(path.read_text(errors="replace")[-20000:])
        return 0
    with open(path, "r", errors="replace") as handle:
        handle.seek(0, 2)
        try:
            while True:
                line = handle.readline()
                if line:
                    sys.stdout.write(line)
                    sys.stdout.flush()
                else:
                    time.sleep(0.3)
        except KeyboardInterrupt:
            return 0


def cmd_start(args) -> int:
    try:
        pid = server.start(port=args.port, extra_args=args.extra)
        print(f"ComfyUI started (pid {pid}), log: {server.log_file()}")
        return 0
    except server.ServerError as error:
        return _fail(str(error))


def cmd_stop(args) -> int:
    if server.stop():
        print("ComfyUI stopped")
        return 0
    print("ComfyUI was not running here")
    return 0


def cmd_restart(args) -> int:
    server.stop()
    return cmd_start(args)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="unire-comfy",
        description="Control and run ComfyUI: server, queue, workflows, images, live progress.",
    )
    parser.add_argument(
        "--url",
        help="ComfyUI address (default: config, then $COMFY_URL, then http://127.0.0.1:8188)",
    )
    parser.add_argument("--timeout", type=float, help="request timeout in seconds")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    # The same flags also work after the subcommand (unire-comfy status --json).
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--url", default=argparse.SUPPRESS)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS)
    sub = parser.add_subparsers(
        dest="command", required=True, parser_class=argparse.ArgumentParser
    )

    p = sub.add_parser("config", parents=[common], help="show or set stored settings")
    p.add_argument("config_command", nargs="?", default="show")
    p.add_argument("key", nargs="?")
    p.add_argument("value", nargs="?")
    p.set_defaults(func=cmd_config)

    p = sub.add_parser(
        "status", parents=[common], help="is ComfyUI up, and its GPU/VRAM"
    )
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("queue", parents=[common], help="what is running and pending")
    p.set_defaults(func=cmd_queue)

    p = sub.add_parser("clear", parents=[common], help="drop everything queued")
    p.set_defaults(func=cmd_clear)

    p = sub.add_parser("interrupt", parents=[common], help="stop the current job")
    p.set_defaults(func=cmd_interrupt)

    p = sub.add_parser("history", parents=[common], help="past runs")
    p.add_argument("prompt_id", nargs="?")
    p.add_argument("-n", "--count", type=int, default=10)
    p.set_defaults(func=cmd_history)

    p = sub.add_parser(
        "save", parents=[common], help="download a run's outputs to a directory"
    )
    p.add_argument("prompt_id")
    p.add_argument("outdir")
    p.set_defaults(func=cmd_save)

    p = sub.add_parser(
        "upload", parents=[common], help="send an image file to ComfyUI's input"
    )
    p.add_argument("file")
    p.add_argument("--name", help="store it under this name")
    p.add_argument("--subfolder", default="")
    p.add_argument("--type", default="input")
    p.add_argument("--overwrite", action="store_true")
    p.set_defaults(func=cmd_upload)

    p = sub.add_parser(
        "run", parents=[common], help="queue a workflow template or JSON file"
    )
    p.add_argument(
        "workflow",
        help="template name (see: unire-comfy workflows) or path to API-format JSON",
    )
    p.add_argument(
        "--set",
        dest="set",
        action="append",
        metavar="PATH=VALUE",
        help="override a parameter; dotted path (3.inputs.seed) or input name (seed). Repeatable.",
    )
    p.add_argument("--wait", action="store_true", help="stay until the run finishes")
    p.add_argument(
        "--timeout", type=float, default=600.0, help="wait timeout for --wait"
    )
    p.set_defaults(func=cmd_run)

    p = sub.add_parser(
        "watch", parents=[common], help="stream live progress over the WebSocket"
    )
    p.add_argument("prompt_id", nargs="?")
    p.add_argument("--client-id")
    p.add_argument("--timeout", type=float, default=600.0)
    p.add_argument("--quiet", action="store_true")
    p.add_argument("--verbose", action="store_true")
    p.set_defaults(func=cmd_watch)

    p = sub.add_parser(
        "validate", parents=[common], help="check a workflow's nodes against the server"
    )
    p.add_argument("workflow")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser(
        "workflows", parents=[common], help="list local workflow templates"
    )
    p.set_defaults(func=cmd_workflows)

    p = sub.add_parser(
        "get-workflow",
        parents=[common],
        help="save the workflow a past run actually used",
    )
    p.add_argument("prompt_id")
    p.add_argument("--out", help="write here instead of the runs folder")
    p.set_defaults(func=cmd_get_workflow)

    p = sub.add_parser(
        "to-ui",
        parents=[common],
        help="convert API-format workflow JSON to the UI graph format "
        "ComfyUI's window loads",
    )
    p.add_argument("workflow")
    p.add_argument("--out", help="write here instead of stdout")
    p.set_defaults(func=cmd_to_ui)

    p = sub.add_parser("nodes", parents=[common], help="list node types, or show one")
    p.add_argument("class_type", nargs="?")
    p.set_defaults(func=cmd_nodes)

    p = sub.add_parser(
        "start", parents=[common], help="start a local ComfyUI (needs comfy_path set)"
    )
    p.add_argument("--port", type=int, default=8188)
    p.add_argument(
        "extra", nargs=argparse.REMAINDER, help="extra args for ComfyUI's main.py"
    )
    p.set_defaults(func=cmd_start)

    p = sub.add_parser(
        "stop", parents=[common], help="stop the local ComfyUI this addon started"
    )
    p.set_defaults(func=cmd_stop)

    p = sub.add_parser(
        "restart", parents=[common], help="stop then start the local ComfyUI"
    )
    p.add_argument("--port", type=int, default=8188)
    p.add_argument("extra", nargs=argparse.REMAINDER)
    p.set_defaults(func=cmd_restart)

    p = sub.add_parser(
        "logs", parents=[common], help="show (or --follow) the local ComfyUI log"
    )
    p.add_argument("--follow", "-f", action="store_true")
    p.set_defaults(func=cmd_logs)

    return parser


def main(argv=None) -> int:
    parser = build_parser()
    argv_list = list(sys.argv[1:] if argv is None else argv)
    if any(a in ("start", "restart") for a in argv_list):
        # start/restart pass unknown options straight through to ComfyUI's
        # main.py, so do not reject them here.
        args, unknown = parser.parse_known_args(argv_list)
        extra = [a for a in (list(args.extra or []) + unknown) if a != "--"]
        args.extra = extra
    else:
        args = parser.parse_args(argv_list)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        # A downstream command (head, grep, ...) closed the pipe early; point
        # stdout at devnull so the shutdown flush does not report an error.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0
