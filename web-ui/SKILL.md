---
name: web-ui
description: Build, test and look at React, Vue, Svelte and other Vite web apps in the sandbox (npm, pnpm, yarn, Vitest, lint, build, pictures), and let the owner try the running app in Unire's Preview tab before merging. Use when the task involves a web UI, a package.json with vite, React components, CSS or layout, or how a page looks.
---

# Web UI add-on (React, Vite)

When to use: the project is a web front end (a `package.json` with `vite`, React, Vue, Svelte, plain HTML/CSS/JS) and you need to run its checks, look at the result or let the owner try it.

## What is there

Node 22, npm, and corepack (pnpm and yarn, downloaded on first use through Unire's network filter, which this add-on lets Node's fetch use) are in the sandbox already; so is Chromium for pictures. Nothing else needs installing. This add-on also provides the **Vite app** and **Static site** preview recipes for the Preview tab (below). Use the package manager the project uses (`pnpm-lock.yaml` means pnpm, `yarn.lock` means yarn, else npm). A project's own scripts decide the rest: read `package.json` `scripts` first.

## How to work

1. Install once: `npm ci` (or `npm install` with no lock file; `corepack pnpm install`; `corepack yarn install`). `node_modules` belongs in `.gitignore`: check it is there.
2. After each change run what the project defines, quietly: `npm run lint`, `npm run build` (this also type-checks when the build script does), and the tests. A test script that starts a watcher never ends: use the one-shot form (`npx vitest run`, `CI=true npm test`).
3. Tests for the owner's panel: `npx vitest run --reporter=junit --outputFile=junit.xml --coverage --coverage.reporter=lcov --coverage.reportOnFailure` (coverage needs `@vitest/coverage-v8`; without `reportOnFailure` no coverage is written while tests fail), or jest with `jest-junit`. If the `test-report` add-on is on, run `unire-report` afterwards and the owner sees tests and coverage in the side panel.
4. Fix lint and type errors rather than silencing them (`// eslint-disable`, `@ts-ignore`), unless the project already does.

## Looking at the app

- Picture of the built app: `npm run build`, then `npx vite preview --host 127.0.0.1 --port 4173 &` (or any static server for `dist`), then `unire-shot http://127.0.0.1:4173/ out.png 390x800`, then stop the server (`kill %1`). Look at the picture yourself and share it with the owner (`unire share out.png`) when the change is visual; take it at phone and desktop widths when the layout matters. Always stop what you start: a server left running keeps the turn from ending.
- Only `localhost`/`127.0.0.1` pages can be photographed, and the page cannot load anything from the internet (fonts or images from a CDN will be missing in the picture).
- To let the owner try the running app: tell them to open the **Preview** tab of the chat side panel and start the preview. Unire runs the project's dev server (`npm run dev`, with hot reload) on this chat's workspace, which is your branch with your uncommitted changes, so they can test it before they merge. Do not start `npm run dev` yourself for that, and do not rely on it for your own checks: use the build and tests above.
- In a monorepo, or when the dev script is not `dev`, add a `unire.preview.json` at the repo root: `{"previews": [{"name": "ui", "recipe": "vite", "dir": "web", "command": ["npm", "run", "start", "--", "--host", "0.0.0.0", "--port", "8080", "--strictPort"]}]}` (the port must stay 8080 unless `port` is changed too). Leave `command` out when `npm run dev` already works.

## Limits

- The preview recipes are for Vite projects and static sites. Next.js and Create React App are not set up for it yet: say so rather than promising a preview; a built site can be previewed as a static site.
- The app in the preview is sent `Host: localhost`, so code that builds absolute links from the host name will use `localhost` there.
- Packages come through the network filter; a private npm registry needs the owner to set it up.
