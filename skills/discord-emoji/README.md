# discord-emoji — Discord のカスタム絵文字を一覧・登録・削除する

組み込みの `discord` / `discord_admin` には絵文字の操作が無いので、`discord_emoji` ツールを足すプラグイン。

```bash
./deploy.sh                    # volume に配置・有効化（べき等）
docker compose restart fugu    # 続いている会話にもツールを見せる
python3 tests/test_discord_emoji.py
```

- 操作は `list` / `create` / `delete`。`delete` は **Bot 自身が登録した絵文字だけ**消せる（部員が上げたものは消さない）。
- 画像は PNG / JPEG / GIF / WebP・256KB 以下。縮小はしない（ふぐがターミナルで縮めてから渡す）。
- Bot には北医AI研サーバーで「絵文字の管理」「絵文字の作成」権限が要る。Bot が入っているサーバーが 1 つなら `guild_id` は省略できる。
- Bot トークンはプラグイン内だけで使う。エージェントのターミナルには出ない。
- 既定ではプラグインのツールは tool_search の奥に入る（ふぐは「絵文字」で探して見つける）。
- 止める: `docker exec -u 10000:10000 fugu hermes plugins disable discord-emoji`
