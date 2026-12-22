#!/usr/bin/env bash
# gw-image プラグインを fugu の volume に配置して有効化する。ホストで実行・べき等。
# 続いている会話のツール一覧は固定されているので、最後に `docker compose restart fugu` する。
# /opt/data は uid:gid 10000 所有。root で書くと agent が権限で死ぬので必ず -u 10000:10000。
set -euo pipefail

C=fugu
HERE="$(cd "$(dirname "$0")" && pwd)"
DST=/opt/data/plugins/gw-image

docker exec -u 10000:10000 "$C" mkdir -p "$DST"
for f in plugin.yaml __init__.py; do
  docker exec -i -u 10000:10000 "$C" sh -c "cat > $DST/$f" < "$HERE/plugin/gw-image/$f"
done
docker exec -u 10000:10000 "$C" hermes plugins enable gw-image
docker exec -u 10000:10000 "$C" hermes config set image_gen.provider gw-image
# image_generate は既定だと tool_search の奥に隠れ、モデルが気づかず SVG を手描きする。
# 既定の defer 一覧から外して常に見せる（一覧は丸ごと置き換えなので、既定値から作る）。
docker exec -u 10000:10000 -w /opt/hermes "$C" sh -c '
  L=$(.venv/bin/python -c "import json; from hermes_cli.config_defaults import DEFAULT_CONFIG as D; print(json.dumps([t for t in D[\"tools\"][\"tool_search\"][\"defer\"] if t != \"image_generate\"]))")
  hermes config set tools.tool_search.defer "$L"'
docker exec -u 10000:10000 "$C" ls -la "$DST"
