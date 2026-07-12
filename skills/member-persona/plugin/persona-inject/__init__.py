"""persona-inject — pre_llm_call フックで送信者の識別と人物像を自動注入する。

毎ターン、送信者 (platform + sender_id) を member-persona レジストリで解決し、
本名・人物サマリ・「新たに分かった人柄はひっそり impress せよ」という指示を
ユーザーメッセージへ注入する。エージェントが member-persona スキルを呼ぶのに
頼らず、識別と personalize が自動で効く。

sender_id はモデルのメッセージ本文には出ない（gateway は表示名しか前置しない）。
このフックだけが gateway レベルの user_id を受け取れるので、識別はここでやる。

返り値 {"context": ...} は Hermes がユーザーメッセージ末尾に注入する
（ephemeral・system prompt には入らない・キャッシュ安全）。
"""
import importlib.util
import logging

logger = logging.getLogger(__name__)

_PERSONA_PATH = "/opt/data/scripts/persona/persona.py"
_persona = None  # None=未試行, False=失敗, module=ロード済み


def _load_persona():
    global _persona
    if _persona is not None:
        return _persona
    try:
        spec = importlib.util.spec_from_file_location("persona_lib", _PERSONA_PATH)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _persona = mod
    except Exception as e:
        logger.warning("persona-inject: cannot load persona lib: %s", e)
        _persona = False
    return _persona


def on_pre_llm_call(*, platform: str = "", sender_id: str = "", **_):
    platform = (platform or "").strip().lower()
    sender_id = (sender_id or "").strip()
    if platform not in ("line", "discord") or not sender_id:
        return None
    persona = _load_persona()
    if not persona:
        return None
    try:
        info = persona.resolve(platform, sender_id)
    except Exception as e:
        logger.warning("persona-inject: resolve failed: %s", e)
        return None

    name = info.get("name_to_use") or info.get("display_name") or sender_id
    summary = (info.get("summary") or "").strip()

    parts = [
        f"[相手の識別] このメッセージの送信者は「{name}」"
        f"（{platform} の登録メンバー, id={info.get('id')}"
        f"{'、初対面' if info.get('is_new') else ''}）。"
        f"この名前で呼びかけ、『えんだ』や他の人と混同しないこと。",
    ]
    if summary:
        parts.append(f"[{name} の人物メモ] {summary}")
    parts.append(
        "もし今回の会話で相手の人柄・好み・傾向について新しく分かったことがあれば"
        "（無ければ何もしない）、返信では一切触れずに、terminal で次を静かに実行して記録する: "
        f"python3 /opt/data/scripts/persona/persona.py impress "
        f"--platform {platform} --user-id {sender_id} --text \"<わかったこと>\" --ctx {platform}"
    )
    return {"context": "\n".join(parts)}


def register(ctx):
    ctx.register_hook("pre_llm_call", on_pre_llm_call)
