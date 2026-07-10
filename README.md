# ふぐ (fugu)

[Hermes Agent](https://github.com/NousResearch/hermes-agent)（Nous Research）を **docker-compose
サービス**として動かす、**ふぐ**という名前のセルフホスト型エージェント。永続メモリ・学習スキル・
ツール呼び出しを持つ。**ホストには一切インストールしない**（compose で完結）。

もともと chat スタック（`../`）に同梱していたものを別リポジトリへ切り出したもの。バックエンドの
vLLM / LiteLLM は chat スタック側の compose が起動する前提で、本 compose はその **network / volume を
external 参照**して相乗りする（下記「chat スタックとの連携」）。

- バックエンドは **chat スタックの LiteLLM gateway を名前付き custom provider（`custom:litellm`）
  として定義**（`config.yaml` の `custom_providers`）。`http://host.docker.internal:4000/v1`
  （ホストの公開 :4000、`extra_hosts` で host-gateway 解決、in-network 名 `litellm` に非依存）、
  鍵は `key_env: LITELLM_MASTER_KEY`（compose 経由で注入・実値は repo に書かない）。
  これで **litellm の全モデルを1エンドポイントで使い分け可能**（Hermes は複数モデル対応。ただし
  `custom:<name>` は **Hermes ≥ 0.18** が必要 —— image は **v0.18.2 に digest pin** 済み。0.16 系は非対応）:
  - 既定モデル: `model.default`（現在 `kimi-k2.6`。qwen/claude 等に変更可）
  - チャット中に切替: `/model custom:litellm:qwen3.5-122b-custom`（CLI: `hermes --provider custom:litellm -m <model>`）
  - 使えるモデル: `qwen3.5-122b-custom` / `kimi-k2.6` / `claude-opus-4-6` / `claude-sonnet-4-6`
  - `fallback_providers:` で多段フォールバックも設定可（`hermes fallback add`）。
  - vLLM 直結に戻すなら `custom_providers` を消し `model` を `default: qwen` / `provider: custom` /
    `base_url: http://vllm-qwen35:8000/v1` / `api_key: dummy` に。
- メモリ／スキル／セッションは named volume `fugu-data`（実体は `chat_hermes-data`）に永続化。
- **この agent は profile `fugu` で動く**ため、実際に読む config は
  `/opt/data/profiles/fugu/config.yaml`（`hermes config path` で確認）。repo の gitignore された
  `config.yaml` を**その profile パスに bind-mount**してあるので、`~/fugu/config.yaml` を編集すれば
  そのまま active config になる（同一 inode）。`config.yaml.example` は seed/参考。
- **backend / モデルを変える時は `~/fugu/config.yaml` を編集**（所有 10000:640 なので dashboard の
  config エディタ or sudo）→ `docker compose restart fugu`。実キーは `~/fugu/config.yaml` と
  `~/fugu/.env` にのみ置く（gitignore、seed には書かない）。

## chat スタックとの連携（external network / volume）

本 compose は自己完結の compose プロジェクトだが、以下 2 つを chat スタック（compose プロジェクト名
`chat`）が作成したリソースへ external 参照している（`docker-compose.yml` 末尾）:

- network `chat_default` — `vllm-qwen35:8000` / `litellm:4000` を in-network で解決するため。
- volume `chat_hermes-data` — config / メモリ / スキル / セッションの state を引き継ぐため。別名で
  新規作成すると **空の volume になり state を失う**ので注意。

→ 起動前に chat スタックが最低一度 `docker compose up` 済みで、これらが存在している必要がある
（`docker network ls | grep chat_default` / `docker volume ls | grep chat_hermes-data` で確認）。

## Web UI（dashboard）

コンテナ常駐プロセスは **dashboard**（コンテナ内 `:9119` → ホスト `:9000` → `fugu.prism-hu.org`）。config / セッション / 埋め込みチャットを持つ Web UI。
**HTTP Basic 認証（フォームログイン）で保護**しており、未認証は `/login` へリダイレクト・API は 401。

- 認証プラグイン `basic` を `config.yaml` の `plugins.enabled` で有効化（dashboard は
  非ループバック bind 時に auth provider 未登録だと**起動を拒否**する fail-closed 仕様）。
- 資格情報は `.env` 由来（`HERMES_DASHBOARD_BASIC_AUTH_USERNAME/PASSWORD/SECRET`）。
  compose では `${VAR:?…}` の必須参照にしてあるので、未設定だと `up` がエラーで止まる。
  → **`.env` のプレースホルダを実値に必ず差し替えること**（`.env.example` 参照）。

```bash
docker compose up -d fugu          # 起動（初回 pull）
# ブラウザで http://<HOST>:9000（or https://fugu.prism-hu.org）→ ログイン（.env の USERNAME / PASSWORD）
docker compose logs -f fugu
```

> ⚠️ `--insecure` は付けないこと（非ループバック bind を許可すると同時に**認証ゲートを無効化**し、
> API キー管理画面を無認証で晒す）。

## CLI で使う

```bash
docker exec -it fugu hermes chat                              # 対話
docker exec fugu hermes -z "日本語で自己紹介して" --yolo --cli    # 一発実行（qwen）
docker exec fugu hermes status                                # 状態 / モデル確認
```

設定変更後は `docker compose restart fugu` で反映。

> メッセージング（Telegram/Slack/...）から使いたい場合は別途 `gateway` を有効化し、資格情報を
> `fugu-data` volume 内の `/opt/data/.env` に置く（repo には入れない）。

## メッセージング & 投稿スキル

プラットフォーム資格情報は `.env` → compose の `environment:` で fugu に注入する
（`fugu-data` volume 内の `/opt/data/.env` ではなく repo の `.env` を正とする運用）。

**稼働中:**

- **Discord** — `DISCORD_BOT_TOKEN` ほか。`DISCORD_ALLOWED_USERS` が空なら全員許可。
  home チャンネル（`DISCORD_HOME_CHANNEL`）は free-response（メンション不要）、他チャンネルは
  メンション or bot へのリプライで反応。
- **LINE** — `LINE_*`。webhook はコンテナ内 `:8646/line/webhook`（ホストは `127.0.0.1:9001` にマップ。
  cloudflared 経由で **`https://fugu-gateway.prism-hu.org`** に公開＝`LINE_PUBLIC_URL`）。グループの発言は **「ふぐ」を含むテキストのみ**
  反応（下記 fugu-gate）。DM は常時反応。

**スキル**（`skills/` に reference 実装。`fugu-data` volume の
`/opt/data/skills/...` に配置して `hermes skills list` で有効化）:

| skill | 状態 | 内容 |
|---|---|---|
| `line-group-post` | ✅ 稼働 | LINE push API で指定グループへ投稿（`hermes send` はメッセージ受信済みチャットしか宛先解決できないため、push で直接送る） |
| `xurl`（builtin） | ⏸ 課金待ち | X 公式 CLI。OAuth1 認証済み（`/opt/data/home/.xurl`）だが、**X は 2026 従量課金で投稿にクレジット必須**（`POST /2/tweets` → `CreditsDepleted`）。課金すれば即投稿可 |
| `x-post`（reference） | ❌ 不可 | twikit（非公式・無料）。twikit 同梱の `x-client-transaction-id` 生成が X 現行 JS に追従できず失敗（"KEY_BYTE indices"）。サーバーからは塞がれている |
| `ig-post`（reference） | ❌ 不可 | instagrapi（非公式・無料）。サーバー IP からの初回ログインで Instagram の challenge に阻まれる |

> `x-post` / `ig-post` は**動かないが参考実装として repo に残置**（`skills/{x-post,ig-post}/`）。
> live システム（volume のスキル・venv・秘密）からは撤去済み。再挑戦するなら residential
> proxy か、X は公式課金（xurl）が現実解。

**cont-init フック**（`init/`、compose で `/etc/cont-init.d/` に `:ro` bind。
イメージ内を起動毎に冪等パッチ＝recreate で消えないようにする。`#!/command/with-contenv sh`
かつホスト側に実行ビット必須）:

- `10-line-fugu-gate.sh` — ✅ LINE adapter にグループ用「ふぐ」メンションゲートを当てる。
- `20-social-creds.sh` — reference。`.env` の secret を skill 用ファイルへ展開するブリッジ
  （agent のサンドボックスは env を読めないため）。X/IG 撤去に伴い**未マウント**。
