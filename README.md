# ふぐ (fugu)

[Hermes Agent](https://github.com/NousResearch/hermes-agent)（Nous Research）を docker-compose で動かす、**ふぐ**という名前のセルフホスト型エージェント。北医AI研の LINE グループ / Discord に居る。**ホストには一切インストールしない**（compose で完結）。

- 稼働ホスト: **prism-gpu**
- image: `docker-compose.yml` で **digest pin**（今の版はそこのコメントを見る）

## 設計方針（最小・API だけ docker が設定）

さんざん config を repo で管理しようとして噛み合わなかった反省から、**docker が env で渡すのは「モデル API エンドポイント」と「LINE/Discord の creds」だけ**にした。どの platform を有効化するか・persona・メモリ・スキル・cron・モデル選択は **dashboard / `hermes` CLI で設定し `fugu-data` volume に永続**する（repo では管理しない）。creds を env に置いても、**config で platform を有効化するまで実際には繋がらない**。

- **モデル backend** = chat スタックの LiteLLM ゲートウェイ（`http://10.105.2.2:4000/v1`、別ホスト）。
- 認証は env の `OPENAI_API_KEY`（= `LITELLM_MASTER_KEY`）。**provider は `openai-api`**（これが OPENAI_API_KEY を送る。`custom` は送らず 401 になるので注意）。
- 使えるモデル = LiteLLM の `/v1/models`。今の既定は volume の config（`docker exec fugu hermes config show` / dashboard）を見る。`codex/*`（ChatGPT backend）を使う場合は `model.api_mode: codex_responses`。

repo が持つのは次の3つだけ:

| | |
|---|---|
| `docker-compose.yml` / `.env` | image pin・env（API と creds） |
| `init/*.sh` | image 内アダプタへの起動時パッチ（下記） |
| `skills/*` | 自作スキル。`deploy.sh` で volume に配置（各 `README.md`） |

`config.yaml.example` は参考用（実 config は volume 内 `/opt/data/config.yaml`）。

## セットアップ（fresh volume から）

```bash
cp .env.example .env          # HERMES_DASHBOARD_BASIC_AUTH_* / LITELLM_MASTER_KEY / creds を実値に
docker compose up -d

# モデルの provider/既定を設定（env は config に上書きされるため config 側で指定）
docker exec -u 10000:10000 fugu hermes config set model.provider openai-api
docker exec -u 10000:10000 fugu hermes config set model.default  <model>

docker exec -u 10000:10000 fugu hermes -z "自己紹介して" --yolo --cli   # 動作確認

skills/schedule/deploy.sh && skills/member-persona/deploy.sh   # 自作スキル（cron は各 README）
skills/gw-image/deploy.sh                                      # 画像生成（gw の codex/* を使うプラグイン）
skills/discord-emoji/deploy.sh                                 # Discord のカスタム絵文字の登録・削除
```

profile は `default` だけで運用している（`fugu` profile は作らない）。

## ネットワーク / 公開（cloudflared・ホスト常駐）

| 経路 | ドメイン | host | コンテナ |
|---|---|---|---|
| dashboard | `fugu.prism-hu.org` | 9000 | 9119 |
| LINE webhook | `fugu-gateway.prism-hu.org` | 9001(loopback) | 8646 (`/line/webhook`) |

dashboard は `gateway run` + `HERMES_DASHBOARD=1` で messaging gateway と同じコンテナに併走（`dashboard` 単体だと LINE webhook が立たない）。HTTP Basic 認証必須（`.env`）。`--insecure` は付けない。

## LINE / Discord

creds は **env で注入済み**（`.env` の `LINE_*` / `DISCORD_*`）。有効化は dashboard か `hermes config set` で `platforms.<name>.enabled: true` → `docker compose restart fugu`。

- LINE webhook URL（LINE Developers）= `https://fugu-gateway.prism-hu.org/line/webhook`
- Discord は `DISCORD_ALLOWED_USERS` が空だと**全拒否**。`DISCORD_ALLOW_ALL_USERS=true` で開け、`DISCORD_FREE_RESPONSE_CHANNELS` のチャンネルはメンション無しで反応する。

## 起動時パッチ（`init/*.sh`）

image 内（`/opt/hermes/...`）のコードを s6 cont-init で冪等パッチする。image 側なので recreate の度に消え、boot で再適用される。

| スクリプト | 何を直すか | 起動ログ |
|---|---|---|
| `10-line-fugu-gate.sh` | LINE には mention 機構が無く、許可グループの**全メッセージに反応**する → グループ/ルームでは本文に「ふぐ」を含むテキストだけに反応させる（DM は無影響） | `[fugu-gate] patched` |
| `20-line-display-name.sh` | LINE の webhook は userId しか運ばず、**全員を同じ名前で呼ぶ** → Messaging API から表示名を引いて `user_name` に入れる | `[fugu-name] patched` |
| `30-codex-msg-id.sh` | `codex/*` に他プロバイダ由来の message id を再送すると 400 → `msg` 始まりの id だけ再送する（upstream 0.23 の同等処理は chatgpt.com 直結時のみで、LiteLLM 経由には効かない） | `[fugu-msg-id] patched` |

**アンカーが外れても init を落とさず無言で skip する**（`anchor not found ... skipping`）。特に fugu-gate が外れると LINE グループの全発言に反応し始めるので、**版を上げたら必ず先に下の手順で確認する**。

## image の更新手順

```bash
docker pull nousresearch/hermes-agent:latest
docker inspect nousresearch/hermes-agent:latest --format '{{index .RepoDigests 0}}'
docker run --rm --entrypoint '' nousresearch/hermes-agent:latest hermes --version

# 1) recreate 前に、新 image でパッチが当たるか throwaway コンテナで確認（3つとも "patched" になること）
#    マウント先は /init 以外に（/init は image 内の既存ファイル）
docker run --rm --entrypoint '' -v $PWD/init:/fuguinit:ro nousresearch/hermes-agent@sha256:<new> \
  sh -c 'for f in /fuguinit/*.sh; do sh $f; done'

# 2) volume を退避（止めてから）
docker compose stop fugu
docker run --rm -v fugu-data:/opt/data:ro -v ~/back/fugu-backups:/out debian:stable-slim \
  tar czf /out/fugu-data-<旧版>-$(date +%Y%m%d-%H%M).tgz -C /opt/data .

# 3) docker-compose.yml の digest とコメントの版を差し替えて recreate
docker compose up -d fugu
docker logs fugu 2>&1 | grep -E 'config-migrate|fugu-|connected'
```

config schema は起動時に自動マイグレートされる（Hermes 自身が `/opt/data/backups/config/` に退避を取る）。`latest` / `main` は動くタグなので必ず digest でピンする。

## 実装メモ（ハマりどころ）

- 優先順位は **CLI 引数 > config.yaml > env > 既定**。config が env を上書きするので、モデル指定は config 側で行う。
- `/opt/data/*` を root で `docker exec` して書くと root 所有ファイルができてエージェントが権限で死ぬ（`SOUL.md` 444 で gateway 落ちた事例あり）。触るなら `-u 10000:10000`。
- **0.23 以降、本体は `session_reset`（idle/daily の会話リセット）を読まない**。config に `mode: both` が残っているが効いておらず、会話は `/new` `/reset` でしか切れない。戻すにはカタログの community プラグイン `hermes-session-reset-policy` が要る（未導入）。
- gw 経由の Claude は、`max_tokens` を送らないと**出力が 4096 トークンで切れる**。会話圧縮の要約が毎回失敗するので、`auxiliary.compression.extra_body` に `max_tokens: 16000` を入れてある（fresh volume では `hermes config set auxiliary.compression.extra_body '{"max_tokens": 16000}'`）。
- エラーは volume 内 `/opt/data/logs/errors.log`、全体は `gateway.log` / `agent.log`。
