#!/bin/sh
# cron(--script) 用: 今日の予定を stdout に出す(エージェントのプロンプトへ注入される)。
# 予定なしなら "NO_EVENTS" だけ出る → プロンプト指示で [SILENT] にさせて無配信。
exec python3 /opt/data/scripts/schedule/schedule.py day
