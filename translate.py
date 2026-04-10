#!/usr/bin/env python3
"""
Markdown Translator CLI — translates markdown files via Azure Translator
while preserving code blocks, inline code, and link URLs.
"""

import argparse
import json
import os
import re
import sys
import uuid

import requests
from azure.identity import DefaultAzureCredential
from dotenv import load_dotenv

load_dotenv()

TRANSLATOR_ENDPOINT = os.getenv(
    "AZURE_TRANSLATOR_ENDPOINT", "https://api.cognitive.microsofttranslator.com"
)
TRANSLATOR_REGION = os.getenv("AZURE_TRANSLATOR_REGION")

# Entra ID token auth — works with az login, managed identity, etc.
_credential = DefaultAzureCredential()
_TOKEN_SCOPE = "https://cognitiveservices.azure.com/.default"


def _get_auth_headers() -> dict[str, str]:
    """Return Entra ID bearer token auth headers."""
    token = _credential.get_token(_TOKEN_SCOPE).token
    return {"Authorization": f"Bearer {token}"}


# Azure Translator limits: max 25 elements per request, each ≤50 000 chars
BATCH_SIZE = 25
MAX_CHARS = 50_000


def translate_texts(texts: list[str], target_lang: str) -> list[str]:
    """Send a list of strings to Azure Translator and return translations."""
    if not texts:
        return []

    # Custom subdomain endpoints require /translator/text/v3.0/ path prefix;
    # the global endpoint (api.cognitive.microsofttranslator.com) uses /translate directly.
    base = TRANSLATOR_ENDPOINT.rstrip("/")
    if "cognitiveservices.azure.com" in base:
        url = f"{base}/translator/text/v3.0/translate"
    else:
        url = f"{base}/translate"
    params = {"api-version": "3.0", "to": target_lang}
    headers = {
        **_get_auth_headers(),
        "Ocp-Apim-Subscription-Region": TRANSLATOR_REGION,
        "Content-Type": "application/json",
        "X-ClientTraceId": str(uuid.uuid4()),
    }

    results: list[str] = []
    for i in range(0, len(texts), BATCH_SIZE):
        batch = texts[i: i + BATCH_SIZE]
        body = [{"Text": t} for t in batch]
        resp = requests.post(url, params=params,
                             headers=headers, json=body, timeout=30)
        if resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", "5"))
            print(
                f"Rate-limited. Retrying in {retry_after}s …", file=sys.stderr)
            import time
            time.sleep(retry_after)
            resp = requests.post(url, params=params,
                                 headers=headers, json=body, timeout=30)
        resp.raise_for_status()
        for item in resp.json():
            results.append(item["translations"][0]["text"])
    return results


# ---------------------------------------------------------------------------
# Markdown-aware segmentation
# ---------------------------------------------------------------------------

# Matches fenced code blocks (``` or ~~~) and indented code blocks
_FENCED_CODE = re.compile(
    r"(^[ \t]*(?:```|~~~).*?^[ \t]*(?:```|~~~))", re.MULTILINE | re.DOTALL)
_INLINE_CODE = re.compile(r"(`{1,2})(.+?)\1")
_LINK_URL = re.compile(r"(\[.*?\])(\(.*?\))")
_IMAGE = re.compile(r"(!\[.*?\]\(.*?\))")
_HTML_TAG = re.compile(r"(<[^>]+>)")
_FRONTMATTER = re.compile(r"^---\n.*?\n---\n", re.DOTALL)


def _protect(text: str) -> tuple[str, dict[str, str]]:
    """Replace non-translatable tokens with placeholders, return map."""
    placeholders: dict[str, str] = {}
    counter = 0

    def _make_ph(match_text: str) -> str:
        nonlocal counter
        ph = f"§PH{counter}§"
        placeholders[ph] = match_text
        counter += 1
        return ph

    # Frontmatter
    m = _FRONTMATTER.match(text)
    if m:
        text = _make_ph(m.group()) + text[m.end():]

    # Fenced code blocks
    text = _FENCED_CODE.sub(lambda m: _make_ph(m.group()), text)

    # Images (before links, since images start with !)
    text = _IMAGE.sub(lambda m: _make_ph(m.group()), text)

    # Link URLs — keep display text translatable, protect the URL part
    text = _LINK_URL.sub(lambda m: m.group(1) + _make_ph(m.group(2)), text)

    # Inline code
    text = _INLINE_CODE.sub(lambda m: _make_ph(m.group()), text)

    # HTML tags
    text = _HTML_TAG.sub(lambda m: _make_ph(m.group()), text)

    return text, placeholders


def _restore(text: str, placeholders: dict[str, str]) -> str:
    for ph, original in placeholders.items():
        text = text.replace(ph, original)
    return text


def translate_markdown(md_text: str, target_lang: str) -> str:
    """Translate a markdown document preserving structure."""
    protected, placeholders = _protect(md_text)

    # Split into paragraphs (double newline boundaries)
    blocks = re.split(r"(\n{2,})", protected)

    to_translate: list[tuple[int, str]] = []
    for idx, block in enumerate(blocks):
        stripped = block.strip()
        # Skip empty blocks, whitespace-only, or blocks that are entirely placeholders
        if not stripped or re.fullmatch(r"[\s§PH\d§]*", stripped):
            continue
        # Skip if the block is too large (shouldn't happen for normal docs)
        if len(stripped) > MAX_CHARS:
            print(
                f"Warning: block {idx} exceeds {MAX_CHARS} chars, skipping.", file=sys.stderr)
            continue
        to_translate.append((idx, stripped))

    if not to_translate:
        return _restore(protected, placeholders)

    texts = [t for _, t in to_translate]
    translated = translate_texts(texts, target_lang)

    for (idx, _original), new_text in zip(to_translate, translated):
        # Preserve original leading/trailing whitespace pattern
        leading = len(blocks[idx]) - len(blocks[idx].lstrip("\n"))
        trailing = len(blocks[idx]) - len(blocks[idx].rstrip("\n"))
        prefix = blocks[idx][:leading] if leading else ""
        suffix = blocks[idx][-trailing:] if trailing else ""
        blocks[idx] = prefix + new_text + suffix

    result = "".join(blocks)
    return _restore(result, placeholders)


def main():
    parser = argparse.ArgumentParser(
        description="Translate a Markdown file using Azure Translator (auto-detects source language)."
    )
    parser.add_argument("file", help="Path to the markdown file to translate.")
    parser.add_argument(
        "-t",
        "--to",
        required=True,
        help="Target language code, e.g. es, fr, de, ja, zh-Hans.",
    )
    parser.add_argument(
        "-o",
        "--output",
        help="Output file path. Defaults to <filename>.<lang>.md",
    )
    args = parser.parse_args()

    # Validate config
    if not TRANSLATOR_REGION:
        print(
            "Error: Set AZURE_TRANSLATOR_REGION in .env",
            file=sys.stderr,
        )
        sys.exit(1)

    src = args.file
    if not os.path.isfile(src):
        print(f"Error: File not found: {src}", file=sys.stderr)
        sys.exit(1)

    md_text = open(src, encoding="utf-8").read()

    print(f"Translating {src} → {args.to} …")
    translated = translate_markdown(md_text, args.to)

    out_path = args.output
    if not out_path:
        base, ext = os.path.splitext(src)
        out_path = f"{base}.{args.to}{ext}"

    with open(out_path, "w", encoding="utf-8") as f:
        f.write(translated)

    print(f"Done → {out_path}")


if __name__ == "__main__":
    main()
