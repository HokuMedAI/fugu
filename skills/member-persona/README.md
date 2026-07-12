# member-persona — メンバー識別＋人物像を"ひっそり"育てる

LINE/Discord の発言者を `user_id` で識別し、本名で呼び、人物像(summary)をふまえて返信する。
会話で分かった人柄は印象ログに静かに追記し、夜間cronでサマリに蒸留する。

## 設計（合意事項）

- **主キー = 不透明な自動生成ID `p_xxxxxx`**（人は見ない。display_name で認識）。手で付けない・一意保証。
- **保存の正 = `people.json`**（id-keyed dict、フラット `discord_id`/`line_id`）。人も手編集でき、`pd.json_normalize` で表化も可。
- **印象ログ = `impressions/<id>.jsonl`**（append-only。伸ばしっぱなし）。
- **人物サマリ = person.summary**（①から蒸留した短い像。resolve で読むのはコレだけ）。
- **育て方 = A(インライン捕捉) + B(夜間cron蒸留)**。捕捉は会話直後 `impress`、蒸留は夜間に `distill-input`→`set-summary`。
- **ひっそり**：返信で言及しない。resolve が返す summary だけで personalize。

## 構成

```
skills/member-persona/
├── scripts/
│   ├── persona.py         本体 (resolve/impress/get/find/list/set-summary/distill-input/link/merge)
│   └── cron-distill.sh    夜間蒸留 cron ラッパー
├── SKILL.md               オンデマンド/常時スキル (category AI研)
├── tests/test_persona.py  決定的テスト22件 (PERSONA_BASE=tmp, ネット不使用)
├── deploy.sh              volume 配置 (uid10000, LINE token は fugu/.env から secret bridge)
└── README.md
```

## データの場所（volume）

- レジストリ: `/opt/data/persona/people.json`
- 印象ログ: `/opt/data/persona/impressions/<id>.jsonl`
- スクリプト: `/opt/data/scripts/persona/persona.py`（cron が使うので `scripts/` 配下）
- LINE token: `/opt/data/scripts/persona/line_token.txt`（600, deploy が配置）

## 使い方

```bash
P=/opt/data/scripts/persona/persona.py
python3 $P resolve --platform line --user-id U... --group-id C...   # 送信者→本名+summary
python3 $P impress --platform discord --user-id 1144... --text "占いをよく頼む" --ctx discord
python3 $P find --name "かつお"
python3 $P get --id p_xxxxxx
python3 $P link --id p_xxxxxx --platform discord --user-id 1144...
python3 $P merge --into p_xxxxxx --from p_yyyyyy
python3 tests/test_persona.py     # 22件
```

## LINE 表示名の自動取得

webhook は `userId` は来るが表示名は来ない。`resolve --platform line` は
`/v2/bot/profile/{userId}` → group member をフォールバックで引いて自動で名付ける
（失敗しても None、例外は出さない）。token は `line_token.txt` → env の順。

## cron（夜間蒸留）

```bash
docker exec -u 10000:10000 fugu hermes cron create "0 4 * * *" \
  "以下の各メンバーについて新しい印象をふまえ summary を短く更新し、set-summary を各人ぶん静かに実行して。センシティブな事は書かない。全員終わったら [SILENT]。" \
  --name persona-distill --script persona/cron-distill.sh --deliver local
```
`distill-input` は対象ゼロなら `NO_UPDATES`→ エージェント `[SILENT]`。deliver=local（投稿しない内部処理）。

## 注意

- `/opt/data` は uid 10000 所有。root docker exec で書かない（deploy は `-u 10000:10000`）。
- 主キーはランダム不透明ID。人に見せない・呼びかけに使わない。
- 印象は基本ポジティブ・非センシティブに寄せる（SKILL.md / cron prompt で明示）。
