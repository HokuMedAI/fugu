#!/usr/bin/env python3
"""member-persona — LINE/Discord のメンバーを識別し、人物像を"ひっそり"育てる。

設計:
  - 主キー = 不透明な自動生成ID `p_xxxxxx`（人は見ない。display_name で認識）
  - 識別レジストリ = people.json（id-keyed dict, フラット discord_id/line_id）
  - 印象ログ = impressions/<id>.jsonl（append-only。ふぐが会話で感じたことを溜める）
  - 人物サマリ = person.summary（①から蒸留した短い像。resolve で読むのはコレだけ）

subcommands (全て JSON を stdout に):
  resolve   --platform <line|discord> --user-id <id> [--display-name N] [--group-id G] [--no-fetch]
  impress   (--id P | --platform p --user-id id) --text "..." [--ctx "..."]   # ①へ静かに追記
  get       --id P [--limit N]                    # 人物 + 直近の印象
  find      --name "かつお"                        # 名前でファジー検索(→summary/印象付き)
  list
  set-summary --id P --text "..."                 # ②を更新(夜間cronの蒸留が使う)
  distill-input [--since-hours H]                  # ②の再蒸留が要る人を列挙(cron用)
  link      --id P --platform p --user-id id [--display-name N]
  merge     --into P --from Q

storage base: env PERSONA_BASE or /opt/data/persona
LINE 表示名は /v2/bot/profile → group member をフォールバックで取得（失敗しても None、例外にしない）。
token: scripts/persona/line_token.txt → env LINE_CHANNEL_ACCESS_TOKEN。
"""
import argparse
import datetime
import difflib
import fcntl
import json
import os
import re
import secrets
import sys
import urllib.error
import urllib.request

BASE = os.environ.get("PERSONA_BASE", "/opt/data/persona")
PEOPLE = os.path.join(BASE, "people.json")
IMPRESS_DIR = os.path.join(BASE, "impressions")
LOCK_FILE = os.path.join(BASE, ".lock")

_TOKEN_FILES = [
    "/opt/data/scripts/persona/line_token.txt",
]
FUZZY_THRESHOLD = 0.6


# ---------- helpers ----------
def _now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _norm(s):
    return re.sub(r"\s+", "", (s or "").strip().lower())


def _ensure_dirs():
    os.makedirs(IMPRESS_DIR, exist_ok=True)


def _load():
    _ensure_dirs()
    try:
        with open(PEOPLE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        data = {"version": 2, "people": {}}
    data.setdefault("people", {})
    return data


def _save(data):
    _ensure_dirs()
    tmp = PEOPLE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, PEOPLE)


class _Lock:
    def __enter__(self):
        _ensure_dirs()
        self._f = open(LOCK_FILE, "w")
        fcntl.flock(self._f, fcntl.LOCK_EX)
        return self

    def __exit__(self, *exc):
        fcntl.flock(self._f, fcntl.LOCK_UN)
        self._f.close()


def _new_id(data):
    while True:
        pid = "p_" + secrets.token_hex(3)   # p_ + 6 hex
        if pid not in data["people"]:
            return pid


def _index(data):
    """Build reverse index {platform:user_id -> id} from flat discord_id/line_id."""
    idx = {}
    for pid, p in data["people"].items():
        for plat in ("discord", "line"):
            uid = p.get(f"{plat}_id")
            if uid:
                idx[f"{plat}:{uid}"] = pid
    return idx


def _impress_path(pid):
    return os.path.join(IMPRESS_DIR, f"{pid}.jsonl")


def _read_impressions(pid):
    out = []
    try:
        with open(_impress_path(pid), encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
    except OSError:
        pass
    return out


def _add_alias(person, name):
    if not name:
        return
    person.setdefault("aliases", [])
    if name != person.get("display_name") and name not in person["aliases"]:
        person["aliases"].append(name)


def _blank_person():
    return {
        "display_name": None, "aliases": [],
        "discord_id": None, "line_id": None,
        "summary": "", "summary_updated_at": None,
        "created_at": _now(), "updated_at": _now(),
    }


# ---------- LINE name ----------
def _line_token():
    for p in _TOKEN_FILES:
        try:
            with open(p, encoding="utf-8") as f:
                t = f.read().strip()
                if t:
                    return t
        except OSError:
            pass
    return os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "").strip()


def _line_get(url, tok):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {tok}"}, method="GET")
    try:
        resp = urllib.request.urlopen(req, timeout=15)
        return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.HTTPError, urllib.error.URLError, ValueError):
        return None


def fetch_line_name(user_id, group_id=None):
    """LINE の表示名を引く。webhook は displayName を含まないのでここで API を叩く。

    /v2/bot/profile/{userId} は **bot と友だちのユーザーしか引けない** (他は 404)。
    グループ/ルームのメンバーは専用エンドポイントで引く。こちらは友だちでなくても
    200 が返るので、サークルのメンバーはほぼこちらで解決する。

    エンドポイントの末尾に /profile は **付かない** (付けると常に 404 になり、
    友だち以外が全員未解決のまま残る)。id の先頭で group (C...) と room (R...)
    を判別する。
    """
    tok = _line_token()
    if not tok:
        return None
    data = _line_get(f"https://api.line.me/v2/bot/profile/{user_id}", tok)
    if data and data.get("displayName"):
        return data["displayName"]
    if group_id:
        kind = "room" if group_id.startswith("R") else "group"
        data = _line_get(
            f"https://api.line.me/v2/bot/{kind}/{group_id}/member/{user_id}", tok)
        if data and data.get("displayName"):
            return data["displayName"]
    return None


def _best_match(data, name):
    target = _norm(name)
    if not target:
        return None, 0.0
    best_pid, best = None, 0.0
    for pid, p in data["people"].items():
        for c in [p.get("display_name", "")] + p.get("aliases", []):
            score = difflib.SequenceMatcher(None, target, _norm(c)).ratio()
            if score > best:
                best_pid, best = pid, score
    return best_pid, round(best, 3)


# ---------- resolve ----------
def resolve(platform, user_id, display_name=None, group_id=None, no_fetch=False):
    platform = platform.strip().lower()
    with _Lock():
        data = _load()
        idx = _index(data)
        key = f"{platform}:{user_id}"

        if key in idx:                        # 既知
            pid = idx[key]
            person = data["people"][pid]
            name = display_name
            if not name and platform == "line" and not no_fetch and not person.get("display_name"):
                name = fetch_line_name(user_id, group_id)
            if name and not person.get("display_name"):
                person["display_name"] = name
            elif name:
                _add_alias(person, name)
            person["updated_at"] = _now()
            _save(data)
            return {"id": pid, "display_name": person.get("display_name") or user_id,
                    "name_to_use": person.get("display_name") or user_id,
                    "summary": person.get("summary", ""), "is_new": False, "suggestion": None}

        # 未知 → 自動 stub 作成
        name = display_name
        if not name and platform == "line" and not no_fetch:
            name = fetch_line_name(user_id, group_id)

        suggestion = None
        if name:
            mpid, score = _best_match(data, name)
            if mpid and score >= FUZZY_THRESHOLD:
                suggestion = {"id": mpid, "display_name": data["people"][mpid].get("display_name"),
                              "score": score,
                              "hint": f"same person? persona.py link --id {mpid} "
                                      f"--platform {platform} --user-id {user_id}"}

        pid = _new_id(data)
        person = _blank_person()
        person["display_name"] = name
        person[f"{platform}_id"] = user_id
        data["people"][pid] = person
        _save(data)
        return {"id": pid, "display_name": name or user_id,
                "name_to_use": name or user_id, "summary": "",
                "is_new": True, "suggestion": suggestion}


# ---------- impress (①へ静かに追記) ----------
def impress(pid, text, ctx=None):
    _ensure_dirs()
    entry = {"at": _now(), "text": text.strip()}
    if ctx:
        entry["ctx"] = ctx
    with open(_impress_path(pid), "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    with _Lock():
        data = _load()
        if pid in data["people"]:
            data["people"][pid]["updated_at"] = _now()
            _save(data)
    return entry


# ---------- subcommand wrappers ----------
def cmd_resolve(a):
    return resolve(a.platform, a.user_id, a.display_name, a.group_id, a.no_fetch)


def _resolve_pid(a):
    """--id 優先。無ければ --platform/--user-id から解決(必要なら作成)。"""
    if getattr(a, "id", None):
        return a.id
    if getattr(a, "platform", None) and getattr(a, "user_id", None):
        return resolve(a.platform, a.user_id, getattr(a, "display_name", None),
                       getattr(a, "group_id", None))["id"]
    return None


def cmd_impress(a):
    pid = _resolve_pid(a)
    if not pid:
        return {"error": "need --id or (--platform and --user-id)"}
    data = _load()
    if pid not in data["people"]:
        return {"error": f"unknown person {pid}"}
    entry = impress(pid, a.text, a.ctx)
    return {"id": pid, "impressed": entry}


def cmd_get(a):
    data = _load()
    if a.id not in data["people"]:
        return {"error": f"unknown person {a.id}"}
    imp = _read_impressions(a.id)
    return {"id": a.id, "person": data["people"][a.id],
            "impressions": imp[-a.limit:], "impression_count": len(imp)}


def cmd_set_summary(a):
    with _Lock():
        data = _load()
        if a.id not in data["people"]:
            return {"error": f"unknown person {a.id}"}
        data["people"][a.id]["summary"] = a.text.strip()
        data["people"][a.id]["summary_updated_at"] = _now()
        data["people"][a.id]["updated_at"] = _now()
        _save(data)
    return {"id": a.id, "summary": a.text.strip()}


def cmd_distill_input(a):
    """②の再蒸留が必要な人（=最後の蒸留以降に新しい印象がある人）を列挙。
    cron(--script)で stdout をエージェントに注入し、各人の summary を更新させる。
    対象ゼロなら NO_UPDATES（→ エージェントは [SILENT]）。"""
    data = _load()
    blocks = []
    for pid, p in data["people"].items():
        imp = _read_impressions(pid)
        if not imp:
            continue
        last = p.get("summary_updated_at")
        new = [e for e in imp if (last is None or e.get("at", "") > last)]
        if not new:
            continue
        lines = "\n".join(f"  - {e.get('at','')[:16]} {e.get('text','')}"
                          f"{(' ['+e['ctx']+']') if e.get('ctx') else ''}" for e in new)
        blocks.append(
            f"### {pid}  {p.get('display_name') or '(名前未確定)'}\n"
            f"現在のサマリ: {p.get('summary') or '(まだ無い)'}\n"
            f"新しい印象:\n{lines}")
    if not blocks:
        print("NO_UPDATES")
        return None
    print("以下の各メンバーについて、現在のサマリと新しい印象をふまえ、"
          "短く(1〜2文)やさしい人物像に更新し、\n"
          "`python3 /opt/data/scripts/persona/persona.py set-summary --id <id> --text \"...\"` "
          "を各人ぶん静かに実行してください。害のある/センシティブな内容は書かないこと。\n")
    print("\n\n".join(blocks))
    return None


def cmd_list(a):
    data = _load()
    out = []
    for pid, p in data["people"].items():
        out.append({"id": pid, "display_name": p.get("display_name"),
                    "aliases": p.get("aliases", []),
                    "discord_id": p.get("discord_id"), "line_id": p.get("line_id"),
                    "summary": p.get("summary", "")})
    return {"count": len(out), "people": out}


def cmd_find(a):
    data = _load()
    q = _norm(a.name)
    results = []
    for pid, p in data["people"].items():
        score = 0.0
        for n in [p.get("display_name", "")] + p.get("aliases", []):
            nn = _norm(n)
            if not nn:
                continue
            s = difflib.SequenceMatcher(None, q, nn).ratio()
            if q and (q in nn or nn in q):
                s = max(s, 0.9)
            score = max(score, s)
        if score >= 0.4:
            imp = _read_impressions(pid)
            results.append({"id": pid, "display_name": p.get("display_name"),
                            "aliases": p.get("aliases", []), "score": round(score, 3),
                            "summary": p.get("summary", ""),
                            "recent_impressions": [e.get("text") for e in imp[-5:]]})
    results.sort(key=lambda r: r["score"], reverse=True)
    return {"query": a.name, "count": len(results), "matches": results[:5]}


def cmd_link(a):
    platform = a.platform.strip().lower()
    with _Lock():
        data = _load()
        if a.id not in data["people"]:
            return {"error": f"unknown person {a.id}"}
        person = data["people"][a.id]
        # 他レコードが同じ ID を持っていたら剥がす
        for pid, p in data["people"].items():
            if pid != a.id and p.get(f"{platform}_id") == a.user_id:
                p[f"{platform}_id"] = None
        person[f"{platform}_id"] = a.user_id
        _add_alias(person, a.display_name)
        person["updated_at"] = _now()
        _save(data)
        return {"id": a.id, "linked": f"{platform}:{a.user_id}",
                "display_name": person.get("display_name")}


def cmd_merge(a):
    src_id = getattr(a, "from")
    with _Lock():
        data = _load()
        if a.into not in data["people"] or src_id not in data["people"]:
            return {"error": "unknown person id(s)"}
        dst, src = data["people"][a.into], data["people"][src_id]
        for plat in ("discord", "line"):
            if not dst.get(f"{plat}_id") and src.get(f"{plat}_id"):
                dst[f"{plat}_id"] = src[f"{plat}_id"]
        _add_alias(dst, src.get("display_name"))
        for al in src.get("aliases", []):
            _add_alias(dst, al)
        if not dst.get("display_name"):
            dst["display_name"] = src.get("display_name")
        dst["updated_at"] = _now()
        _save(data)
    # 印象ログを結合
    src_imp = _impress_path(src_id)
    if os.path.exists(src_imp):
        with open(src_imp, encoding="utf-8") as f:
            extra = f.read()
        with open(_impress_path(a.into), "a", encoding="utf-8") as f:
            f.write(extra)
        os.remove(src_imp)
    with _Lock():
        data = _load()
        data["people"].pop(src_id, None)
        _save(data)
    return {"merged_into": a.into, "removed": src_id, "display_name": dst.get("display_name")}


def main():
    ap = argparse.ArgumentParser(description="member-persona registry + impressions")
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("resolve")
    r.add_argument("--platform", required=True)
    r.add_argument("--user-id", required=True)
    r.add_argument("--display-name", default=None)
    r.add_argument("--group-id", default=None)
    r.add_argument("--no-fetch", action="store_true")
    r.set_defaults(func=cmd_resolve)

    im = sub.add_parser("impress")
    im.add_argument("--id", default=None)
    im.add_argument("--platform", default=None)
    im.add_argument("--user-id", default=None)
    im.add_argument("--display-name", default=None)
    im.add_argument("--group-id", default=None)
    im.add_argument("--text", required=True)
    im.add_argument("--ctx", default=None)
    im.set_defaults(func=cmd_impress)

    g = sub.add_parser("get")
    g.add_argument("--id", required=True)
    g.add_argument("--limit", type=int, default=10)
    g.set_defaults(func=cmd_get)

    ss = sub.add_parser("set-summary")
    ss.add_argument("--id", required=True)
    ss.add_argument("--text", required=True)
    ss.set_defaults(func=cmd_set_summary)

    di = sub.add_parser("distill-input")
    di.add_argument("--since-hours", type=int, default=0)
    di.set_defaults(func=cmd_distill_input)

    ls = sub.add_parser("list")
    ls.set_defaults(func=cmd_list)

    fd = sub.add_parser("find")
    fd.add_argument("--name", required=True)
    fd.set_defaults(func=cmd_find)

    lk = sub.add_parser("link")
    lk.add_argument("--id", required=True)
    lk.add_argument("--platform", required=True)
    lk.add_argument("--user-id", required=True)
    lk.add_argument("--display-name", default=None)
    lk.set_defaults(func=cmd_link)

    mg = sub.add_parser("merge")
    mg.add_argument("--into", required=True)
    mg.add_argument("--from", required=True)
    mg.set_defaults(func=cmd_merge)

    args = ap.parse_args()
    try:
        result = args.func(args)
    except Exception as e:
        result = {"error": f"{type(e).__name__}: {e}"}
    if result is not None:      # distill-input prints itself
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
