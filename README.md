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

An add-on can also ask the owner for **settings**, run **services** (containers
Unire starts for it, which can run a script of the add-on in a stock image) and give
agents **tools** (`unire <name>` commands that Unire hands to one of its services),
all declared in `addon.json`. Service files go in the add-on's `services/` folder,
which is not part of the image or the skill. See `web-search/` for an example and
Unire's `docs/addon-settings.md` for the format.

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
- `java` - Java: Temurin JDKs (8, 11, 17, 21, 25), Maven and Gradle. In its
  settings you choose which JDKs and build tools to install (only those are put
  in the image), the default JDK (`JAVA_HOME`, no rebuild), the preferred build
  tool and an artifact repository to use instead of Maven Central. Each installed
  JDK also gets `JAVA_HOME_<version>`. Also the jdtls language server for
  `unire-lsp`, and an artifact repository, with a login if it needs one (Unire
  fetches for the sandbox, so the login never enters it). Optional quality tools
  (google-java-format, Checkstyle, PMD, SpotBugs; versions pinned and checked).
  Adds about 300 MB per JDK.
- `python` - Python: standalone Pythons 3.9 to 3.13 installed with uv, ruff, pytest,
  mypy, pyright (the language server for `unire-lsp`), coverage, bandit, tox, nox
  and Poetry, and a choice of keeping uv's and pip's package cache between chats. In its settings you choose
  which versions and tools to install, the default Python (no rebuild) and a package
  index, with a login if it needs one. Each installed Python also gets
  `PYTHON_<version>`. Adds about 45 MB per Python.
- `flutter` - Flutter and Dart: the Flutter SDK (version chosen in its settings), `flutter
  analyze`/`test`/`build web`, `dart format`, JUnit and coverage output for `test-report`, and
  `flutter-shot` pictures of the built web app. Unire's Preview tab runs the app in the same
  image, so the owner can try a branch before merging. Linux x86-64; no Android or iOS builds.
  Adds about 2.6 GB.
- `web-ui` - Web front ends: the **Vite app** and **Static site** preview recipes (the Preview tab
  runs the dev server on the chat's workspace, so you can try a branch before merging), a skill
  for building, testing and photographing React/Vite apps, and Node's fetch (corepack, pnpm,
  yarn) using Unire's network filter. Adds a few KB.
- `test-report` - Test and coverage report for any language: `unire-report` gathers
  JUnit XML, Cobertura, JaCoCo and lcov reports into one panel beside the chat
  (failures with their messages, per-file coverage with the uncovered lines, and
  what changed since the last run). Needs a Unire that lets a viewer claim a file by
  name.
- `comfy-ui` - ComfyUI control: `unire-comfy` starts/stops a local ComfyUI,
  queues and watches workflows, sends input images in and generated images back
  out, over ComfyUI's own HTTP + WebSocket API. Pure Python standard library;
  in its settings you give it the ComfyUI address. Adds about 70 KB.
- `web-search` - Web search for agents: `unire search` and `unire fetch`. All of it
  is in the add-on: a small Python engine (`web-search/services/server.py`, tests
  next to it) that tries your sources in the order you set (a SearXNG it runs next
  to Unire or your own, Google Programmable Search, Ollama hosted search) and reads
  pages with your Jina reader or a built-in reader that refuses private addresses.
  Every setting is in the add-on's settings in Unire.
