#!/usr/bin/env python3
"""persona.py の決定的テスト。ネットワーク不使用、PERSONA_BASE を一時ディレクトリに向ける。
実行: python3 tests/test_persona.py   (依存なし・標準ライブラリのみ)
"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp(prefix="persona-test-")
os.environ["PERSONA_BASE"] = TMP
# LINE fetch を確実に無効化（トークン無し環境でもテストが揺れないように）
os.environ.pop("LINE_CHANNEL_ACCESS_TOKEN", None)
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import persona  # noqa: E402
persona._TOKEN_FILES = []  # トークンファイルも参照させない

_pass = _fail = 0


def check(name, cond, extra=""):
    global _pass, _fail
    if cond:
        _pass += 1
        print("  ok   %s" % name)
    else:
        _fail += 1
        print("  FAIL %s  %s" % (name, extra))


class NS:  # argparse.Namespace 代替
    def __init__(self, **kw):
        self.__dict__.update(kw)


# --- resolve: 新規作成 → 不透明ID・is_new ---
r1 = persona.resolve("discord", "D111", display_name="遠田建")
check("resolve 新規 is_new", r1["is_new"] is True)
check("resolve 不透明ID形式", r1["id"].startswith("p_") and len(r1["id"]) == 8, r1["id"])
check("resolve display_name", r1["display_name"] == "遠田建")
pid = r1["id"]

# --- resolve: 同じIDは同一人物(冪等) ---
r2 = persona.resolve("discord", "D111")
check("resolve 冪等(同一id)", r2["id"] == pid and r2["is_new"] is False)

# --- LINE 未知(表示名なし・fetch無効) → user_id 名でstub、別レコード ---
rl = persona.resolve("line", "U999", no_fetch=True)
check("resolve LINE新規は別人", rl["id"] != pid and rl["is_new"] is True)
check("resolve LINE名なしは user_id 代替", rl["display_name"] == "U999")

# --- link: LINE識別を遠田建へ紐付け → 1人に統合 ---
lk = persona.cmd_link(NS(id=pid, platform="line", user_id="U999", display_name="えんだ"))
check("link 成功", lk.get("linked") == "line:U999")
r3 = persona.resolve("line", "U999", no_fetch=True)
check("link後 LINEも同一人物", r3["id"] == pid)
# 元のLINE stub は line_id を剥がされている
check("link 元stubのline_id剥がし", persona._load()["people"][rl["id"]]["line_id"] is None)

# --- impress: 印象ログ追記(ひっそり) ---
persona.cmd_impress(NS(id=pid, platform=None, user_id=None, display_name=None,
                       group_id=None, text="占いをよく頼む", ctx="discord"))
persona.cmd_impress(NS(id=pid, platform=None, user_id=None, display_name=None,
                       group_id=None, text="発表前は緊張しがち", ctx="line"))
g = persona.cmd_get(NS(id=pid, limit=10))
check("impress 2件記録", g["impression_count"] == 2)
check("impress 内容", g["impressions"][0]["text"] == "占いをよく頼む")

# --- impress: --id 無しでも platform/user-id から解決して追記 ---
persona.cmd_impress(NS(id=None, platform="discord", user_id="D111", display_name=None,
                       group_id=None, text="Python好き", ctx=None))
check("impress via platform/user-id", persona.cmd_get(NS(id=pid, limit=10))["impression_count"] == 3)

# --- distill-input: 新しい印象があるので対象に出る ---
import io
buf = io.StringIO(); old = sys.stdout; sys.stdout = buf
persona.cmd_distill_input(NS(since_hours=0)); sys.stdout = old
out = buf.getvalue()
check("distill-input に対象が出る", pid in out and "占いをよく頼む" in out, out[:120])

# --- set-summary → distill 済みになり、対象から消える ---
persona.cmd_set_summary(NS(id=pid, text="会長。占いをよく頼む常連。発表前は少し緊張。"))
check("summary 反映", persona._load()["people"][pid]["summary"].startswith("会長"))
buf = io.StringIO(); sys.stdout = buf
persona.cmd_distill_input(NS(since_hours=0)); sys.stdout = old
check("distill-input 蒸留後は対象外(NO_UPDATES)", buf.getvalue().strip() == "NO_UPDATES")

# --- resolve が summary を返す(パーソナライズ用) ---
check("resolve が summary を返す", persona.resolve("discord", "D111")["summary"].startswith("会長"))

# --- find: 名前ファジー検索 ---
fd = persona.cmd_find(NS(name="えんだ"))
check("find ヒット", fd["count"] >= 1 and fd["matches"][0]["id"] == pid)
check("find に summary/印象", fd["matches"][0]["summary"].startswith("会長")
      and "占いをよく頼む" in fd["matches"][0]["recent_impressions"])

# --- merge: 重複人物を統合(印象ログも結合) ---
dup = persona.resolve("discord", "D222", display_name="かつお")
persona.cmd_impress(NS(id=dup["id"], platform=None, user_id=None, display_name=None,
                       group_id=None, text="カレー好き", ctx=None))
mg = persona.cmd_merge(NS(into=pid, **{"from": dup["id"]}))
check("merge 実行", mg.get("merged_into") == pid)
check("merge 元削除", dup["id"] not in persona._load()["people"])
allimp = [e["text"] for e in persona._read_impressions(pid)]
check("merge 印象ログ結合", "カレー好き" in allimp)

# --- list ---
lst = persona.cmd_list(NS())
check("list 人数", lst["count"] == 2)  # 遠田建 + 元LINE stub(rl, 空)

print("\n%d passed, %d failed" % (_pass, _fail))
sys.exit(1 if _fail else 0)
