#!/usr/bin/env python3
"""discord-emoji の決定的テスト。Discord API は偽物に差し替える（ネットワーク不使用）。
実行: python3 tests/test_discord_emoji.py   (依存なし・標準ライブラリのみ)
"""
import importlib.util
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    "discord_emoji", os.path.join(HERE, "..", "plugin", "discord-emoji", "__init__.py"))
de = importlib.util.module_from_spec(spec)
spec.loader.exec_module(de)

BOT = "900000000000000001"
GUILD = "1139436898478215202"
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64

_pass = _fail = 0


def check(name, cond, extra=""):
    global _pass, _fail
    _pass, _fail = (_pass + 1, _fail) if cond else (_pass, _fail + 1)
    print(("  ok   %s" if cond else "  FAIL %s  " + str(extra)) % name)


class FakeAPI:
    def __init__(self, guilds=(GUILD,)):
        self.guilds = list(guilds)
        self.emojis = [{"id": "1", "name": "fugu", "user": {"id": "42", "username": "ken"}},
                       {"id": "2", "name": "mine", "user": {"id": BOT, "username": "fugu"}}]
        self.calls = []

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        if method == "GET" and path.endswith("/emojis"):
            return [dict(e, user=e.get("user") or {"id": BOT}) for e in self.emojis]
        if path == "/users/@me/guilds":
            return [{"id": g, "name": "g"} for g in self.guilds]
        if path == "/users/@me":
            return {"id": BOT}
        if method == "POST":
            e = {"id": "3", "name": body["name"]}  # 本物も作成の返りに user は無い
            self.emojis.append(e)
            return e
        if method == "DELETE":
            self.emojis = [e for e in self.emojis if not path.endswith("/" + e["id"])]
            return None
        raise AssertionError(path)


def err(args, api):
    try:
        de.run(args, api)
    except ValueError as e:
        return str(e)
    return None


def png(data=PNG):
    f = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    f.write(data)
    f.close()
    return f.name


print("list")
out = de.run({"action": "list"}, FakeAPI())
check("count", out["count"] == 2)
check("by_bot", [e["by_bot"] for e in out["emojis"]] == [False, True])
check("usage", out["emojis"][0]["usage"] == "<:fugu:1>")

print("guild")
check("multi guild needs id", "guild_id" in (err({"action": "list"}, FakeAPI(guilds=(GUILD, "123456789012345678"))) or ""))
check("unknown guild", err({"action": "list", "guild_id": "123456789012345678"}, FakeAPI()) is not None)

print("create")
api = FakeAPI()
out = de.run({"action": "create", "name": "fugu_thug", "image_path": png()}, api)
post = [c for c in api.calls if c[0] == "POST"][0]
check("posted data uri", post[2]["image"].startswith("data:image/png;base64,"))
check("created usage", out["created"]["usage"] == "<:fugu_thug:3>")
check("bad name", err({"action": "create", "name": "ふぐ", "image_path": png()}, FakeAPI()) is not None)
check("duplicate", "既に" in (err({"action": "create", "name": "fugu", "image_path": png()}, FakeAPI()) or ""))
check("too big", "256KB" in (err({"action": "create", "name": "big", "image_path": png(PNG + b"\0" * de.MAX_BYTES)}, FakeAPI()) or ""))
check("not image", err({"action": "create", "name": "txt", "image_path": png(b"hello")}, FakeAPI()) is not None)
check("missing file", err({"action": "create", "name": "x_x", "image_path": "/nope.png"}, FakeAPI()) is not None)

print("delete")
api = FakeAPI()
check("others' emoji refused", "消せない" in (err({"action": "delete", "name": "fugu"}, api) or ""))
check("no DELETE sent", not any(c[0] == "DELETE" for c in api.calls))
out = de.run({"action": "delete", "name": "mine"}, api)
check("own emoji deleted", out["deleted"] == "mine" and len(api.emojis) == 1)

print("request")
r = de.build_request("DELETE", "/guilds/1/emojis/2", token="t")
check("DELETE has no body/content-type", r.data is None and r.get_header("Content-type") is None)
r = de.build_request("POST", "/guilds/1/emojis", {"name": "x"}, token="t")
check("POST is json", r.get_header("Content-type") == "application/json" and r.data == b'{"name": "x"}')
check("created by_bot", de.run({"action": "create", "name": "new_one", "image_path": png()}, FakeAPI())["created"]["by_bot"])

print("\n%d passed, %d failed" % (_pass, _fail))
sys.exit(1 if _fail else 0)
