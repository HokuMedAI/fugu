#!/bin/sh
# cron(--script) 用: 今月の予定まとめ(categorized)を stdout に出す。
exec python3 /opt/data/scripts/schedule/schedule.py month
