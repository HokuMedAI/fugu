# gw-image — 画像生成を prism-gw の codex/* で動かす

Hermes の `image_generate` ツールのバックエンド。会話と同じ gw・同じ鍵で `codex/gpt-6-luna`
（ChatGPT サブスク枠）を呼ぶので、**ふぐ側で Codex にログインする必要は無い**。参照画像を渡せば編集もできる。

```bash
./deploy.sh     # volume に配置・有効化・image_gen.provider と tool_search.defer を設定（べき等）
docker compose restart fugu   # 続いている会話にもツールを見せる
```

- 呼び方は `/v1/responses` + `image_generation` ツール + `stream: true`。gw は `/v1/images/generations` に対応していない。
- ホストモデルを変える: `docker exec -u 10000:10000 fugu hermes config set image_gen.gw-image.model <codex/...>`
- 画質と寸法は backend が決める（指定どおりとは限らない）。1 枚 20〜30 秒。
- 生成物は volume の `/opt/data/cache/generated/images/`。
- 止める: `docker exec -u 10000:10000 fugu hermes plugins disable gw-image`
- 参照画像の読み込みは同梱プラグイン `openai-codex` の内部関数を借りている。image を上げたら編集も 1 回試す。
