# plugin-grok

Runs xAI's [Grok Build](https://x.ai/cli) (the `grok` CLI) as an agent in
[Agent of Empires](https://github.com/agent-of-empires/agent-of-empires).

Tested with Grok Build 1.0.112 and AoE 1.28.0.

## Install

1. Install Grok Build on the machine that runs AoE:

   ```bash
   curl -fsSL https://x.ai/cli/install.sh | bash
   ```

2. Install the plugin from AoE's
   [featured plugins](https://agent-of-empires.com/docs/plugins/#featured-plugins):

   ```bash
   aoe plugin install gh:agent-of-empires/plugin-grok
   ```

3. Check that AoE sees it: `aoe agents` lists `grok` as installed, from the
   `agent-of-empires.grok` plugin.

The featured install needs AoE 1.29.0 or newer. The plugin itself needs AoE
1.28.0 (plugin API 36), so on 1.28.0, or to work on the plugin, install a
checkout with `aoe plugin install --dev <path>`.

## Log in

Grok needs its own login. Run it once on the host:

```bash
grok login                # browser sign-in to your grok.com account
grok login --device-auth  # device-code sign-in, for a machine without a browser
```

The login is saved to `~/.grok/auth.json` (mode 0600), and Grok refreshes it
on its own. An API key from [console.x.ai](https://console.x.ai) works too:
export `XAI_API_KEY` before starting AoE. A saved login wins over the key; run
`grok logout` to use the key instead.

## What works

| Feature | Status |
| --- | --- |
| Launch from AoE, install detection, install hint | Works |
| YOLO mode (`-y`) | Works: adds `--always-approve` |
| Model, one-shot prompt and extra instructions | Works: `--model`, `-p`, `--rules` |
| `aoe send` | Works: waits for the input box, and refuses while a Grok dialog is open |
| Status: running, waiting, idle, error | Works, from Grok's hooks |
| Resume after a restart | Works: `grok --resume <session id>` |
| Fork a session | Not yet (see Known gaps) |
| Structured view (ACP) | Not yet (see Known gaps) |
| Sandbox | Needs a custom image and a login you pass in (see Sandbox); not yet tested in a container |

Status comes from hooks AoE writes to `~/.grok/hooks/aoe.json`, once you allow
agent hooks (`aoe hooks approve`, or the dialog the TUI shows). Your own files
in `~/.grok/hooks/` are left alone. A session is **waiting** while Grok asks for
a tool approval or asks you a question, and in **error** when a model request
fails.

Resume follows the conversation the pane is in. Grok reports its session id
through the same hooks, so a restart (`aoe session restart`, or the session
coming back after a reboot) relaunches with `--resume` and the conversation
continues. After `/clear` Grok starts a new session, and AoE follows the new id.

The flags and hook events are checked against the real binary in CI
(`tests/contract`, which runs Grok against a local mock model).

## Sandbox

The AoE sandbox image does not include Grok, and a plugin cannot add it or
mount Grok's login, so a sandboxed Grok session needs two things from you.

**1. An image with Grok.** Build [`sandbox/Dockerfile`](sandbox/Dockerfile),
which adds Grok to the AoE sandbox image, and point AoE at it:

```bash
docker build -t aoe-sandbox-grok --build-arg AOE_VERSION=1.28.0 sandbox/
```

```toml
# AoE config.toml
[sandbox]
default_image = "aoe-sandbox-grok"
```

Or pass `--sandbox-image aoe-sandbox-grok` to `aoe add`. Set `AOE_VERSION` to
your `aoe --version`. The image installs Grok to `/opt/grok` and links only
`grok` onto `PATH`, so Cursor's `agent` keeps working, and it turns off
Grok's self-update; rebuild to update Grok.

**2. A login.** Pick one:

- **Your host login, read-only.** Mount only the login file:

  ```toml
  [sandbox]
  extra_volumes = ["/home/you/.grok/auth.json:/root/.grok/auth.json:ro"]
  ```

  Use the absolute path. The container can read the token but not refresh
  it, and if the host replaces the file when it refreshes, the container keeps
  the old copy until the session restarts. Restart the session if a sandboxed
  Grok reports that it is signed out.
- **An API key.** `XAI_API_KEY` in your shell, passed through with
  `[sandbox] environment = ["XAI_API_KEY"]`.
- **A separate login.** Run `grok login --device-auth` in the session's
  container terminal. It lasts as long as that container.

AoE stages its hook file into the container, so status should work as on the
host once you answer Grok's folder-trust dialog in each new container. Resume is
host only for now: a sandboxed session starts a new conversation on restart.

## Known gaps

**Cursor shows as installed.** Grok's installer creates `~/.grok/bin/agent`,
the same binary under another name, and when `~/.local/bin` or
`/usr/local/bin` is on `PATH` it links `agent` there too, replacing any
`agent` already there, Cursor's included. AoE's built-in Cursor agent detects
Cursor by an `agent` binary on `PATH`, so once Grok is installed, `aoe agents`
reports Cursor as installed even when it is not, and a Cursor session starts
Grok. This plugin detects Grok by the `grok` binary only. If you use Cursor,
reinstall it after Grok, or put Cursor's `agent` first on `PATH`. The fix
belongs in AoE core.

**Folder trust.** Grok asks "Do you trust the contents of this directory?" the
first time it opens a folder, and runs no hooks until you answer yes, so the
status is not reported until then. AoE will not type a prompt into the dialog:
answer it in the session's terminal. While any hook file exists,
Grok asks in every folder except your home directory. AoE cannot pre-trust a
folder for Grok, because Grok keeps that list in TOML
(`~/.grok/trusted_folders.toml`) and AoE's trust writer handles JSON only.

**Ctrl+C.** A turn you cancel stays **running** for about a minute, until
Grok's idle notification arrives. Grok reports the cancel with a
`StopCancelled` hook, which AoE does not accept from a plugin yet.

**Claude and Cursor hooks.** Grok also runs the hooks in
`~/.claude/settings.json` and `~/.cursor/hooks.json`. If AoE installed its
Claude or Cursor hooks there, they run inside a Grok session as well and write
the same session's status. AoE's Claude hooks run right after this plugin's
for the same event, and they disagree in two cases: a failed model request
(`StopFailure`), which they report as idle, so the session never shows the
error; and Grok's `ask_user_question` tool, which they report as running until
the question's notification arrives. They don't touch the resume id, because
AoE ignores a Claude identity hook in a Grok session.

**Structured view.** Grok speaks ACP as `grok agent stdio` (the same command
the ACP registry lists for Grok), and a full prompt turn works over it. A
plugin cannot
declare that command yet: AoE starts a plugin's ACP agent by its bare binary
name, with no arguments, and plain `grok` opens the TUI instead. Grok also
reports its version only under `_meta.agentVersion`, with no `agentInfo`, so
an adapter version check has nothing to read. Use the terminal view until AoE
can launch an ACP agent with arguments.

**Fork.** Grok can fork a session (`grok --resume <id> --fork-session`), but a
plugin cannot tell AoE how to fork yet, so AoE cannot fork a Grok session.

**`GROK_HOME`.** Status and resume need Grok's config in `~/.grok`. AoE writes the hook
file to a path it cannot move into a relocated `$GROK_HOME/hooks/`.

## Release

Release Please opens a PR with the next version and changelog. If GitHub
requests approval to run the bot's checks, select **Approve workflows to run**
on the latest commit. Review the release PR and merge after CI passes.

Before using this workflow, enable a tag ruleset that covers stable release
tags and blocks updates and deletions without bypass, while allowing Release
Please to create tags. The publisher cannot lock a tag during publication.

A retry leaves invalid or unexpected draft assets untouched. Ask a maintainer
to inspect the draft if publication stops for this reason or if workflow files
changed on `main` after the tagged commit. A retry of an older version does not
replace a newer stable release as Latest. If a newer run supersedes a pending
publisher, retry the unpublished draft from `main`.

The merge tags the release commit and creates a draft. GitHub Actions checks
that exact commit and uploads the source archive and SHA-256 before making
it public. Retry an unpublished draft with
`gh workflow run release.yml --ref main -f tag=vX.Y.Z`. Do not move release tags
or use this workflow to change an already published release.

If Release Please fails before creating a draft, fix the failure and rerun
**Release Please** from `main` (`gh workflow run release-please.yml --ref main`).
Use `release.yml` only after a draft exists. If a tag exists but the draft
cannot be recovered, leave the tag unchanged and ask a maintainer to recover
the draft for that exact commit.
