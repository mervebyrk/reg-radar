# 📡 RegRadar

**Open-source, citation-verified regulatory monitoring AI agent — GitHub-style legal article diffs, internal policy conflict detection, BYOK cloud LLMs, and 100% local Ollama support (KVKK / GDPR friendly).**

[![CI](https://github.com/mervebyrk/reg-radar/actions/workflows/ci.yml/badge.svg)](https://github.com/mervebyrk/reg-radar/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB.svg)](#quickstart)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Ollama Local](https://img.shields.io/badge/Privacy-100%25%20Local%20Ollama-10b981)](#privacy-first-local-execution-with-ollama)

---

## Why RegRadar?

Every morning, compliance, legal, fintech, and product teams manually scan the Turkish Official Gazette (*Resmî Gazete*) and regulatory announcements — where amendments often arrive without context:

> *"The phrase in Article 16(2) of Regulation X has been amended from 'thirty days' to 'fifteen days'."*

Existing RegTech solutions are closed-source enterprise SaaS tools that send sensitive corporate policies to third-party clouds. **RegRadar** is a transparent, open-source alternative built around five principles:

1. **Company Profile Filtering & Risk vs. Opportunity Classification** — Configure your organization's sectors, company scale, active licenses/operations, watched regulators, priority keywords, and noise exclusions (`CompanyProfile`). RegRadar filters out irrelevant gazette noise and separates every applicable clause into **🔴 Risks / Burdens** vs. **🟢 Opportunities / Benefits** (grants, tax exemptions, regulatory relief) with a 0–100 relevance score.
2. **GitHub-Style Legal Article Diffs** — Side-by-side red/green inline word diffs between old and amended articles, plus automatic numeric/deadline shift detection (`72 saat → 24 saat`, `30 gün → 15 gün`).
3. **Deterministic Hallucination Shield (`guardrails.py`)** — Every AI-generated action item must emit a verbatim quote and a structured `Resmî Gazete Date / Issue / Article` citation, which is mechanically verified against the source text before rendering. If no relevant change exists, the agent **abstains** instead of guessing.
4. **Internal Policy Gap Check** — Upload an internal Markdown, TXT, or PDF policy (e.g., KVKK Privacy Notice, Distance Sales Agreement, Security Policy) and flag paragraphs that conflict with new regulatory amendments — with dual-side citation verification.
5. **Zero-Key Demo + BYOK + 100% Local Ollama** — Explore immediately with bundled demo issues (zero API keys), bring your own cloud key (**Gemini, OpenAI, Claude, Grok**), or run completely air-gapped with **Ollama native JSON-schema structured outputs** (`qwen3`, `qwen2.5`, `llama3.1`, `gemma3`).

---

## Architecture

```text
Resmî Gazete (resmigazete.gov.tr) / Offline Demo Dataset
        │
        ▼
┌─────────────────────────────────┐
│ Ingestion & Article Parser      │  windows-1254/UTF-8 safe scraper, PDF extractor,
│ (resmi_gazete.py, parser.py)    │  MADDE / GEÇİCİ MADDE / amendment target parser
└───────────────┬─────────────────┘
                │
        ┌───────┴───────────────────────────┐
        ▼                                   ▼
┌──────────────────────┐         ┌───────────────────────────────────┐
│ Article Diff Engine  │         │ Structured RAG & Policy Gap Agent │
│ (article_diff.py)    │         │ (impact_agent.py, policy_gap.py)  │
│ Line + inline word   │         │ Pydantic v2 JSON schema via       │
│ GitHub-style HTML    │         │ Demo / Local Ollama / BYOK Cloud  │
└──────────────────────┘         └─────────────────┬─────────────────┘
                                                   │
                                                   ▼
                                 ┌───────────────────────────────────┐
                                 │ Deterministic Citation Verifier   │
                                 │ (guardrails.py)                   │
                                 │ Exact + Turkish-aware fuzzy quote │
                                 │ verification & abstention check   │
                                 └─────────────────┬─────────────────┘
                                                   │
                     ┌─────────────────────────────┼─────────────────────────────┐
                     ▼                             ▼                             ▼
           Streamlit Web UI              GitHub Actions Cron              FastMCP Server
        (EN/TR bilingual app)        (Slack / Discord / Telegram)    (Claude / Cursor / CLI)
```

---

## Quickstart (10 Seconds, Zero API Keys)

```bash
# 1. Clone and install with uv
git clone https://github.com/mervebyrk/reg-radar.git
cd reg-radar
uv sync --extra dev

# 2. Launch the interactive web UI in instant Demo Mode
uv run streamlit run app/streamlit_app.py
```

Or run the CLI digest directly in your terminal:

```bash
# Instant offline demo digest using a saved Company Profile (Risks + Opportunities + Noise filtering)
uv run reg-radar digest --profile data/demo/company_profile.json --lang en

# Show ONLY Opportunities (benefits/grants) or ONLY Risks (burdens)
uv run reg-radar digest --profile data/demo/company_profile.json --direction opportunity --lang tr

# Live Official Gazette fetch with Google Gemini (reads GEMINI_API_KEY from .env)
uv run reg-radar digest --live --profile data/demo/company_profile.json --provider gemini
```

---

## Privacy-First Local Execution with Ollama

For KVKK / GDPR-sensitive internal policies that cannot leave your network, RegRadar uses Ollama's native grammar-constrained JSON schema decoding (`format=Schema.model_json_schema()`, `temperature=0.0`):

```bash
ollama pull qwen3:8b
ollama serve

uv run reg-radar digest --sector fintech --provider ollama --model qwen3:8b
```

Supported providers:

| Provider | Flag | Data Egress | Structured Output Mechanism |
| :--- | :--- | :--- | :--- |
| **Demo (Offline)** | `--provider demo` | None | Deterministic grounded extractor |
| **Ollama (Local)** | `--provider ollama` | **None (100% local)** | Native `format` JSON schema grammar |
| **OpenAI (BYOK)** | `--provider openai` | OpenAI API | `response_format: json_object` + Pydantic v2 |
| **Anthropic Claude (BYOK)** | `--provider anthropic` | Anthropic API | Forced `tool_use` JSON schema |
| **xAI Grok (BYOK)** | `--provider grok` | xAI API | OpenAI-compatible JSON mode |
| **Google Gemini (BYOK)** | `--provider gemini` | Google Gemini API (`store=false`) | v1 Interactions API `response_format` JSON schema (`gemini-3.5-flash-lite` / `gemini-helium`) |

---

## Citation Verification Evals

Run the automated 18-case benchmark testing exact Turkish quotes, Turkish locale case-folding (`İ`/`ı`), punctuation/dash normalization, fabricated Official Gazette issue numbers, short-quote evasion, and hallucinated rules:

```bash
uv run python -m evals.citation_eval
```

| Metric | Score |
| :--- | :---: |
| Benchmark Cases Passed | **18 / 18 (100.0%)** |
| Citation Verification Precision | **100.0%** |
| Citation Verification Recall | **100.0%** |
| Hallucination Catch Rate | **100.0%** |

---

## Optional MCP Server Integration

Expose RegRadar's verified digest, GitHub-style article diff, and policy gap tools directly to Claude Desktop, Cursor, or Gemini CLI via **FastMCP**:

```bash
uv sync --extra mcp
uv run python -m reg_radar.mcp_server
```

---

## Zero-Server Daily Automation

`.github/workflows/daily_digest.yml` runs automatically every weekday at **07:30 TR (04:30 UTC)** via GitHub Actions and dispatches verified summaries to **Slack**, **Discord**, or **Telegram** webhooks. Configure repository secrets (`SLACK_WEBHOOK_URL`, `DISCORD_WEBHOOK_URL`, or `TELEGRAM_BOT_TOKEN` + `TELEGRAM_CHAT_ID`) and optional BYOK keys in GitHub Settings.

---

## Legal Disclaimer

> RegRadar is an open-source regulatory screening and source-navigation tool. Output summaries, article diffs, and policy gap flags do **not** constitute legal advice. Always verify binding obligations against the official *Resmî Gazete* publication and qualified legal counsel.

---

*Türkçe Özet: RegRadar, T.C. Resmî Gazete değişikliklerini günlük tarayan, GitHub tarzı kırmızı/yeşil madde diff'i, kaynak doğrulamalı sektörel etki özeti, iç politika çakışma analizi ve KVKK dostu yerel Ollama desteği sunan açık kaynak bir RegTech ajanıdır.*
