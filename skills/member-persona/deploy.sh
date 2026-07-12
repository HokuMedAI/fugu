#!/usr/bin/env bash
# member-persona を fugu の volume に配置。ホストで実行・べき等。
#   ./deploy.sh              # スクリプト + SKILL.md 配置、LINE token は fugu/.env から自動
# /opt/data は uid:gid 10000 所有。root で書くと agent が権限で死ぬので必ず -u 10000:10000。
set -euo pipefail

C=fugu
HERE="$(cd "$(dirname "$0")" && pwd)"
SCRIPTS_DST=/opt/data/scripts/persona
SKILL_DST=/opt/data/skills/AI研/member-persona
ENV_FILE="$HERE/../../.env"   # ~/fugu/.env

echo "== ensure dirs (uid 10000) =="
docker exec -u 10000:10000 "$C" mkdir -p "$SCRIPTS_DST" "$SKILL_DST" /opt/data/persona/impressions

echo "== copy tool + cron wrapper =="
docker cp "$HERE/scripts/persona.py"     "$C:$SCRIPTS_DST/persona.py"
docker cp "$HERE/scripts/cron-distill.sh" "$C:$SCRIPTS_DST/cron-distill.sh"
echo "== copy SKILL.md =="
docker cp "$HERE/SKILL.md" "$C:$SKILL_DST/SKILL.md"

echo "== copy persona-inject plugin (pre_llm_call hook) =="
PLUGIN_DST=/opt/data/plugins/persona-inject
docker exec -u 10000:10000 "$C" mkdir -p "$PLUGIN_DST"
docker cp "$HERE/plugin/persona-inject/plugin.yaml" "$C:$PLUGIN_DST/plugin.yaml"
docker cp "$HERE/plugin/persona-inject/__init__.py" "$C:$PLUGIN_DST/__init__.py"
docker exec -u 0:0 "$C" chown -R 10000:10000 "$PLUGIN_DST"

echo "== fix ownership + perms =="
docker exec -u 0:0 "$C" chown -R 10000:10000 "$SCRIPTS_DST" "$SKILL_DST" /opt/data/persona
docker exec -u 10000:10000 "$C" chmod 755 "$SCRIPTS_DST/persona.py" "$SCRIPTS_DST/cron-distill.sh"

# LINE token を secret bridge（volume内 600 ファイル）へ。agent sandbox は env を読めないため。
if [ -f "$ENV_FILE" ]; then
  TOK=$(grep -E '^LINE_CHANNEL_ACCESS_TOKEN=' "$ENV_FILE" | head -1 | cut -d= -f2-)
  if [ -n "${TOK:-}" ]; then
    echo "== write line_token.txt (600) =="
    printf '%s\n' "$TOK" | docker exec -i -u 10000:10000 "$C" sh -c "cat > $SCRIPTS_DST/line_token.txt && chmod 600 $SCRIPTS_DST/line_token.txt"
  fi
fi

echo "== verify =="
docker exec -u 10000:10000 "$C" sh -c "ls -la $SCRIPTS_DST; echo '--- skill ---'; ls -la $SKILL_DST; echo '--- data ---'; ls -la /opt/data/persona"
echo "== smoke: resolve a throwaway id =="
docker exec -u 10000:10000 "$C" python3 "$SCRIPTS_DST/persona.py" resolve --platform discord --user-id __smoke__ --display-name "スモーク" || true
echo "done."
