# 📡 RegRadar

**Open-source, citation-verified regulatory intelligence agent — filter Official Gazette noise with your Company Profile, separate Opportunities from Risks, inspect GitHub-style legal diffs, and detect internal policy conflicts with BYOK Cloud LLMs or 100% local Ollama.**

🇺🇸 **English** &nbsp;|&nbsp; [🇹🇷 Türkçe Dokümantasyon (README.tr.md)](README.tr.md)

[![CI](https://github.com/mervebyrk/reg-radar/actions/workflows/ci.yml/badge.svg)](https://github.com/mervebyrk/reg-radar/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB.svg)](#quickstart)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Ollama Local](https://img.shields.io/badge/Privacy-100%25%20Local%20Ollama-10b981)](#privacy-first-local-execution-with-ollama)

---

## What Problem Does RegRadar Solve?

Every morning, compliance, legal, fintech, and product teams manually scan the Turkish Official Gazette (*Resmî Gazete*) and regulatory announcements — where amendments often arrive without context:

> *"The phrase in Article 16(2) of Regulation X has been amended from 'thirty days' to 'fifteen days'."*

Existing RegTech solutions are closed-source enterprise SaaS tools that charge high fees and require uploading sensitive corporate policies to third-party clouds. **RegRadar** is a transparent, open-source alternative built around five principles:

1. **🏢 Company Profile & Risk vs. Opportunity Filtering** — Enter your organization's details manually from scratch (or start from a ready template / import JSON): company size, revenue band, primary & secondary sectors, active licenses/operations, watched regulators, priority keywords, and noise exclusions (`CompanyProfile`). RegRadar automatically drops irrelevant acts (e.g., forestry, appointments) before calling the LLM and classifies every applicable clause as:
   - **🔴 Risk / Compliance Burden** (tighter deadlines, new costs, obligations, penalties)
   - **🟢 Opportunity / Benefit** (grants, tax exemptions, regulatory relief, digital filing channels)
   - **⚪ Neutral / Informational**
   with a **0–100 relevance score** and a tailored rationale explaining *why* it matters to your company.
2. **🔀 GitHub-Style Legal Article Diffs** — Side-by-side red/green inline word diffs between old and amended legal articles, plus automatic numeric/deadline shift detection (`72 saat → 24 saat`, `30 gün → 15 gün`).
3. **🛡️ Deterministic Hallucination Shield (`guardrails.py`)** — Every AI-generated action item must emit a complete verbatim quote and a structured `Resmî Gazete Date / Issue / Article` citation, mechanically verified word-for-word against the source text before display. If no relevant change exists, the agent **abstains** instead of guessing.
4. **📄 Internal Policy Gap Check** — Upload your internal policy (`.pdf`, `.md`, `.txt`), paste paragraphs directly, or test with the bundled sample policy. RegRadar flags outdated clauses with **dual-side verbatim verification** (both your policy excerpt and the Official Gazette clause).
5. **⚡ Zero-Key Demo + BYOK Cloud + 100% Local Ollama** — Explore instantly in Demo Mode (zero API keys), connect your own key (**Google Gemini, OpenAI, Anthropic Claude, xAI Grok**) via `.env` or UI, or run completely air-gapped with **Ollama native JSON-schema structured outputs** (`qwen3`, `qwen2.5`, `llama3.1`, `gemma3`).

---

## Architecture

```text
Live Resmî Gazete (single date or multi-day range, category/keyword filters) / Demo Dataset
        │
        ▼
┌─────────────────────────────────────────┐
│ Ingestion & Article Parser              │  windows-1254/UTF-8 safe scraper, holiday 404 skip,
│ (resmi_gazete.py, parser.py)            │  HTML/PDF extractor, MADDE / GEÇİCİ MADDE parser
└───────────────────┬─────────────────────┘
                    │
        ┌───────────┴────────────────────────────────┐
        ▼                                            ▼
┌──────────────────────┐              ┌─────────────────────────────────────────┐
│ Article Diff Engine  │              │ Company-Profile Pre-Filter & RAG Agents │
│ (article_diff.py)    │              │ (impact_agent.py, policy_gap.py)        │
│ Red/green inline     │              │ Noise filter + Risk vs. Opportunity     │
│ GitHub-style HTML    │              │ via Demo / Local Ollama / BYOK Cloud    │
└──────────────────────┘              └────────────────────┬────────────────────┘
                                                           │
                                                           ▼
                                      ┌─────────────────────────────────────────┐
                                      │ Deterministic Hallucination Shield      │
                                      │ (guardrails.py)                         │
                                      │ Exact + Turkish-aware quote & citation  │
                                      │ verification + abstention enforcement   │
                                      └────────────────────┬────────────────────┘
                                                           │
                     ┌─────────────────────────────────────┼─────────────────────────────────────┐
                     ▼                                     ▼                                     ▼
          Streamlit Web App (EN/TR)             GitHub Actions Cron + Webhooks             FastMCP Server
     (Profile, Brief, Diff, Policy Check)         (Slack / Discord / Telegram)        (Claude / Cursor / CLI)
```

---

## Quickstart (10 Seconds, Zero API Keys)

```bash
# 1. Clone and install with uv
git clone https://github.com/mervebyrk/reg-radar.git
cd reg-radar
uv sync --no-editable --extra dev

# 2. Launch the interactive web UI (English & Turkish toggle built in)
.venv/bin/streamlit run app/streamlit_app.py
```

> **macOS iCloud Tip:** Using `uv sync --no-editable` prevents macOS iCloud (`UF_HIDDEN`) from hiding editable `.pth` files inside `~/Documents`.

### CLI Usage

```bash
# Instant offline demo digest using a Company Profile (Risks + Opportunities + Noise filtering)
.venv/bin/reg-radar digest --profile data/demo/company_profile.json --lang en

# Show ONLY Opportunities (grants/benefits) in Turkish
.venv/bin/reg-radar digest --profile data/demo/company_profile.json --direction opportunity --lang tr

# Live Official Gazette fetch with Google Gemini (automatically reads GEMINI_API_KEY from .env)
.venv/bin/reg-radar digest --live --profile data/demo/company_profile.json --provider gemini

# 100% local KVKK-friendly run with Ollama
.venv/bin/reg-radar digest --live --profile data/demo/company_profile.json --provider ollama --model qwen3:8b
```

---

## Web UI Walkthrough (4 Tabs)

| Tab | What You Can Do |
| :--- | :--- |
| **📋 Impact Brief (Risk vs. Opportunity)** | View KPI counters (`🔴 Risks`, `🟢 Opportunities`, `🧹 Filtered Noise`, `🛡️ Source Accuracy`), filter by direction / relevance score / priority / regulator, inspect company-specific rationale, and read complete verified Official Gazette quotes. Results are cached per session so filtering costs zero extra API calls. |
| **🏢 Company Profile & Filters** | Enter your own company details manually from scratch (`Start Blank Form`), load a ready template (Fintech, E-Commerce, AI SaaS), or import/export `company_profile.json`. |
| **🔀 Article Diff Viewer** | Inspect red/green inline word diffs of amended articles or paste any two legal texts for instant comparison. |
| **🛡️ Policy Gap Check** | Upload a `.pdf`, `.md`, or `.txt` internal policy, paste text directly, or test with the bundled sample policy to catch clauses that conflict with new regulations. |

---

## Providers & Privacy (Zero-Key, Local Ollama, BYOK Cloud)

Copy `.env.example` to `.env` and add any key you want — RegRadar loads `.env` automatically in both CLI and Streamlit without ever exposing keys in URLs or logs.

| Provider | Flag | Data Egress | Structured Output Mechanism |
| :--- | :--- | :--- | :--- |
| **Instant Demo** | `--provider demo` | None | Deterministic grounded extractor |
| **Ollama (Local)** | `--provider ollama` | **None (100% local / KVKK)** | Native `format` JSON schema grammar (`qwen3`, `qwen2.5`, `llama3.1`) |
| **Google Gemini (BYOK)** | `--provider gemini` | Google Gemini API (`store=false`) | v1 Interactions API `response_format` JSON schema (`gemini-3.5-flash-lite` / `gemini-helium`) |
| **OpenAI (BYOK)** | `--provider openai` | OpenAI API | `response_format: json_object` + Pydantic v2 |
| **Anthropic Claude (BYOK)** | `--provider anthropic` | Anthropic API | Forced `tool_use` JSON schema |
| **xAI Grok (BYOK)** | `--provider grok` | xAI API | OpenAI-compatible JSON mode |

### Privacy-First Local Execution with Ollama

```bash
ollama pull qwen3:8b
ollama serve
.venv/bin/reg-radar digest --profile data/demo/company_profile.json --provider ollama --model qwen3:8b
```

---

## Verification, Tests & Citation Evals

```bash
# Lint, unit/integration tests (26 tests), and 18-case citation verification benchmark
.venv/bin/ruff check src app evals tests
.venv/bin/pytest -v
.venv/bin/python -m evals.citation_eval
```

| Suite / Metric | Result |
| :--- | :---: |
| Automated Unit & Integration Tests (`pytest`) | **26 / 26 passing** |
| Citation Verification Benchmark (`evals/citation_eval.py`) | **18 / 18 (100.0%)** |
| Citation Precision & Recall | **100.0% / 100.0%** |
| Hallucination Catch Rate | **100.0%** |

---

## Optional MCP Server & Zero-Server Daily Automation

- **FastMCP Server:** Expose RegRadar's verified digest, article diff, and policy gap tools to Claude Desktop, Cursor, or Gemini CLI:
  ```bash
  uv sync --extra mcp
  .venv/bin/python -m reg_radar.mcp_server
  ```
- **GitHub Actions Daily Cron:** [`.github/workflows/daily_digest.yml`](.github/workflows/daily_digest.yml) runs automatically every weekday at **07:30 TR (04:30 UTC)** and sends Risk/Opportunity grouped digests to **Slack**, **Discord**, or **Telegram** webhooks.

---

## Legal Disclaimer

> RegRadar is an open-source regulatory screening and source-navigation tool. Output summaries, Risk/Opportunity classifications, article diffs, and policy gap flags do **not** constitute legal advice. Always verify binding obligations against the official *Resmî Gazete* publication and qualified legal counsel.

---

👉 **Türkçe kullanıcılar için detaylı kurulum ve kullanım rehberi:** [🇹🇷 README.tr.md](README.tr.md)
