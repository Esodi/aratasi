# Contributing to aratasi

aratasi is a free 3D creation suite, forked from Blender 5.2 LTS. Help is welcome: code, guides for the built-in
assistant, testing, and reports of anything that feels wrong. A first change can be a single text file.

- **Looking for a task?** See the [good first issues](https://github.com/Esodi/aratasi/contribute). Say in the issue that
  you are taking it, so that two people do not do the same work.
- **A question or an idea?** Ask in [Discussions](https://github.com/Esodi/aratasi/discussions). For a large change, ask
  before you write it.
- Everyone taking part follows the [code of conduct](CODE_OF_CONDUCT.md).

## Get the code

The repository carries Blender's whole history, so ask Git for only what you need. In PowerShell:

```powershell
$env:GIT_LFS_SKIP_SMUDGE = 1   # This fork holds no Git LFS files.
git clone --filter=blob:none --branch aratasi https://github.com/Esodi/aratasi.git
```

On Linux or macOS:

```sh
GIT_LFS_SKIP_SMUDGE=1 git clone --filter=blob:none --branch aratasi https://github.com/Esodi/aratasi.git
```

## Run it without compiling

Most of aratasi is Python on top of Blender's program. Install [Blender 5.2](https://www.blender.org/download/), then
start it with the scripts from your clone:

```powershell
.\aratasi\tools\try.ps1 -Exe "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"
```

Settings go in a folder of their own, so your own Blender is not touched. The window title, icon and splash picture
still say Blender: those change only in a full build.

The script has only been run on Windows. On Linux, try it with PowerShell 7 and your own settings folder:
`pwsh aratasi/tools/try.ps1 -Exe /path/to/blender -UserDir ~/.aratasi-preview`.

To build the whole program, follow
[Blender's build instructions](https://developer.blender.org/docs/handbook/building_blender/).

## Find your way around

| Folder | What is there |
|---|---|
| `scripts/startup/ui_aratasi/` | aratasi's own screens and behaviour |
| `scripts/startup/ui_aratasi/studio/` | The main screen |
| `scripts/startup/ui_aratasi/assistant/` | The assistant, and the models it can use |
| `scripts/startup/ui_aratasi/assistant/skills/` | Short text guides the assistant works by |
| `scripts/startup/aratasi_words/` | Replaces the word Blender in what people read |
| `aratasi/` | Tests, tools, branding and notes |

Keep a change inside these folders where you can. Every change to one of Blender's own files makes Blender's next
release harder to take in.

### A good first change: a guide for the assistant

It is a text file in `skills/`, with no code. It begins with what it is for, then says how to do the work in 300 to
3,000 characters (a test checks this):

```
title: UV unwrapping
for: laying a mesh out flat for its textures
stage: PAINT
words: uv, unwrap, seam, texture map
---
```

## Test

```powershell
cd aratasi/tests
.\run.ps1 -Exe "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" -Test test_project.py
.\run.ps1 -Exe "C:\Program Files\Blender Foundation\Blender 5.2\blender.exe" -Test test_screens.py -Window
```

Tests use their own settings folder. The assistant's tests talk to stand-in models, so they need no account or key.

Tests without `-Window` run by themselves on every pull request. Those with it open a real window: run the ones near
what you changed yourself. New behaviour needs a check in a test.

## Send a change

1. Fork the repository and make a branch from `aratasi`.
2. Keep to one thing per pull request. If a person using aratasi would notice it, add a line to
   `aratasi/CHANGELOG.md`.
3. Open the pull request against the `aratasi` branch of `Esodi/aratasi`. Check this before you send it: GitHub may
   offer Blender's repository, because aratasi is a fork.
4. The tests run. On your first pull request a maintainer has to allow them to start.
5. A maintainer reads it and may ask for changes. It is merged when the tests pass.

Write code like the code around it. New Python files start with the same `SPDX` lines as the others.

## Report a fault

Open an [issue](https://github.com/Esodi/aratasi/issues). Never paste an API key or a sign-in code.
A security problem is reported privately instead: see [SECURITY.md](SECURITY.md).

## Licence

Your changes come in under the same GNU General Public License as the rest (see [COPYING](COPYING)). There is no
contributor agreement to sign.
