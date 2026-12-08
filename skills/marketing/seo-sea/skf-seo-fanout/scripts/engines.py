#!/usr/bin/env python3
"""The AI engines whose search fan-out we capture: Gemini, OpenAI, Anthropic.

Each engine is asked one question with its web search tool on, and we keep what it searched (the fan-out queries)
and the pages it cited. Raw HTTP with the standard library only, so the skill runs anywhere without installing a
package: every engine speaks JSON over HTTPS.

Keys are read from environment variables and never printed, logged or written to a file.
"""

import json
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

TIMEOUT = 180

ENGINES = {
    "gemini": {
        "keys": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
        "default_model": "auto",  # the newest gemini-X-flash the key can use
        "paid": False,  # free tier quota on Google AI Studio keys; paid beyond it
        "label": "Gemini + Google Search grounding",
    },
    "openai": {
        "keys": ("OPENAI_API_KEY",),
        "default_model": "gpt-5-mini",
        "paid": True,
        "label": "OpenAI Responses API + web_search",
    },
    "anthropic": {
        "keys": ("ANTHROPIC_API_KEY",),
        "default_model": "claude-opus-5-5",
        "paid": True,
        "label": "Claude Messages API + web_search",
    },
}


class EngineError(Exception):
    """A call failed. `fatal` means the engine should not be called again in this run (bad key, no access)."""

    def __init__(self, message, status=None, fatal=False):
        super().__init__(message)
        self.status = status
        self.fatal = fatal


def key_for(engine):
    """(variable name, value) of the first key set for the engine, or (None, None)."""
    for name in ENGINES[engine]["keys"]:
        value = os.environ.get(name, "").strip()
        if value:
            return name, value
    return None, None


def available():
    """What can run here, without revealing any key."""
    out = []
    for engine, spec in ENGINES.items():
        name, _ = key_for(engine)
        out.append({
            "engine": engine,
            "label": spec["label"],
            "available": bool(name),
            "keyEnv": name or " or ".join(spec["keys"]),
            "defaultModel": spec["default_model"],
            "paid": spec["paid"],
        })
    return out


# --- HTTP -------------------------------------------------------------------------------------------------------


def ssl_context():
    """Python's default certificates, or the system's when this Python has none (python.org builds on macOS)."""
    paths = ssl.get_default_verify_paths()
    if any(p and os.path.exists(p) for p in (paths.cafile, paths.capath)):
        return ssl.create_default_context()
    try:
        import certifi  # optional: present on many machines
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        pass
    for bundle in ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt"):
        if os.path.exists(bundle):
            return ssl.create_default_context(cafile=bundle)
    return ssl.create_default_context()


SSL = ssl_context()


def http_json(method, url, headers=None, body=None):
    """One JSON request. Returns the decoded body; raises EngineError with the status on failure.

    Tests replace this function to answer with recorded responses.
    """
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    request.add_header("User-Agent", "skf-seo-fanout/0.1")
    for name, value in (headers or {}).items():
        request.add_header(name, value)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT, context=SSL) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:500]
        raise EngineError(f"HTTP {exc.code}: {detail}", status=exc.code,
                          fatal=exc.code in (401, 403, 404)) from None
    except urllib.error.URLError as exc:
        raise EngineError(f"network: {exc.reason}") from None


def with_retries(call, attempts=4, wait=5.0):
    """Retry rate limits (429) and server errors (5xx) with a growing pause."""
    for attempt in range(attempts):
        try:
            return call()
        except EngineError as exc:
            retryable = exc.status == 429 or (exc.status or 0) >= 500 or exc.status is None
            if not retryable or attempt == attempts - 1:
                raise
            time.sleep(wait * (2 ** attempt))
    return None


def domain_of(url):
    host = urllib.parse.urlsplit(url or "").hostname or ""
    return host[4:] if host.startswith("www.") else host


# --- Gemini -----------------------------------------------------------------------------------------------------

GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
_FLASH = re.compile(r"^models/gemini-(\d+(?:\.\d+)?)-flash$")


_PICKED = {}


def gemini_pick_model(key):
    """The newest stable gemini-X-flash that can generateContent with this key (looked up once per run)."""
    if "gemini" in _PICKED:
        return _PICKED["gemini"]
    listing = http_json("GET", f"{GEMINI_BASE}/models?pageSize=1000", headers={"x-goog-api-key": key})
    best = None
    for model in listing.get("models", []):
        match = _FLASH.match(model.get("name", ""))
        if match and "generateContent" in model.get("supportedGenerationMethods", []):
            version = float(match.group(1))
            if best is None or version > best[0]:
                best = (version, model["name"].split("/", 1)[1])
    if not best:
        raise EngineError("no gemini-X-flash model available for this key: pass a model explicitly", fatal=True)
    _PICKED["gemini"] = best[1]
    return best[1]


def gemini_parse(response):
    candidate = (response.get("candidates") or [{}])[0]
    meta = candidate.get("groundingMetadata") or {}
    queries = [q for q in meta.get("webSearchQueries") or [] if q and q.strip()]
    citations = []
    for chunk in meta.get("groundingChunks") or []:
        web = chunk.get("web") or {}
        # uri is a Google redirect; title (or domain on newer responses) names the cited site
        site = web.get("domain") or web.get("title") or ""
        citations.append({"url": web.get("uri", ""), "title": web.get("title", ""),
                          "domain": site[4:] if site.startswith("www.") else site})
    text = "".join(part.get("text", "") for part in (candidate.get("content") or {}).get("parts") or [])
    return {"queries": queries, "citations": citations, "text": text}


def gemini_ask(prompt, model, key):
    if model in (None, "", "auto"):
        model = gemini_pick_model(key)
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "tools": [{"google_search": {}}]}
    response = with_retries(lambda: http_json(
        "POST", f"{GEMINI_BASE}/models/{model}:generateContent", headers={"x-goog-api-key": key}, body=body))
    return {"model": model, **gemini_parse(response), "raw": response}


# --- OpenAI -----------------------------------------------------------------------------------------------------

OPENAI_URL = "https://api.openai.com/v1/responses"


def openai_parse(response):
    queries, citations = [], []
    text = []
    for item in response.get("output") or []:
        if item.get("type") == "web_search_call":
            action = item.get("action") or {}
            if action.get("type", "search") == "search":
                for query in [action.get("query")] + list(action.get("queries") or []):
                    if query and query.strip() and query not in queries:
                        queries.append(query)
            for source in action.get("sources") or []:
                if source.get("url"):
                    citations.append({"url": source["url"], "title": source.get("title", ""),
                                      "domain": domain_of(source["url"]), "kind": "source"})
        elif item.get("type") == "message":
            for part in item.get("content") or []:
                text.append(part.get("text", ""))
                for note in part.get("annotations") or []:
                    if note.get("type") == "url_citation" and note.get("url"):
                        citations.append({"url": note["url"], "title": note.get("title", ""),
                                          "domain": domain_of(note["url"]), "kind": "cited"})
    return {"queries": queries, "citations": citations, "text": "".join(text)}


def openai_ask(prompt, model, key):
    body = {"model": model, "input": prompt, "tools": [{"type": "web_search"}],
            "include": ["web_search_call.action.sources"]}
    response = with_retries(lambda: http_json(
        "POST", OPENAI_URL, headers={"Authorization": f"Bearer {key}"}, body=body))
    return {"model": response.get("model", model), **openai_parse(response), "raw": response}


# --- Anthropic --------------------------------------------------------------------------------------------------

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
# web_search_20260318 (dynamic filtering) needs Claude 4.6 or later; web_search_20250305 is the basic variant
ANTHROPIC_TOOL = os.environ.get("SKF_FANOUT_ANTHROPIC_TOOL", "web_search_20260318")
_CODE_QUERY = re.compile(r"""web_search\(\s*(?:query\s*=\s*)?(["'])(.+?)\1""")


def anthropic_parse(blocks):
    """Queries from web_search calls (direct, or made from code by dynamic filtering) and cited URLs."""
    queries, citations, text = [], [], []
    for block in blocks:
        kind = block.get("type")
        if kind == "server_tool_use":
            tool_input = block.get("input") or {}
            if block.get("name") == "web_search" and tool_input.get("query"):
                queries.append(tool_input["query"])
            else:  # code written by dynamic filtering may call web_search itself
                code = tool_input.get("code") or tool_input.get("command") or ""
                queries.extend(match.group(2) for match in _CODE_QUERY.finditer(code))
        elif kind == "web_search_tool_result":
            content = block.get("content")
            if isinstance(content, list):  # an error is an object, results are a list
                for result in content:
                    if result.get("url"):
                        citations.append({"url": result["url"], "title": result.get("title", ""),
                                          "domain": domain_of(result["url"]), "kind": "source"})
        elif kind == "text":
            text.append(block.get("text", ""))
            for cite in block.get("citations") or []:
                if cite.get("url"):
                    citations.append({"url": cite["url"], "title": cite.get("title", ""),
                                      "domain": domain_of(cite["url"]), "kind": "cited"})
    unique = []
    for query in queries:
        if query.strip() and query not in unique:
            unique.append(query)
    return {"queries": unique, "citations": citations, "text": "".join(text)}


def anthropic_ask(prompt, model, key, max_resumes=5):
    headers = {"x-api-key": key, "anthropic-version": "2023-06-01"}
    messages = [{"role": "user", "content": prompt}]
    body = {"model": model, "max_tokens": 16000, "messages": messages,
            "tools": [{"type": ANTHROPIC_TOOL, "name": "web_search", "max_uses": 8}]}
    if model.startswith(("claude-opus-5", "claude-sonnet-5-5", "claude-fable-5")):
        # Refusals on these models are re-run on a fallback model inside the same call
        headers["anthropic-beta"] = "server-side-fallback-2026-07-01"
        body["fallbacks"] = "default"
    blocks, container, responses = [], None, []
    for _ in range(max_resumes + 1):
        if container:
            body["container"] = container
        response = with_retries(lambda: http_json("POST", ANTHROPIC_URL, headers=headers, body=body))
        responses.append(response)
        content = response.get("content") or []
        blocks.extend(content)
        container = (response.get("container") or {}).get("id") or container
        if response.get("stop_reason") != "pause_turn":
            break
        # Resume the server-side loop: send the paused turn back unchanged, no extra user message
        messages.append({"role": "assistant", "content": content})
    last = responses[-1] if responses else {}
    if last.get("stop_reason") == "refusal":
        raise EngineError("the model declined this prompt (refusal)")
    return {"model": last.get("model", model), **anthropic_parse(blocks), "raw": responses}


ASK = {"gemini": gemini_ask, "openai": openai_ask, "anthropic": anthropic_ask}


def ask(engine, prompt, model=None):
    """Ask one engine one prompt: {"model", "queries", "citations", "text", "raw"}."""
    name, key = key_for(engine)
    if not key:
        raise EngineError(f"no key: set {' or '.join(ENGINES[engine]['keys'])}", fatal=True)
    return ASK[engine](prompt, model or ENGINES[engine]["default_model"], key)
