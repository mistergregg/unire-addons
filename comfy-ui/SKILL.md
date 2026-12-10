---
name: comfy-ui
description: Control and run ComfyUI with unire-comfy - start/stop the server, check the queue, queue and watch workflows, send input images in and generated images back out. Use when a task involves ComfyUI, Stable Diffusion or other diffusion image generation, workflow JSON, img2img, or running an image-generation server.
---

# ComfyUI control add-on

`unire-comfy` talks to a ComfyUI server over its own HTTP + WebSocket API
(port 8188 by default). It is pure Python standard library, so it works with
any stock ComfyUI install - on this machine or another one on your network.

Point it at your server once (Unire's "ComfyUI address" setting, or):

```
unire-comfy config set url http://192.168.1.50:8188
```

## Commands

- `unire-comfy status` - is ComfyUI up, its version and GPU/VRAM.
- `unire-comfy queue` - what is running and pending. `clear` drops the queue,
  `interrupt` stops the current job.
- `unire-comfy workflows` - list the bundled workflow templates (txt2img,
  img2img) and any you add to the templates folder.
- `unire-comfy get-workflow <prompt-id> [--out file]` - save the workflow a
  past run actually used, pulled from the server's history.
- `unire-comfy to-ui <template-or-file.json> [--out file]` - convert
  API-format workflow JSON to the UI graph format ComfyUI's window loads, so
  the owner can open it (drag-and-drop or Open) and edit it themselves.
- `unire-comfy run <template-or-file.json> --set path=value ... [--wait]` -
  queue a workflow. `--set` takes a dotted path (`5.inputs.seed=42`) or a bare
  input name (`seed=42`, set on every node that has that input). `--wait`
  stays until the run finishes and lists its outputs.
- `unire-comfy watch [prompt-id]` - stream live progress over the WebSocket:
  which node is executing, sampling percentages, errors.
- `unire-comfy history [-n N] [prompt-id]` - past runs; `save <prompt-id> <dir>`
  downloads a run's output files.
- `unire-comfy upload <file>` - send an image into ComfyUI's input folder;
  the returned name is what a workflow's LoadImage node uses.
- `unire-comfy validate <template-or-file.json>` - check a workflow's node
  types against the server before queueing it (catches missing custom nodes).
- `unire-comfy nodes [class]` - the server's node catalogue.
- `unire-comfy start/stop/restart [--port N]` - manage a ComfyUI installed on
  this machine; needs `unire-comfy config set comfy_path /path/to/ComfyUI`.
  `logs [--follow]` tails its log.
- Most commands take `--json` for machine-readable output.

## Sending the owner a photo into a generation

1. The owner sends a photo in chat; it lands in the workspace.
2. `unire-comfy upload photo.png` - note the name it reports.
3. `unire-comfy run img2img --set 10.inputs.image=<name> --set 1.inputs.text="<prompt>" --wait`
4. `unire-comfy save <prompt-id> <dir>` and share the result back with the
   owner (`unire share`).

## Always show the owner the workflow

Every `run` now saves the exact JSON it queued (with the `--set` overrides
applied) into the runs folder and prints `saved workflow: <path>`. That folder
defaults to `~/.config/unire-comfy/runs`; set `COMFY_RUNS` or
`unire-comfy config set runs_dir <dir>` to move it. Always `unire share` that
file with the owner around a generation so they can see what was queued.

So the owner can view and update the workflow in their own ComfyUI window,
also run `unire-comfy to-ui <workflow> --out /tmp/workflow.json` and share
that file: it is the UI graph format the frontend loads. When the owner edits
a workflow and sends it back, save it as a template (API format) in the
workflows folder so later runs can reuse it. The owner can also watch runs
live by opening their ComfyUI address in a browser.

Workflow templates live in `workflows/` (API-format JSON - the format ComfyUI
exports with "Export (API)" in developer mode). To teach the add-on a new
workflow, drop its API-format JSON there as `<name>.json`, or point
`COMFY_WORKFLOWS`/`unire-comfy config set workflows_dir` at a folder. The
bundled txt2img template assumes a checkpoint named
`v1-5-pruned-emaonly.safetensors`; change it with
`--set 4.inputs.ckpt_name=<yours>` or edit the template.

## Limits

- Workflows must be in API format (node-id keyed JSON), not the UI format with
  a "nodes" array.
- Generation speed depends on the server's GPU; a CPU-only ComfyUI works but is
  slow.
- The add-on does not install or update ComfyUI itself, and does not manage
  custom nodes; `validate` tells you when a workflow needs one that is missing.
