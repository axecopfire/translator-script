---
title: translator-script
description: A CLI tool that translates Markdown files using Azure Translator while preserving formatting.
ms.date: 2026-04-10
---

## Overview

translator-script is a quick command-line utility that translates Markdown files into any supported language
using the Azure Translator service. It automatically detects the source language and preserves Markdown
structure, including code blocks, inline code, images, links, and HTML tags, so the translated output
remains well-formatted and ready to use.

## Prerequisites

- Python 3.10 or later
- An Azure Translator resource with Entra ID (Azure AD) authentication enabled
- The `az login` CLI session (or another `DefaultAzureCredential`-compatible identity)

## Environment Variables

Create a `.env` file in the project root with the following values:

| Variable                    | Description                                        | Default                                         |
| --------------------------- | -------------------------------------------------- | ----------------------------------------------- |
| `AZURE_TRANSLATOR_ENDPOINT` | Translator endpoint URL                            | `https://api.cognitive.microsofttranslator.com` |
| `AZURE_TRANSLATOR_REGION`   | Azure region of the Translator resource (required) | None                                            |

## Installation

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Usage

```bash
source .venv/bin/activate
python translate.py <file> -t <language_code> [-o <output_file>]
```

### Arguments

| Argument         | Description                                                          |
| ---------------- | -------------------------------------------------------------------- |
| `file`           | Path to the Markdown file to translate                               |
| `-t`, `--to`     | Target language code (e.g., `en`, `es`, `fr`, `de`, `ja`, `zh-Hans`) |
| `-o`, `--output` | Output file path (defaults to `<filename>.<lang>.md`)                |

### Examples

Translate a Spanish document to English:

```bash
python translate.py input.md -t en
```

Translate to French with a custom output path:

```bash
python translate.py input.md -t fr -o output_fr.md
```

## How It Works

1. The script reads the source Markdown file.
2. Non-translatable tokens (code blocks, inline code, image tags, link URLs, HTML tags, and YAML
   frontmatter) are replaced with placeholders.
3. The remaining text is split into paragraph-sized blocks and sent to the Azure Translator API in
   batches of up to 25 elements.
4. Translated text is reassembled, placeholders are restored, and the result is written to the output file.

Authentication uses `DefaultAzureCredential` from the Azure Identity SDK, so it works seamlessly with
`az login`, managed identities, and other standard Azure credential sources.
