#!/usr/bin/env bash
# schedule スキルを fugu の volume (/opt/data) に配置する。ホストで実行。
# べき等: 何度流しても同じ状態になる。ICS URL は引数 or 既存ファイル維持。
#
#   ./deploy.sh '<ICS_URL>'     # URL も設定/更新
#   ./deploy.sh                 # スクリプトだけ更新(URL は既存のまま)
#
# /opt/data は uid:gid 10000 所有。root で書くと権限で agent が死ぬので必ず
# -u 10000:10000 で書く（memo: hermes-opt-data-ownership）。
set -euo pipefail

C=fugu
HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPTS_DST=/opt/data/scripts/schedule
SKILL_DST=/opt/data/skills/AI研/schedule
URL="${1:-}"

echo "== ensure dirs (uid 10000) =="
docker exec -u 10000:10000 "$C" mkdir -p "$SCRIPTS_DST" "$SKILL_DST"

echo "== copy tool + cron wrappers =="
for f in schedule.py cron-day.sh cron-month.sh; do
  docker cp "$HERE/scripts/$f" "$C:$SCRIPTS_DST/$f"
done
echo "== copy SKILL.md =="
docker cp "$HERE/SKILL.md" "$C:$SKILL_DST/SKILL.md"

echo "== fix ownership + perms =="
docker exec -u 0:0 "$C" chown -R 10000:10000 "$SCRIPTS_DST" "$SKILL_DST"
docker exec -u 10000:10000 "$C" chmod 755 "$SCRIPTS_DST/cron-day.sh" "$SCRIPTS_DST/cron-month.sh" "$SCRIPTS_DST/schedule.py"

if [ -n "$URL" ]; then
  echo "== write ics_url.txt (600) =="
  printf '%s\n' "$URL" | docker exec -i -u 10000:10000 "$C" sh -c "cat > $SCRIPTS_DST/ics_url.txt && chmod 600 $SCRIPTS_DST/ics_url.txt"
fi

echo "== verify =="
docker exec -u 10000:10000 "$C" sh -c "ls -la $SCRIPTS_DST; echo '--- skill ---'; ls -la $SKILL_DST"
echo "== smoke: today =="
docker exec -u 10000:10000 "$C" python3 "$SCRIPTS_DST/schedule.py" day || true
echo "done."
