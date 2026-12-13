# plugin-grok

Runs xAI's [Grok Build](https://x.ai/cli) (the `grok` CLI) as an agent in
[Agent of Empires](https://github.com/agent-of-empires/agent-of-empires).

Tested with Grok Build 1.0.112 and AoE 1.28.0.

## Install

1. Install Grok Build on the machine that runs AoE:

   ```bash
   curl -fsSL https://x.ai/cli/install.sh | bash
   ```

2. Install the plugin. It is not in the featured catalog yet, so install it
   from a checkout:

   ```bash
   git clone https://github.com/agent-of-empires/plugin-grok
   aoe plugin install --dev plugin-grok
   ```

3. Check that AoE sees it: `aoe agents` lists `grok` as installed, from the
   `agent-of-empires.grok` plugin.

The plugin needs AoE 1.28.0 or newer (plugin API 36).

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

The flags are checked against the real binary in CI (`tests/contract`, which
runs Grok against a local mock model).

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
first time it opens a folder. AoE will not type a prompt into that dialog;
answer it in the session's terminal.
