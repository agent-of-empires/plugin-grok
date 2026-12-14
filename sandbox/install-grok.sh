#!/bin/sh
# Install Grok Build into an image for every user, and leave the `agent` name
# alone.
#
# Usage: install-grok.sh VERSION
#
# Grok's installer links `grok` and `agent` into ~/.local/bin or /usr/local/bin
# when either is on PATH, replacing whatever `agent` is there. In the AoE
# sandbox image that is Cursor's CLI. So the installer runs with a PATH that
# holds neither directory, into GROK_PREFIX (default /opt/grok, outside
# /root/.grok, which AoE mounts over), and only `grok` is linked onto PATH.
set -eu

version="${1:?usage: install-grok.sh VERSION}"
prefix="${GROK_PREFIX:-/opt/grok}"
link_dir="${GROK_LINK_DIR:-/usr/local/bin}"

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
curl -fsSL https://x.ai/cli/install.sh -o "$tmp/install.sh"
mkdir -p "$prefix"
env HOME="$prefix" PATH=/usr/bin:/bin SHELL=/bin/sh bash "$tmp/install.sh" "$version"
ln -sf "$prefix/.grok/bin/grok" "$link_dir/grok"

installed=$("$link_dir/grok" --version)
case "$installed" in
    "grok $version"*) echo "$installed" ;;
    *) echo "expected grok $version, got: $installed" >&2; exit 1 ;;
esac
