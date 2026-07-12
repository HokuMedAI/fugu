#!/bin/sh
# cron(--script) 用: 夜間に「サマリ再蒸留が必要な人」を stdout に出す。
# 出力はエージェントのプロンプトに注入され、各人の summary を set-summary で静かに更新させる。
# 対象ゼロなら NO_UPDATES → エージェントは [SILENT]（無配信）。
exec python3 /opt/data/scripts/persona/persona.py distill-input
