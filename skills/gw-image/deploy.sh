#!/usr/bin/env bash
# gw-image プラグインを fugu の volume に配置して有効化する。ホストで実行・べき等。
# gateway はプラグインをその場で読み直すので再起動は要らない。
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
docker exec -u 10000:10000 "$C" ls -la "$DST"
