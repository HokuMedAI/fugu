#!/usr/bin/env python3
"""北医AI研カレンダー(private ICS) を読み、指定日 / 指定月の予定を整形出力する。

エージェントはこの出力を「そのまま」使い、時流の一言だけ添える。
予定の中身(日時・名前)は決して書き換えない。

subcommands:
  day   [YYYY-MM-DD]        その日の予定 (既定: 今日 JST)
  month [YYYY-MM] --format  その月の予定まとめ (既定: 今月 JST)

ICS ソースは  --file / --url / env SCHEDULE_ICS_URL / 既定ファイル の順で解決。
予定ゼロなら "NO_EVENTS" とだけ出す (= エージェントは黙る合図)。

計算はすべて定期イベント(RRULE)からの展開。固定文字列は無い。
定期予定のスポット変更/取消は EXDATE と RECURRENCE-ID(同一 UID の上書き VEVENT)の
両方で来るので、どちらも展開時に効かせる。
"""
import argparse
import datetime as dt
import os
import sys
import urllib.request
from itertools import groupby
from zoneinfo import ZoneInfo

JST = ZoneInfo("Asia/Tokyo")
_WD_CODE = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}
DEFAULT_URL_FILE = "/opt/data/scripts/schedule/ics_url.txt"
WD_JP = ["月", "火", "水", "木", "金", "土", "日"]

# サークル運用のカテゴリ分け(月次 categorized 用)
CORE = ["勉強会", "全体ミーティング", "定期レクチャー"]      # 基本イベント(日毎)
SECTIONS = [                                                  # 別枠(開催日まとめ)
    ("もくもく会", "（自由参加）"),
    ("研究ミーティング", "（対象メンバー）"),
]


# ---------- ICS ソース解決 / 取得 ----------
def resolve_source(cli_url, cli_file):
    if cli_file:
        return ("file", cli_file)
    if cli_url:
        return ("url", cli_url)
    if os.environ.get("SCHEDULE_ICS_URL"):
        return ("url", os.environ["SCHEDULE_ICS_URL"])
    if os.path.exists(DEFAULT_URL_FILE):
        with open(DEFAULT_URL_FILE) as f:
            return ("url", f.read().strip())
    sys.exit("ICS ソース未指定 (--file / --url / SCHEDULE_ICS_URL / %s)" % DEFAULT_URL_FILE)


def load_ics(kind, ref):
    if kind == "file":
        with open(ref, encoding="utf-8") as f:
            return f.read()
    with urllib.request.urlopen(ref, timeout=20) as r:
        return r.read().decode("utf-8")


# ---------- パース ----------
def unfold(text):
    # RFC5545 行折り返し: 次行が空白始まりなら前行の続き
    out = []
    for line in text.splitlines():
        if line[:1] in (" ", "\t") and out:
            out[-1] += line[1:]
        else:
            out.append(line)
    return out


def parse_dt(val, params):
    # val 例: 20260722T180000 / 20260722(DATE) / 20260722T090000Z
    tzid = params.get("TZID")
    if val.endswith("Z"):
        return (dt.datetime.strptime(val, "%Y%m%dT%H%M%SZ")
                .replace(tzinfo=dt.timezone.utc).astimezone(JST))
    if "T" in val:
        naive = dt.datetime.strptime(val, "%Y%m%dT%H%M%S")
        return naive.replace(tzinfo=ZoneInfo(tzid) if tzid else JST)
    d = dt.datetime.strptime(val, "%Y%m%d")   # 終日
    return d.replace(tzinfo=JST)


def parse_events(lines):
    events, cur = [], None
    for line in lines:
        if line == "BEGIN:VEVENT":
            cur = {"exdate": []}
        elif line == "END:VEVENT":
            if cur:
                events.append(cur)
            cur = None
        elif cur is not None and ":" in line:
            key, val = line.split(":", 1)
            name, _, rawparams = key.partition(";")
            params = {}
            for p in rawparams.split(";"):
                if "=" in p:
                    k, v = p.split("=", 1)
                    params[k] = v
            if name == "DTSTART":
                cur["start"] = parse_dt(val, params)
                cur["all_day"] = "T" not in val
            elif name == "DTEND":
                cur["end"] = parse_dt(val, params)
            elif name == "SUMMARY":
                cur["summary"] = val.replace("\\,", ",").replace("\\n", " ").strip()
            elif name == "RRULE":
                cur["rrule"] = val
            elif name == "EXDATE":
                for piece in val.split(","):
                    cur["exdate"].append(parse_dt(piece, params))
            elif name == "UID":
                cur["uid"] = val.strip()
            elif name == "RECURRENCE-ID":
                # この VEVENT は「同一 UID の定期イベントの、この回だけの上書き」
                cur["recurrence_id"] = parse_dt(val, params)
            elif name == "STATUS":
                cur["status"] = val.strip().upper()
    return events


def parse_ics(text):
    return parse_events(unfold(text))


# ---------- 展開 ----------
def _parse_rrule(rrule):
    """RRULE 文字列を dict に。FREQ/BYDAY/INTERVAL/UNTIL/COUNT のみ扱う。"""
    parts = {}
    for kv in rrule.split(";"):
        if "=" in kv:
            k, v = kv.split("=", 1)
            parts[k.upper()] = v
    return parts


def _rrule_hits_date(ev, d):
    """定期イベント ev がカレンダー日 d(date) に発生するか(stdlib自前展開)。
    対応: FREQ=WEEKLY;BYDAY=<codes> / FREQ=MONTHLY;BYDAY=nWD（n は ±、-1=最終週）。
    INTERVAL/UNTIL/COUNT も一応尊重。"""
    r = _parse_rrule(ev["rrule"])
    start = ev["start"].astimezone(JST)
    if d < start.date():
        return False
    until = r.get("UNTIL")
    if until:
        try:
            ud = dt.datetime.strptime(until[:8], "%Y%m%d").date()
            if d > ud:
                return False
        except ValueError:
            pass
    interval = int(r.get("INTERVAL", "1") or "1")
    freq = r.get("FREQ", "").upper()
    byday = r.get("BYDAY", "")

    if freq == "WEEKLY":
        codes = {c[-2:] for c in byday.split(",") if c} or {list(_WD_CODE)[start.weekday()]}
        if _WD_CODE.get(d.strftime("%a").upper()[:2]) is None:
            pass
        if d.weekday() not in {_WD_CODE[c] for c in codes if c in _WD_CODE}:
            return False
        # interval 週: start の週(月曜起点)からの週差
        s_monday = start.date() - dt.timedelta(days=start.weekday())
        d_monday = d - dt.timedelta(days=d.weekday())
        weeks = (d_monday - s_monday).days // 7
        return weeks >= 0 and weeks % interval == 0

    if freq == "MONTHLY":
        for tok in byday.split(","):
            tok = tok.strip()
            if not tok:
                continue
            code = tok[-2:]
            n = tok[:-2] or "1"
            wd = _WD_CODE.get(code)
            if wd is None or d.weekday() != wd:
                continue
            n = int(n)
            if n > 0:
                if (d.day - 1) // 7 + 1 == n:
                    return True
            else:  # 末尾から (-1 = 最終)
                import calendar
                last = calendar.monthrange(d.year, d.month)[1]
                if (last - d.day) // 7 == (-n - 1):
                    return True
        return False

    if freq in ("DAILY", ""):
        return freq == "DAILY"
    return False


def _split_overrides(events):
    """RECURRENCE-ID 付き VEVENT は「同一 UID の定期イベントの、その回だけの上書き」。
    (uid, 元の開催日) -> 上書き VEVENT の dict と、それ以外(master/単発)に分ける。
    Google カレンダーは定期予定のスポット変更をこの形で吐く(取消は EXDATE か
    STATUS:CANCELLED)。分けずに読むと親の展開と上書きが二重に出る。"""
    masters, overrides = [], {}
    for ev in events:
        rid = ev.get("recurrence_id")
        if rid is None:
            masters.append(ev)
        else:
            overrides[(ev.get("uid"), rid.astimezone(JST).date())] = ev
    return masters, overrides


def _instance(ev, win_start, win_end, out):
    """単発 VEVENT(= 上書き後の回も含む)を、窓に入るなら out に足す。"""
    if "start" not in ev or ev.get("status") == "CANCELLED":
        return
    start = ev["start"].astimezone(JST)
    if not (win_start <= start < win_end):
        return
    dur = (ev["end"] - ev["start"]) if ev.get("end") else dt.timedelta(0)
    out.append((start, start + dur, ev.get("summary", "(無題)"), ev.get("all_day", False)))


def occurrences_in(events, win_start, win_end):
    """[win_start, win_end) に入る個別インスタンスを (start, end, summary, all_day) で返す。
    定期イベントは stdlib で自前展開(dateutil 非依存 → エージェント terminal でも動く)。"""
    out = []
    masters, overrides = _split_overrides(events)
    days = [win_start.date() + dt.timedelta(days=i)
            for i in range((win_end.date() - win_start.date()).days + 1)]
    for ev in masters:
        if "start" not in ev or ev.get("status") == "CANCELLED":
            continue
        if not ev.get("rrule"):
            _instance(ev, win_start, win_end, out)
            continue
        start = ev["start"].astimezone(JST)
        dur = (ev["end"] - ev["start"]) if ev.get("end") else dt.timedelta(0)
        summ, ad = ev.get("summary", "(無題)"), ev.get("all_day", False)
        ex_dates = {e.astimezone(JST).date() for e in ev.get("exdate", [])}
        uid = ev.get("uid")
        for d in days:
            # EXDATE = その回だけ削除 / overrides にある回は上書き側で出すのでここでは飛ばす
            if d in ex_dates or (uid, d) in overrides or not _rrule_hits_date(ev, d):
                continue
            s = dt.datetime.combine(d, start.timetz())
            if win_start <= s < win_end:
                out.append((s, s + dur, summ, ad))
    # 上書きされた回は、上書き後の DTSTART で出す(日時ごと動かされている場合がある)
    for ov in overrides.values():
        _instance(ov, win_start, win_end, out)
    out.sort(key=lambda x: x[0])
    return out


def parse_day_arg(arg, today):
    """day サブコマンドの日付引数を解決。
    None/今日/today → today, 明日/tomorrow → +1, 昨日/yesterday → -1,
    +N / -N → N日ずらし, それ以外は YYYY-MM-DD。
    """
    if not arg:
        return today
    a = arg.strip().lower()
    rel = {"today": 0, "今日": 0, "きょう": 0,
           "tomorrow": 1, "明日": 1, "あした": 1, "あす": 1,
           "yesterday": -1, "昨日": -1, "きのう": -1}
    if a in rel:
        return today + dt.timedelta(days=rel[a])
    if a and a[0] in "+-" and a[1:].isdigit():
        return today + dt.timedelta(days=int(a))
    return dt.date.fromisoformat(arg)


def fmt_time(s, e, all_day):
    if all_day:
        return "終日"
    return "%02d:%02d〜%02d:%02d" % (s.hour, s.minute, e.hour, e.minute)


# ---------- 描画: 日次 ----------
def render_day(events, target):
    day_start = dt.datetime.combine(target, dt.time.min, JST)
    occ = occurrences_in(events, day_start, day_start + dt.timedelta(days=1))
    if not occ:
        return "NO_EVENTS"
    lines = ["【%d月%d日（%s）の予定】" % (target.month, target.day, WD_JP[target.weekday()])]
    for s, e, summ, ad in occ:
        lines.append("%s %s" % (fmt_time(s, e, ad), summ))
    return "\n".join(lines)


# ---------- 描画: 月次 ----------
def _month_window(year, month):
    m_start = dt.datetime(year, month, 1, tzinfo=JST)
    m_end = dt.datetime(year + (month == 12), (month % 12) + 1, 1, tzinfo=JST)
    return m_start, m_end


def render_month(events, year, month, fmt="categorized"):
    m_start, m_end = _month_window(year, month)
    occ = occurrences_in(events, m_start, m_end)
    if not occ:
        return "NO_EVENTS"
    head = "《%d年%d月の予定》" % (year, month)

    if fmt == "categorized":
        section_names = CORE + [s[0] for s in SECTIONS]
        lines = [head, "", "【基本イベント】"]
        core = [o for o in occ if o[2] in CORE]
        if core:
            for d, grp in groupby(core, key=lambda x: x[0].date()):
                grp = list(grp)
                if len(grp) == 1:
                    s, e, summ, ad = grp[0]
                    lines.append("%d/%d（%s）%s %s" % (d.month, d.day, WD_JP[d.weekday()], fmt_time(s, e, ad), summ))
                else:
                    lines.append("%d/%d（%s）" % (d.month, d.day, WD_JP[d.weekday()]))
                    for s, e, summ, ad in grp:
                        lines.append("　%s %s" % (fmt_time(s, e, ad), summ))
        else:
            lines.append("（なし）")
        for name, note in SECTIONS:
            insts = [o for o in occ if o[2] == name]
            if not insts:
                continue
            lines.append("")
            lines.append("【%s】%s %s" % (name, note, fmt_time(insts[0][0], insts[0][1], insts[0][3])))
            lines.append("、".join("%d/%d(%s)" % (s.month, s.day, WD_JP[s.weekday()]) for s, e, su, ad in insts))
        other = [o for o in occ if o[2] not in section_names]
        if other:
            lines.append("")
            lines.append("【その他】")
            for s, e, summ, ad in other:
                lines.append("%d/%d（%s）%s %s" % (s.month, s.day, WD_JP[s.weekday()], fmt_time(s, e, ad), summ))
        return "\n".join(lines)

    if fmt == "by-date":
        lines = [head, ""]
        for d, grp in groupby(occ, key=lambda x: x[0].date()):
            lines.append("■ %d/%d（%s）" % (d.month, d.day, WD_JP[d.weekday()]))
            for s, e, summ, ad in grp:
                lines.append("　%s %s" % (fmt_time(s, e, ad), summ))
        return "\n".join(lines)

    if fmt == "by-event":
        lines = [head, ""]
        order, groups = [], {}
        for s, e, summ, ad in occ:
            if summ not in groups:
                groups[summ] = []
                order.append(summ)
            groups[summ].append((s, e, ad))
        for summ in order:
            insts = groups[summ]
            days = "、".join("%d/%d(%s)" % (s.month, s.day, WD_JP[s.weekday()]) for s, e, ad in insts)
            lines.append("◆ %s  %s" % (summ, fmt_time(insts[0][0], insts[0][1], insts[0][2])))
            lines.append("　%s" % days)
        return "\n".join(lines)

    raise SystemExit("unknown format: %s" % fmt)


# ---------- CLI ----------
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=["day", "month"])
    ap.add_argument("date", nargs="?", help="day: YYYY-MM-DD / month: YYYY-MM")
    ap.add_argument("--url")
    ap.add_argument("--file", help="ローカル ICS ファイル(テスト/オフライン用)")
    ap.add_argument("--format", default="categorized",
                    help="month: categorized|by-date|by-event")
    args = ap.parse_args(argv)

    events = parse_ics(load_ics(*resolve_source(args.url, args.file)))
    now = dt.datetime.now(JST)

    if args.cmd == "day":
        target = parse_day_arg(args.date, now.date())
        print(render_day(events, target))
    else:
        if args.date:
            y, m = map(int, args.date.split("-"))
        else:
            y, m = now.year, now.month
        print(render_month(events, y, m, args.format))


if __name__ == "__main__":
    main()
