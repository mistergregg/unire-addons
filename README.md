# Unire add-ons

An add-on gives Unire's sandbox extra tools and gives coding agents a skill
that explains how to use them. Each add-on is one folder.

## Folder format

```
<id>/
  addon.json   optional: display name, summary, size, environment
  SKILL.md     the skill agents read
  install.sh   optional: installs the tools
  bin/         optional: commands (must be executable)
  ...          any other files the add-on needs
```

The folder name is the add-on id (lowercase, hyphens).

`addon.json`:

```json
{
  "name": "3D modelling and printing",
  "summary": "What it adds, in a sentence or two.",
  "size": "adds about 1.5 GB",
  "env": {"KEY": "value"}
}
```

`env` is set in the sandbox image after the add-on is installed. Leave it out
if there is nothing to set.

`SKILL.md` starts with YAML frontmatter, then a markdown body:

```
---
name: <id>
description: What the tools are and when to use them.
---

# Title

How to use the tools, their limits, and what to tell the owner.
```

`name` must equal the folder name. Agents see `description` first and use it
to decide whether to open the skill, so name the concrete triggers (file
types, tools, kinds of task).

`install.sh` runs as root during the sandbox image build, with the folder
copied to `/opt/unire-addons/<id>`. Files in `bin/` must be executable.

A folder with only `SKILL.md` is a skill-only add-on: it needs no image
rebuild.

An add-on can also ask the owner for **settings** and run **services** (containers
Unire starts for it), both declared in `addon.json`. Service files go in the
add-on's `services/` folder, which is not part of the image or the skill. See
`web-search/` for an example (a SearXNG container that runs only when its `mode`
setting is `builtin`) and Unire's `docs/addon-settings.md` for the format.

Any folder in the repo that contains a `SKILL.md` is found, not only top-level
ones (for example `skills/foo/SKILL.md` is the add-on `foo`).

Each turn, Unire puts the skills of the add-ons that are on in the chat's own
workspace: `/workspace/.claude/skills/<id>/` (Claude Code and Grok) and
`/workspace/.agents/skills/<id>/` (Codex and Antigravity). The agent sees each
skill's description and opens it when the work needs it.

The image check in `.github/workflows/image.yml` builds Unire's sandbox image
with these add-ons and runs their checks from the unire repo
(`experiments/hardware-pipeline/ci/test-<id>.sh`). Add-ons that build no image
(`web-search`) get a `validate` job instead, which loads them the way Unire does.

## Safety

`install.sh` runs as root while the image is built. Only add add-on sources
you trust.

## Add-ons in this repo

- `3d-print` - 3D modelling and printing: build123d, OpenSCAD, trimesh,
  CuraEngine and ADMesh, plus `unire-3d`, `unire-enclosure` and `unire-slice`.
  Adds about 1.5 GB.
- `cad` - Electronics and CAD/CAM: KiCad (`kicad-cli`) and headless FreeCAD.
  Adds about 3 GB.
- `office` - Office documents: openpyxl, python-docx, python-pptx, reportlab,
  pandas and headless LibreOffice, plus `unire-office` (convert, recalculate,
  preview). Adds about 700 MB.
- `web-search` - Web search for agents: `unire search` and `unire fetch`, answered
  by Unire. Runs a small SearXNG container (about 400 MB to download) while its
  `mode` setting is `builtin`, or nothing in `external` mode. Needs a Unire with
  add-on services and web search (unire PRs #116 and #117); the search providers
  and keys are set in Unire's web search settings, not here.
