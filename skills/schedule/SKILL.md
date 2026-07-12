---
name: schedule
description: 北医AI研の予定(Google Calendar)を答える。「今日/明日/今月の予定・スケジュールは?」等を聞かれたら、このスキルのスクリプトを実行して結果を"そのまま"返す。予定の日時・名前を推測で書かない。
version: 1.0.0
author: prism
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [Schedule, Calendar, LINE, Discord]
---

# Schedule（予定案内）

サークルの予定はすべて Google Calendar（非公開ICS）にある。**予定を聞かれたら必ず
下記スクリプトを実行し、その出力をそのまま返すこと。頭の中で日付や時刻を推測しない。**

## いつ使うか

- 「今日の予定 / スケジュールは？」
- 「明日の予定は？」「◯月◯日は何かある？」
- 「今月の予定は？」「今月なにがある？」

## 実行方法（必ず絶対パス）

```bash
SCHED=/opt/data/scripts/schedule/schedule.py

# 今日
python3 "$SCHED" day
# 明日 / 昨日 / N日後
python3 "$SCHED" day tomorrow
python3 "$SCHED" day 明日
python3 "$SCHED" day +3
# 特定日
python3 "$SCHED" day 2026-07-22

# 今月まとめ / 特定月
python3 "$SCHED" month
python3 "$SCHED" month 2026-08
```

- 日付引数: `today/今日` `tomorrow/明日` `yesterday/昨日` `+N` `-N` `YYYY-MM-DD`。
- ICS URL は `/opt/data/scripts/schedule/ics_url.txt` から自動で読む（指定不要）。

## 出力の扱い

- 出力が **`NO_EVENTS`** のとき ＝ その日/月に予定なし。「その日は予定はないよ」等と自然に答える。
- それ以外は、返ってきたテキスト（`【…の予定】` や `《…の予定》`）を**改変せずそのまま**返す。
  一言添えるのは自由だが、**日時・イベント名は絶対に変えない/足さない**。

## やってはいけないこと

- カレンダーを見ずに予定を答える（記憶や推測で「たぶん勉強会」等と言わない）。
- スクリプト出力の時刻・曜日・イベント名を言い換える/丸める。
