# ふぐ (fugu)

[Hermes Agent](https://github.com/NousResearch/hermes-agent)（Nous Research, **v0.18.2** に digest pin）を docker-compose で動かす、**ふぐ**という名前のセルフホスト型エージェント。**ホストには一切インストールしない**（compose で完結）。

## 設計方針（最小・API だけ docker が設定）

さんざん config を repo で管理しようとして噛み合わなかった反省から、**docker が env で渡すのは「モデル API エンドポイント」と「LINE/Discord の creds」だけ**にした。どの platform を有効化するか・persona・メモリ・スキル・profile は **dashboard で設定し `fugu-data` volume に永続**する（repo では管理しない）。creds を env に置いても、**config で platform を有効化するまで実際には繋がらない**。

- **モデル backend** = chat スタックの LiteLLM。コンテナから `http://host.docker.internal:4000/v1`（ホストの公開 :4000 に `extra_hosts: host.docker.internal:host-gateway` で到達。共有 docker network に非依存）。
- 認証は env の `OPENAI_API_KEY`（= `LITELLM_MASTER_KEY`）。**provider は `openai-api`**（これが OPENAI_API_KEY を送る。`custom` は送らず 401 になるので注意）。
- 使えるモデル = LiteLLM の `/v1/models`：`qwen3.5-122b-custom` / `kimi-k2.6` / `claude-opus-4-6` / `claude-sonnet-4-6`。

## セットアップ

```bash
cp .env.example .env          # HERMES_DASHBOARD_BASIC_AUTH_* と LITELLM_MASTER_KEY を実値に
docker compose up -d

# 初回だけ: dashboard は fugu.prism-hu.org 経由で profile "fugu" を要求する。
# fresh volume には default profile しか無いので、fugu を作って sticky default に。
# （無いと dashboard が `404 Profile 'fugu' does not exist` を出し続ける）
docker exec fugu hermes profile create fugu
docker exec fugu hermes profile use fugu

# モデルの provider/既定を設定（env は config に上書きされるため config 側で指定）。
# `profile use fugu` 後に叩くと fugu の config に書かれる。
docker exec fugu hermes config set model.provider openai-api
docker exec fugu hermes config set model.default  qwen3.5-122b-custom

docker exec fugu hermes -z "自己紹介して" --yolo --cli   # 動作確認
```

## ネットワーク / 公開（cloudflared・ホスト常駐）

| 経路 | ドメイン | host | コンテナ |
|---|---|---|---|
| dashboard | `fugu.prism-hu.org` | 9000 | 9119 |
| LINE webhook | `fugu-gateway.prism-hu.org` | 9001(loopback) | 8646 (`/line/webhook`) |

## モデル切替

- dashboard のモデルピッカー、または:
  - `hermes --provider openai-api -m kimi-k2.6`（一発）
  - `hermes config set model.default kimi-k2.6`（永続）
- `kimi-k2.6` は北大 llens の thinking 系 → max_tokens 多めに。

## Web UI（dashboard）

`gateway run` を CMD にし `HERMES_DASHBOARD=1` で dashboard も併走（**0.18.2 は dashboard と messaging gateway が別プロセス**。`dashboard` 単体だと LINE webhook が立たない）。HTTP Basic 認証必須（`.env`）。`--insecure` は付けない。

## LINE / Discord を有効化する

creds は **env で注入済み**（`.env` の `LINE_*` / `DISCORD_*`）。あとは有効化するだけ:

1. dashboard か `hermes config set` で `platforms.line.enabled: true` / discord を有効化 → gateway 再接続（`docker compose restart fugu`）。
2. LINE webhook URL（LINE Developers）= `https://fugu-gateway.prism-hu.org/line/webhook`。
3. `init/*.sh`（LINE「ふぐ」ゲート等）を使うなら compose に `:ro` bind で戻す。ただし `40/41-discord-*` は 0.18.2 でアンカー消失につき要再作成。

## state のバックアップ / 復元（volume 対比）

blank state から始めるため、過去の volume は**削除せず温存**してある。compose の volume を張り替えれば丸ごと戻せる:

- **`fugu-data`** — 今の blank state（本 compose が使う）。
- **`fugu_fugu-data`** — 最小リビルド ＋ `fugu` profile（モデル設定済み）。
- **`chat_hermes-data`** — 一番古い全部入り（複数モデル custom_providers / LINE・Discord 稼働済み / persona）。

退避テキスト（旧 config / creds / persona / NOTES）は `memos/`（gitignore）。

## 実装メモ（ハマりどころ）

- image は **v0.18.2 pin**（`nousresearch/hermes-agent@sha256:794f7978…`）。**0.16 は `custom:<name>` 複数モデル非対応**。更新は `docker pull …:latest` → `docker inspect … '{{index .RepoDigests 0}}'` → digest 差し替え → recreate →（版が上がれば）`hermes config migrate`。
- 優先順位は **CLI 引数 > config.yaml > env > 既定**。config が env を上書きするので、モデル指定は config 側で行う。
- `/opt/data/*` を root docker exec で書くと root 所有ファイルができてエージェントが権限で死ぬ（`SOUL.md` 444 で gateway 落ちた事例あり）。触るなら `-u 10000:10000`。
