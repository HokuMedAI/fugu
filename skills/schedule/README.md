# schedule — 北医AI研 予定案内

Google Calendar（非公開ICS）から定期イベントを計算し、LINE / Discord に予定を案内する。
**定期イベント(RRULE)からの展開計算のみ**で書式を生成（固定文字列ゼロ）。

## 構成

```
skills/schedule/
├── scripts/
│   ├── schedule.py       本体 (day / month, RRULE 展開 + 整形)
│   ├── cron-day.sh       cron ラッパー: 今日の予定を stdout
│   └── cron-month.sh     cron ラッパー: 今月まとめを stdout
├── SKILL.md              オンデマンド応答スキル(「今日/明日の予定は?」)
├── tests/                依存 dateutil のみ・ライブURL不使用の決定的テスト
│   ├── test_schedule.py
│   └── fixtures/kitai.ics
├── deploy.sh             volume へ配置(べき等, uid 10000 で書く)
└── README.md
```

## 使い方

```bash
python3 scripts/schedule.py day               # 今日
python3 scripts/schedule.py day tomorrow      # 明日 (today/明日/昨日/+N/-N/YYYY-MM-DD)
python3 scripts/schedule.py month             # 今月 (categorized)
python3 scripts/schedule.py month 2026-08 --format by-event
python3 tests/test_schedule.py                # テスト(17件)
```

ICS ソース解決順: `--file` > `--url` > env `SCHEDULE_ICS_URL` > `/opt/data/scripts/schedule/ics_url.txt`。
予定ゼロは `NO_EVENTS` の1行だけ出力（= 無通知の合図）。

## デプロイ（volume 配置）

```bash
./deploy.sh '<ICS_URL>'   # scripts→/opt/data/scripts/schedule, SKILL.md→/opt/data/skills/productivity/schedule
./deploy.sh               # URL は既存維持、スクリプトだけ更新
```

`/opt/data` は uid:gid 10000 所有。root で書くと agent が権限で死ぬので deploy.sh は
必ず `-u 10000:10000` で書く（memo: hermes-opt-data-ownership）。

## cron（本番稼働中）

| name | schedule | script | deliver |
|---|---|---|---|
| schedule-daily | `0 12 * * *` | schedule/cron-day.sh | LINE群 + Discord |
| schedule-monthly | `0 12 1 * *` | schedule/cron-month.sh | LINE群 + Discord |

- cron `--script` は **`/opt/data/scripts` 配下必須**（相対パスで登録）。stdout がエージェントの
  プロンプトに注入され、ふぐが**一言だけ添えて**投稿。予定本文は改変しない指示。
- `NO_EVENTS` のときエージェントは `[SILENT]` を返し**無配信**（cron の silence 契約）。
- `--deliver` は**カンマ区切りで複数宛先**。`platform:chat_id`（コロン付き明示指定）は
  `_KNOWN_DELIVERY_PLATFORMS` の検証を通らないため **`line:` でも配信可能**。
- 宛先: Discord `1517609801524183233` / LINE group `Cb365dbddbe5bd70762ffb51d48ff95cf`。

再登録例:
```bash
docker exec -u 10000:10000 fugu hermes cron create "0 12 * * *" "<prompt>" \
  --name schedule-daily --script schedule/cron-day.sh \
  --deliver "discord:1517609801524183233,line:Cb365dbddbe5bd70762ffb51d48ff95cf"
```

## 注意 / 既知の運用点

- **毎月1日の12:00 は daily と monthly が両方発火**する（1日に予定があれば当日分＋月まとめの2通）。
  不要なら daily 側プロンプトで「1日なら[SILENT]」等の分岐 or 別対応。
- 単発(非繰り返し)予定・EXDATE・終日予定にも対応済み。カテゴリ分けは `schedule.py` 冒頭の
  `CORE` / `SECTIONS` を編集。
- 実データは全部 RRULE（勉強会=毎週水, もくもく会=毎週木, 全体MT=第2水, 定期レク=第4水,
  研究MT=第1金・第3金）。Google の ICS は展開済みインスタンスを返さないので**自前で展開**する。
