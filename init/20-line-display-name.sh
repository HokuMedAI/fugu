#!/bin/sh
# s6 cont-init hook (bind-mounted to /etc/cont-init.d/ via docker-compose).
#
# LINE の webhook は **userId しか運ばない**（表示名は入らない）。素の Hermes は
# `user_name=user_id` としてそのまま渡すので、エージェントからは相手が U... の
# 生 ID にしか見えず、結果として「記憶の中で唯一知っている名前」で相手を呼んで
# しまう（誰が話しかけても「遠田さん」になる、という症状の原因）。
#
# ここでは LINE の Messaging API から表示名を引いて user_name に入れる。
#   - /v2/bot/profile/{userId}                        … bot と**友だちの人だけ**
#   - /v2/bot/{group|room}/{chatId}/member/{userId}   … グループ/ルームのメンバー
#     （友だちでなくても引ける。**末尾に /profile は付かない**）
# 表示名は 6 時間メモリキャッシュする（メッセージ毎に API を叩かないため）。
#
# /opt/hermes/... は IMAGE 側なので recreate の度に消える → boot で再適用する。
# 失敗してもコンテナ init は絶対に落とさない（常に exit 0。適用済み or アンカーが
# 消えていれば no-op）。**版を上げたら起動ログで [fugu-name] を必ず確認すること。**
python3 - <<'PY' || true
import sys

PATH_ = "/opt/hermes/plugins/platforms/line/adapter.py"
MARKER = "[fugu-name]"

CACHE_ANCHOR = "# LINE source type → (id key, normalized chat_type)\n"
CACHE = (
    "# [fugu-name] userId -> (display_name, expires_at). Module level so it survives\n"
    "# per-request adapter churn; 6h TTL.\n"
    "_FUGU_NAME_CACHE: Dict[str, Any] = {}\n\n"
)

METHOD_ANCHOR = """    async def get_bot_user_id(self) -> Optional[str]:
        \"\"\"Fetch this channel's own userId so we can filter self-messages.\"\"\"
        import aiohttp  # noqa: F401 — ImportError must escape the swallow-all below
        try:
            async with self._session(10.0) as session:
                async with session.get(LINE_BOT_INFO_URL, headers=self._headers) as resp:
                    return None if resp.status >= 400 else (await resp.json()).get("userId")
        except Exception:
            return None
"""
METHOD = '''
    async def member_display_name(self, user_id: str, chat_id: str, chat_type: str) -> Optional[str]:
        """[fugu-name] Resolve a LINE userId to a human display name.

        The webhook never carries one, so without this the agent only ever sees a
        raw U-id and guesses. /v2/bot/profile/{userId} works only for users who
        are FRIENDS of the bot; everyone else must be looked up per chat, and that
        path has NO trailing /profile (adding one 404s every time).
        """
        if not user_id or not user_id.startswith("U"):
            return None
        hit = _FUGU_NAME_CACHE.get(user_id)
        if hit and hit[1] > time.time():
            return hit[0]
        if chat_type in ("group", "room") and chat_id:
            url = f"https://api.line.me/v2/bot/{chat_type}/{chat_id}/member/{user_id}"
        else:
            url = f"https://api.line.me/v2/bot/profile/{user_id}"
        import aiohttp  # noqa: F401 — ImportError must escape the swallow-all below
        try:
            async with self._session(10.0) as session:
                async with session.get(url, headers=self._headers) as resp:
                    name = None if resp.status >= 400 else (await resp.json()).get("displayName")
        except Exception as exc:  # best-effort; never break message handling
            logger.debug("[fugu-name] lookup failed for %s: %s", user_id, exc)
            return None
        if name:
            _FUGU_NAME_CACHE[user_id] = (name, time.time() + 21600)
        return name
'''

CALL_ANCHOR = (
    "            chat_id=chat_id, chat_type=chat_type, user_id=user_id, "
    "user_name=user_id, chat_name=chat_id,\n"
)
CALL = (
    "            chat_id=chat_id, chat_type=chat_type, user_id=user_id,\n"
    "            # [fugu-name] real display name instead of the raw U-id\n"
    "            user_name=((await self._client.member_display_name(user_id, chat_id, chat_type))\n"
    "                       if self._client else None) or user_id,\n"
    "            chat_name=chat_id,\n"
)

try:
    src = open(PATH_, encoding="utf-8").read()
except OSError as e:
    print("[fugu-name] adapter not found, skipping:", e, flush=True)
    sys.exit(0)

if MARKER in src:
    print("[fugu-name] already applied", flush=True)
    sys.exit(0)

for label, anchor in (("cache", CACHE_ANCHOR), ("method", METHOD_ANCHOR), ("call", CALL_ANCHOR)):
    if src.find(anchor) == -1:
        print(f"[fugu-name] {label} anchor not found (image changed?), skipping", flush=True)
        sys.exit(0)

src = src.replace(CACHE_ANCHOR, CACHE + CACHE_ANCHOR, 1)
src = src.replace(METHOD_ANCHOR, METHOD_ANCHOR + METHOD, 1)
src = src.replace(CALL_ANCHOR, CALL, 1)

try:
    compile(src, PATH_, "exec")
except SyntaxError as e:
    print("[fugu-name] patched source does not compile, skipping:", e, flush=True)
    sys.exit(0)

open(PATH_, "w", encoding="utf-8").write(src)
print("[fugu-name] patched", flush=True)
PY
exit 0
