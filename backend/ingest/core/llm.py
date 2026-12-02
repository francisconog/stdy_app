"""OpenRouter chat client (OpenAI-compatible API), shared by extraction and labeling."""
import base64
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
# default model for extraction tasks (transcription, equation fixes); labeling takes --model / LABEL_MODEL
DEFAULT_MODEL = os.environ.get("OPENROUTER_MODEL", "z-ai/glm-5.3-flash")


class LLMError(RuntimeError):
    """No usable reply. `cost` is what the provider billed for the call anyway (a reply cut off by its output budget
    is paid for), so a caller that retries counts it."""

    def __init__(self, message: str, cost: float = 0.0):
        super().__init__(message)
        self.cost = cost


@dataclass
class Reply:
    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost: float = 0.0


def api_key() -> str:
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise SystemExit("error: set the OPENROUTER_API_KEY environment variable to use the LLM options")
    return key


def image_part(png: bytes) -> dict:
    return {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}}


def chat(model: str, messages: list[dict], key: str, timeout: int = 180) -> Reply:
    """One chat completion at temperature 0; raises LLMError on HTTP errors and empty replies."""
    body = {"model": model, "temperature": 0, "usage": {"include": True}, "messages": messages}
    req = urllib.request.Request(
        OPENROUTER_URL, data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json", "X-Title": "stdy_app ingest"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as e:
        raise LLMError(f"HTTP {e.code}: {e.read().decode(errors='replace')[:300]}") from e
    except (urllib.error.URLError, TimeoutError) as e:
        raise LLMError(str(e)) from e
    if "error" in data:
        raise LLMError(str(data["error"].get("message", data["error"])))
    choice = data["choices"][0]
    usage = data.get("usage") or {}
    cost = float(usage.get("cost") or 0)
    if not choice["message"].get("content"):
        # e.g. a reasoning model that used its whole budget thinking, or a filtered reply: still billed
        tokens = usage.get("completion_tokens")
        raise LLMError(f"empty reply (finish_reason={choice.get('finish_reason')!r}"
                       + (f", {tokens} output tokens)" if tokens else ")"), cost=cost)
    return Reply(choice["message"]["content"], usage.get("prompt_tokens") or 0,
                 usage.get("completion_tokens") or 0, cost)


def vision(model: str, key: str, prompt: str, images: list[bytes]) -> Reply:
    """A single user message: the prompt followed by PNG images."""
    content = [{"type": "text", "text": prompt}] + [image_part(png) for png in images]
    return chat(model, [{"role": "user", "content": content}], key)
