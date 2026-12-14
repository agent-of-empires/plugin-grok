# The AoE sandbox image with Grok Build added.
#
#   docker build -t aoe-sandbox-grok sandbox/
#
# Then set `[sandbox] default_image = "aoe-sandbox-grok"` in AoE's config, or
# pass `--sandbox-image aoe-sandbox-grok` to `aoe add`. Match AOE_VERSION to
# `aoe --version`. README.md, Sandbox, covers the login.
ARG AOE_VERSION=1.28.0
FROM ghcr.io/agent-of-empires/aoe-sandbox:${AOE_VERSION}

# The release tests/contract was run against.
ARG GROK_VERSION=1.0.112
COPY install-grok.sh /tmp/install-grok.sh
RUN sh /tmp/install-grok.sh "$GROK_VERSION" && rm /tmp/install-grok.sh

# Keep Grok on the pinned release; rebuild the image to update it.
ENV GROK_DISABLE_AUTOUPDATER=1
RUN mkdir -p /root/.grok
