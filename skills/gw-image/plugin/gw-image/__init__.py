"""gw-image — image_generate を prism-gw の codex/* で動かす画像生成プロバイダ。

gw に /v1/images/generations の口は無いので、/v1/responses に image_generation ツールを
付けて呼び、SSE の output_item.done から画像 (base64 PNG) を取り出す。codex/* は
stream: true が必須で、response.completed の output は空で来る。

接続先と鍵は会話と同じ env (OPENAI_BASE_URL / OPENAI_API_KEY)。ホストモデルは
config の image_gen.gw-image.model で変えられる。
"""
import json
import logging

from agent.image_gen_provider import DEFAULT_ASPECT_RATIO, resolve_aspect_ratio, success_response
from agent.secret_scope import get_secret_str
from plugins.image_gen._common import (
    StaticImageGenProvider, error_factory, load_image_gen_config, materialize_image,
    prompt_required_error, size_for)

logger = logging.getLogger(__name__)

NAME = "gw-image"
DEFAULT_MODEL = "codex/gpt-6-luna"
MAX_REFERENCE_IMAGES = 16
INSTRUCTIONS = (
    "Call the image_generation tool exactly once to fulfil the request. Keep the user's "
    "wording, including any text to be rendered. Aspect ratio: {aspect} ({size}).")


def _endpoint():
    return get_secret_str("OPENAI_BASE_URL").strip().rstrip("/"), get_secret_str("OPENAI_API_KEY").strip()


def _model():
    value = load_image_gen_config(NAME).get("model")
    return value.strip() if isinstance(value, str) and value.strip() else DEFAULT_MODEL


def _error_message(event):
    err = event.get("error") or (event.get("response") or {}).get("error") or {}
    return (err.get("message") if isinstance(err, dict) else str(err)) or event.get("message") or json.dumps(event)[:300]


def parse_events(lines):
    """SSE の行から (image_generation_call の item, モデルが返した文章) を取り出す。"""
    item, text = None, []
    for line in lines:
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if not data or data == "[DONE]":
            continue
        event = json.loads(data)
        kind = event.get("type")
        if kind in ("error", "response.failed") or (kind is None and event.get("error")):
            raise RuntimeError(_error_message(event))
        if kind == "response.output_item.done":
            got = event.get("item") or {}
            if got.get("type") == "image_generation_call" and got.get("result"):
                item = got
        elif kind == "response.output_text.delta":
            text.append(event.get("delta") or "")
    return item, "".join(text).strip()


class GwImageProvider(StaticImageGenProvider):
    provider_id = NAME
    label = "prism-gw (codex/*)"
    models = {DEFAULT_MODEL: {"display": DEFAULT_MODEL, "speed": "~30s", "strengths": "ChatGPT サブスク枠"}}
    default_model_id = DEFAULT_MODEL
    price = "subscription"

    def is_available(self):
        return all(_endpoint())

    def get_setup_schema(self):
        return {"name": self.label, "badge": "free", "tag": "ログイン不要。会話と同じ gw を使う", "env_vars": []}

    def capabilities(self):
        return {"modalities": ["text", "image"], "max_reference_images": MAX_REFERENCE_IMAGES}

    def generate(self, prompt, aspect_ratio=DEFAULT_ASPECT_RATIO, *, image_url=None,
                 reference_image_urls=None, **kwargs):
        import httpx

        prompt = (prompt or "").strip()
        aspect = resolve_aspect_ratio(aspect_ratio)
        if not prompt:
            return prompt_required_error(NAME, aspect)
        base_url, key = _endpoint()
        model, size = _model(), size_for(aspect)
        fail = error_factory(NAME, aspect, model=model, prompt=prompt)
        if not (base_url and key):
            return fail("OPENAI_BASE_URL / OPENAI_API_KEY が未設定", "auth_required")

        content = [{"type": "input_text", "text": prompt}]
        try:
            # 参照画像の取得は同梱プラグインの実装を借りる (SSRF・秘密ファイル読み出しの検査込み)
            if image_url or reference_image_urls:
                import importlib
                codex = importlib.import_module("plugins.image_gen.openai-codex")
                content += [{"type": "input_image", **img}
                            for img in codex._normalize_input_images(image_url, reference_image_urls)]
        except Exception as exc:
            return fail(f"参照画像を読めない: {exc}", "invalid_image_input")

        body = {
            "model": model, "stream": True, "store": False,
            "instructions": INSTRUCTIONS.format(aspect=aspect, size=size),
            "input": [{"type": "message", "role": "user", "content": content}],
            "tools": [{"type": "image_generation", "size": size}],
            "tool_choice": {"type": "image_generation"},
        }
        try:
            with httpx.Client(timeout=httpx.Timeout(300.0, connect=10.0)) as client, client.stream(
                    "POST", f"{base_url}/responses", json=body,
                    headers={"Authorization": f"Bearer {key}"}) as resp:
                if resp.status_code >= 400:
                    return fail(f"gw HTTP {resp.status_code}: {resp.read().decode(errors='replace')[:500]}", "api_error")
                item, text = parse_events(resp.iter_lines())
        except Exception as exc:
            logger.warning("gw-image failed: %s", exc)
            return fail(f"gw での画像生成に失敗: {exc}", "api_error")
        if item is None:
            return fail(f"画像が返らなかった: {text[:300] or '(応答なし)'}", "empty_response")

        ref, err = materialize_image(
            item["result"], None, prefix="gw_image", label=self.label, provider=NAME, model=model,
            prompt=prompt, aspect=aspect, log=logger)
        if err:
            return err
        return success_response(
            image=ref, model=model, prompt=prompt, aspect_ratio=aspect, provider=NAME,
            modality="image" if len(content) > 1 else "text",
            extra={"size": item.get("size") or size, "quality": item.get("quality"),
                   "revised_prompt": item.get("revised_prompt")})


def register(ctx):
    ctx.register_image_gen_provider(GwImageProvider())
