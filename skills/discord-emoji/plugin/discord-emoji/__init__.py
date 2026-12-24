"""discord-emoji — Discord サーバーのカスタム絵文字を一覧・登録・削除するツール。

組み込みの discord / discord_admin には絵文字の操作が無いので、ここで足す。
Bot トークンはこのプラグインの中だけで使い、エージェントのターミナルには出さない
（Hermes はターミナルの env から DISCORD_BOT_TOKEN を落としている）。

- 登録先のサーバーは、Bot が入っているサーバーに限る。1 つだけなら guild_id は省略できる。
- 削除できるのは Bot 自身が登録した絵文字だけ（部員が上げた絵文字は消さない）。
- 画像は PNG / JPEG / GIF / WebP、256KB 以下（Discord の上限）。縮小はしない。
"""
import base64
import json
import logging
import os
import re
import urllib.error
import urllib.request

logger = logging.getLogger(__name__)

API = "https://discord.com/api/v10"
MAX_BYTES = 256 * 1024
NAME_RE = re.compile(r"^[A-Za-z0-9_]{2,32}$")
SNOWFLAKE_RE = re.compile(r"^\d{15,22}$")


class DiscordError(Exception):
    def __init__(self, status, body):
        super().__init__(f"Discord API {status}: {body[:300]}")
        self.status = status


def _token():
    try:
        from agent.secret_scope import get_secret_str
        return get_secret_str("DISCORD_BOT_TOKEN").strip()
    except ImportError:
        return os.environ.get("DISCORD_BOT_TOKEN", "").strip()


def build_request(method, path, body=None, token=""):
    # 本体の無い要求（GET / DELETE）に Content-Type: application/json を付けると、
    # Discord は空の本体を JSON として読もうとして 400 (50109 invalid JSON) を返す。
    headers = {"Authorization": f"Bot {token}", "User-Agent": "DiscordBot (fugu discord-emoji, 1.0)"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    return urllib.request.Request(API + path, method=method, data=data, headers=headers)


def _request(method, path, body=None):
    req = build_request(method, path, body, _token())
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        raise DiscordError(e.code, e.read().decode("utf-8", "replace")) from e


def sniff_mime(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _resolve_guild(guild_id, request=_request):
    guilds = request("GET", "/users/@me/guilds")
    ids = {g["id"]: g.get("name", "") for g in guilds}
    if guild_id:
        if guild_id not in ids:
            raise ValueError(f"Bot はサーバー {guild_id} に入っていない。入っているのは {ids}")
        return guild_id
    if len(ids) != 1:
        raise ValueError(f"guild_id を指定すること。Bot が入っているサーバー: {ids}")
    return next(iter(ids))


def _summary(e, bot_id):
    return {"id": e["id"], "name": e["name"], "animated": e.get("animated", False),
            "usage": f"<{'a' if e.get('animated') else ''}:{e['name']}:{e['id']}>",
            "by_bot": (e.get("user") or {}).get("id") == bot_id,
            "uploaded_by": (e.get("user") or {}).get("username")}


def run(args, request=_request):
    action = (args.get("action") or "").strip()
    guild_id = (args.get("guild_id") or "").strip()
    if guild_id and not SNOWFLAKE_RE.match(guild_id):
        raise ValueError("guild_id は数字の ID")
    guild = _resolve_guild(guild_id, request)
    bot_id = request("GET", "/users/@me")["id"]

    if action == "list":
        emojis = request("GET", f"/guilds/{guild}/emojis")
        return {"guild_id": guild, "count": len(emojis), "emojis": [_summary(e, bot_id) for e in emojis]}

    if action == "create":
        name = (args.get("name") or "").strip()
        if not NAME_RE.match(name):
            raise ValueError("name は英数字とアンダースコアで 2〜32 文字")
        path = (args.get("image_path") or "").strip()
        if not path or not os.path.isfile(path):
            raise ValueError(f"image_path のファイルが無い: {path!r}")
        size = os.path.getsize(path)
        if size > MAX_BYTES:
            raise ValueError(f"画像が {size} バイト。256KB（{MAX_BYTES}）以下に縮めてから渡すこと（128x128 推奨）")
        with open(path, "rb") as f:
            data = f.read()
        mime = sniff_mime(data)
        if not mime:
            raise ValueError("PNG / JPEG / GIF / WebP の画像ではない")
        existing = request("GET", f"/guilds/{guild}/emojis")
        if any(e["name"] == name for e in existing):
            raise ValueError(f":{name}: は既にある。別の名前にするか、先に消すこと")
        image = f"data:{mime};base64,{base64.b64encode(data).decode()}"
        created = request("POST", f"/guilds/{guild}/emojis", {"name": name, "image": image})
        created.setdefault("user", {"id": bot_id})  # 作成の返りには user が付かない
        return {"created": _summary(created, bot_id), "guild_id": guild}

    if action == "delete":
        emoji_id = (args.get("emoji_id") or "").strip()
        name = (args.get("name") or "").strip()
        emojis = request("GET", f"/guilds/{guild}/emojis")
        hits = [e for e in emojis if (emoji_id and e["id"] == emoji_id) or (not emoji_id and e["name"] == name)]
        if not hits:
            raise ValueError("その絵文字は無い（emoji_id か name で指定）")
        target = hits[0]
        if (target.get("user") or {}).get("id") != bot_id:
            raise ValueError(f":{target['name']}: は Bot が登録したものではないので消せない。サーバーの管理者に頼むこと")
        request("DELETE", f"/guilds/{guild}/emojis/{target['id']}")
        return {"deleted": target["name"], "guild_id": guild}

    raise ValueError("action は list / create / delete")


def handle(args, **_kw):
    try:
        return json.dumps({"success": True, **run(args or {})}, ensure_ascii=False)
    except (ValueError, DiscordError) as e:
        return json.dumps({"success": False, "error": str(e)}, ensure_ascii=False)
    except Exception as e:  # noqa: BLE001 — ツールはエージェントに文字列で返す
        logger.exception("discord_emoji failed")
        return json.dumps({"success": False, "error": f"{type(e).__name__}: {e}"}, ensure_ascii=False)


SCHEMA = {
    "name": "discord_emoji",
    "description": (
        "Discord サーバーのカスタム絵文字（スタンプではない）を一覧・登録・削除する。"
        "list: 登録済みの絵文字（by_bot は自分が登録したもの）。"
        "create: name（英数字と _、2〜32 文字）と image_path（PNG/JPEG/GIF/WebP、256KB 以下。128x128 推奨）で登録する。"
        "縮小はしないので、大きい画像は先に縮めておく。"
        "delete: 自分（Bot）が登録した絵文字だけ消せる。部員が登録したものは消せない。"
        "画像の差し替えは delete してから同じ name で create する（Discord は絵文字の画像を書き換えられない）。"
        "登録したら usage の <:name:id> を本文に書けば絵文字として表示される。"),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["list", "create", "delete"]},
            "name": {"type": "string", "description": "create の絵文字名、または delete の対象名"},
            "image_path": {"type": "string", "description": "create する画像の絶対パス"},
            "emoji_id": {"type": "string", "description": "delete の対象 ID（name より優先）"},
            "guild_id": {"type": "string", "description": "サーバー ID。Bot が 1 サーバーにしか居なければ省略可"},
        },
        "required": ["action"],
        "additionalProperties": False,
    },
}


def register(ctx):
    ctx.register_tool(name="discord_emoji", toolset="discord_emoji", schema=SCHEMA, handler=handle,
                      check_fn=lambda: bool(_token()), emoji="😀",
                      description="Discord のカスタム絵文字を一覧・登録・削除する")
