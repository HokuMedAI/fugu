#!/bin/sh
# s6 cont-init hook (bind-mounted to /etc/cont-init.d/ via docker-compose).
#
# Replaying stored history to the ChatGPT backend (codex/* via LiteLLM, Responses
# API) fails with a non-retryable 400 when an old assistant message carries an id
# that came from another provider:
#   Invalid 'input[12].id': 'CyKx...'. Expected an ID that begins with 'msg'.
# Hermes keeps any stored id <= 64 chars. This idempotently patches the in-image
# adapter so only ids starting with "msg" are replayed (others are dropped; the
# id is optional on input messages).
#
# Patches /opt/hermes/... which lives in the IMAGE, so it is lost on every
# recreate — re-applying it here at boot makes it persistent. Never fails
# container init (always exits 0; no-ops if already applied or if the anchor is
# missing after an image update).
python3 - <<'PY' || true
import sys

PATH = "/opt/hermes/agent/codex_responses_adapter.py"
MARKER = "[fugu-msg-id]"
ANCHOR = (
    "    keep_id = not is_github_responses and _nonblank(item_id) "
    "and len(item_id.strip()) <= _MAX_RESPONSES_ITEM_ID_LENGTH\n"
)
PATCHED = (
    "    keep_id = not is_github_responses and _nonblank(item_id) "
    "and len(item_id.strip()) <= _MAX_RESPONSES_ITEM_ID_LENGTH "
    "and item_id.strip().startswith(\"msg\")  # [fugu-msg-id]\n"
)

try:
    src = open(PATH, encoding="utf-8").read()
except OSError as e:
    print("[fugu-msg-id] adapter not found, skipping:", e, flush=True)
    sys.exit(0)

if MARKER in src:
    print("[fugu-msg-id] already applied", flush=True)
    sys.exit(0)

if src.count(ANCHOR) != 1:
    print("[fugu-msg-id] anchor not found (image updated?), skipping", flush=True)
    sys.exit(0)

try:
    open(PATH, "w", encoding="utf-8").write(src.replace(ANCHOR, PATCHED))
except OSError as e:
    print("[fugu-msg-id] write failed:", e, flush=True)
    sys.exit(0)
print("[fugu-msg-id] patched", flush=True)
PY
exit 0
