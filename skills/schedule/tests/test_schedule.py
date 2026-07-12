#!/usr/bin/env python3
"""schedule.py の決定的テスト。ライブ ICS には一切触れず fixtures/kitai.ics だけ使う。

実行: python3 tests/test_schedule.py   (pytest 不要, 依存は dateutil のみ)
基準日は 2026年7月 (fixture の定期イベントが展開される月)。
"""
import datetime as dt
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import schedule  # noqa: E402

FIXTURE = os.path.join(HERE, "fixtures", "kitai.ics")
EVENTS = schedule.parse_ics(open(FIXTURE, encoding="utf-8").read())

_pass = _fail = 0


def check(name, got, want):
    global _pass, _fail
    if got == want:
        _pass += 1
        print("  ok   %s" % name)
    else:
        _fail += 1
        print("  FAIL %s" % name)
        print("    --- got ---\n%s" % _indent(got))
        print("    --- want --\n%s" % _indent(want))


def _indent(s):
    return "\n".join("      " + ln for ln in str(s).splitlines())


# ---------- day ----------
# 7/8 = 第2水: 勉強会 + 全体ミーティング
check("day 7/8 (第2水, 2件)",
      schedule.render_day(EVENTS, dt.date(2026, 7, 8)),
      "【7月8日（水）の予定】\n"
      "16:30〜18:00 勉強会\n"
      "18:00〜19:00 全体ミーティング")

# 7/22 = 第4水: 勉強会 + 定期レクチャー
check("day 7/22 (第4水, 定期レク)",
      schedule.render_day(EVENTS, dt.date(2026, 7, 22)),
      "【7月22日（水）の予定】\n"
      "16:30〜18:00 勉強会\n"
      "18:00〜19:00 定期レクチャー")

# 7/17 = 第3金: 研究ミーティングのみ
check("day 7/17 (第3金)",
      schedule.render_day(EVENTS, dt.date(2026, 7, 17)),
      "【7月17日（金）の予定】\n"
      "18:00〜19:00 研究ミーティング")

# 7/2 = 木: もくもく会
check("day 7/2 (木, もくもく会)",
      schedule.render_day(EVENTS, dt.date(2026, 7, 2)),
      "【7月2日（木）の予定】\n"
      "16:30〜18:00 もくもく会")

# 7/10 = 第2金: 該当なし → NO_EVENTS
check("day 7/10 (該当なし)",
      schedule.render_day(EVENTS, dt.date(2026, 7, 10)),
      "NO_EVENTS")

# 7/5 = 日: 該当なし
check("day 7/5 (日, 該当なし)",
      schedule.render_day(EVENTS, dt.date(2026, 7, 5)),
      "NO_EVENTS")


# ---------- parse_day_arg (相対日付) ----------
BASE = dt.date(2026, 7, 8)  # 水
check("arg None → 今日", schedule.parse_day_arg(None, BASE), BASE)
check("arg tomorrow", schedule.parse_day_arg("tomorrow", BASE), dt.date(2026, 7, 9))
check("arg 明日", schedule.parse_day_arg("明日", BASE), dt.date(2026, 7, 9))
check("arg 昨日", schedule.parse_day_arg("昨日", BASE), dt.date(2026, 7, 7))
check("arg +7", schedule.parse_day_arg("+7", BASE), dt.date(2026, 7, 15))
check("arg 絶対日付", schedule.parse_day_arg("2026-07-22", BASE), dt.date(2026, 7, 22))
# 「明日の予定」= 7/9(木) もくもく会 が返るか(結合)
check("render 明日(7/8基準)→もくもく会",
      schedule.render_day(EVENTS, schedule.parse_day_arg("明日", BASE)),
      "【7月9日（木）の予定】\n16:30〜18:00 もくもく会")


# ---------- month categorized ----------
check("month 2026-07 categorized",
      schedule.render_month(EVENTS, 2026, 7, "categorized"),
      "《2026年7月の予定》\n"
      "\n"
      "【基本イベント】\n"
      "7/1（水）16:30〜18:00 勉強会\n"
      "7/8（水）\n"
      "　16:30〜18:00 勉強会\n"
      "　18:00〜19:00 全体ミーティング\n"
      "7/15（水）16:30〜18:00 勉強会\n"
      "7/22（水）\n"
      "　16:30〜18:00 勉強会\n"
      "　18:00〜19:00 定期レクチャー\n"
      "7/29（水）16:30〜18:00 勉強会\n"
      "\n"
      "【もくもく会】（自由参加） 16:30〜18:00\n"
      "7/2(木)、7/9(木)、7/16(木)、7/23(木)、7/30(木)\n"
      "\n"
      "【研究ミーティング】（対象メンバー） 18:00〜19:00\n"
      "7/3(金)、7/17(金)")


# ---------- 展開の妥当性(件数) ----------
# 7月: 勉強会5(水) + もくもく会5(木) + 全体MT1 + 定期レク1 + 研究MT2 = 14
m_start, m_end = schedule._month_window(2026, 7)
occ = schedule.occurrences_in(EVENTS, m_start, m_end)
check("month 7 総インスタンス数", len(occ), 14)

# 隣接月に漏れない: 8月の勉強会は水(8/5,12,19,26)=4
m_start8, m_end8 = schedule._month_window(2026, 8)
occ8 = schedule.occurrences_in(EVENTS, m_start8, m_end8)
check("month 8 勉強会数", sum(1 for o in occ8 if o[2] == "勉強会"), 4)

# 空月(定期イベントは2026年始まりなので2025年12月は全部開始前=0)
m12s, m12e = schedule._month_window(2025, 12)
check("2025-12 は開始前で空",
      schedule.render_month(EVENTS, 2025, 12, "categorized"), "NO_EVENTS")


print("\n%d passed, %d failed" % (_pass, _fail))
sys.exit(1 if _fail else 0)
