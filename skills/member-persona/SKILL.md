---
name: member-persona
description: LINE/Discordの発言者をuser_idで識別し、本名で呼び、人物像(summary)をふまえて返信する。会話で分かった人柄は"ひっそり"印象ログに追記して育てる(返信では触れない)。名前で誰かを聞かれた時(「かつおさんって?」)の照会にも使う。
version: 2.0.0
author: prism
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [Identity, Persona, LINE, Discord, Group, Memory]
prerequisites:
  env: [LINE_CHANNEL_ACCESS_TOKEN]
---

# Member Persona（メンバー識別・人物像を育てる）

サークルのメンバーを `user_id` で識別し、本名で呼び、人物像を"ひっそり"覚えて育てる。

## 実行方法（必ず絶対パス）

```
P=/opt/data/scripts/persona/persona.py
python3 "$P" <subcommand> ...
```

## いつ使うか

- **グループ(LINE/Discord)で返信する前に毎回 `resolve`**（送信者の本名を確定）。
  LINEのwebhookは `userId` しか運ばない。ゲートウェイ側の cont-init フック
  (`init/20-line-display-name.sh`) が Messaging API から表示名を引いて渡すように
  なったので**多くの場合は名前が文脈に入っている**が、それは LINE の表示名であって
  本名とは限らない。`resolve` が返す `name_to_use` と `summary` が正典。
- **名前で誰かを聞かれたら `find`**（「かつおさんの好きな食べ物は？」など）。
- **会話で人柄が分かったら `impress` で"ひっそり"追記**（下記・最重要）。

## 1. 送信者を解決（返信前に必ず）

```bash
python3 /opt/data/scripts/persona/persona.py resolve \
  --platform line --user-id U3110... --group-id Cb365...
# discord は表示名が届くので渡す:
python3 /opt/data/scripts/persona/persona.py resolve \
  --platform discord --user-id 1144... --display-name "遠田建"
```
返り値: `{id, display_name, name_to_use, summary, is_new, suggestion}`
- `name_to_use` の名前で相手を呼ぶ。**「えんだ」と混同しない。**
- **相手の名前が確定していないなら、絶対に名前で呼ばない。** 推測で呼ぶと
  「記憶の中で一番よく出てくる人」の名前になり、全員が同じ人に見えてしまう
  (実際にそうなっていた)。分からなければ名前を使わず返す。
- `summary` があれば人物像をふまえて返す（例: 「占いをよく頼む」→「今日も占いする？」）。
- `name_to_use` が user_id のまま（解決失敗）なら無理に名付けず「どなたですか？」等でよい。
- `suggestion` が返ったら同名の別レコードかも。**勝手に統合せず**、確認できたら `link`。

## 2. 人物像を"ひっそり"育てる（impress）← 最重要

会話で相手の人柄・傾向が分かったら、**返信では一切触れずに**印象を追記する。
「メモしておくね」等と言わない。ただ静かに記録する。

```bash
python3 /opt/data/scripts/persona/persona.py impress \
  --platform discord --user-id 1144... --text "占いをよく頼む。当たると喜ぶ" --ctx discord
# id が分かっていれば --id p_xxxxxx でもよい
```
- 事実+主観的な感想でよい（「発表前は緊張しがち」「Python好きそう」）。
- **害のある/センシティブな内容は書かない。基本ポジティブに。**
- サマリ(`summary`)は夜間に自動で蒸留・更新される（`set-summary`は基本cron任せ）。

## 3. 名前で照会（find）

```bash
python3 /opt/data/scripts/persona/persona.py find --name "かつお"
```
→ `summary` と直近の印象付きで返る。それをふまえて答える。

## LINE/Discord 横断の紐付け（同一人物）

```bash
# 既存の人に別PFのIDを足す（1レコードに統合）
python3 /opt/data/scripts/persona/persona.py link \
  --id p_xxxxxx --platform discord --user-id 1144... --display-name "遠田建"
# 誤って2つできた人を統合（印象ログも結合。若いidに寄せる）
python3 /opt/data/scripts/persona/persona.py merge --into p_xxxxxx --from p_yyyyyy
```

## データの場所

- レジストリ: `/opt/data/persona/people.json`（id-keyed。discord_id/line_id/summary）
- 印象ログ: `/opt/data/persona/impressions/<id>.jsonl`（append-only）

## やってはいけないこと

- 送信者を確認せず「えんだ」と決めつける。
- `impress` したことを会話で口に出す（ひっそりが台無し）。
- 主キー `p_xxxxxx` を人に見せる/呼びかけに使う（人は display_name で呼ぶ）。
