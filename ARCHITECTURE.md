# MevzuatRadar — Mimari ve Klasör Yapısı

## 1. Önerilen GitHub Repo Yapısı
```text
mevzuat-radar/
├── .github/
│   └── workflows/
│       ├── ci.yml                 # Lint, unit tests, eval tests
│       └── daily_digest.yml       # Her sabah 07:30 TR cron job + webhook bildirimi
├── data/
│   └── demo/                      # API anahtarsız demo modu için gerçek örnek gün & diff'ler
├── src/
│   └── mevzuat_radar/
│       ├── __init__.py
│       ├── ingestion/
│       │   ├── resmi_gazete.py    # Günlük fihrist & metin/PDF çekici
│       │   └── parser.py          # Madde bazlı yapılandırılmış ayrıştırıcı
│       ├── diff/
│       │   └── article_diff.py    # Eski madde vs. yeni madde satır/kelime diff motoru
│       ├── providers/
│       │   ├── base.py            # Ortak LLM arayüzü
│       │   ├── cloud.py           # OpenAI, Claude, Grok (BYOK)
│       │   └── ollama_local.py    # Tamamen yerel Ollama sağlayıcısı
│       ├── rag/
│       │   ├── impact_agent.py    # Sektörel etki özeti + zorunlu atıf şeması (Pydantic)
│       │   ├── policy_gap.py      # Yüklenen iç politika dokümanı ile çakışma analizi
│       │   └── guardrails.py      # Citation verifier & abstention kontrolü
│       └── notify/
│           └── webhooks.py        # Slack / Discord / Telegram özet bildirimi
├── app/
│   └── streamlit_app.py           # Web arayüzü (Demo / BYOK / Ollama)
├── evals/
│   └── citation_eval.py           # Kaynak atfı & halüsinasyon testi
├── tests/
├── pyproject.toml
└── README.md
```

## 2. Güvenilirlik ve Kaynak Doğrulama Mimarisi
- **Yapılandırılmış Çıktı (Structured Output):** LLM'den serbest metin yerine Pydantic şeması istenir:
  - `summary`
  - `affected_sectors`
  - `action_items[]` → her biri için `quote` (birebir alıntı), `source_ref` (Tarih/Sayı/Madde), `deadline` (varsa)
- **Alıntı Doğrulayıcı (`guardrails.py`):** Modelin ürettiği `quote` alanının gerçekten kaynak metin içinde geçip geçmediği deterministik (fuzzy/substring) olarak doğrulanır; geçmiyorsa uyarı bayrağı veya yeniden üretim tetiklenir.
- **Yasal Uyarı:** Arayüzde ve raporlarda çıktının hukuki danışmanlık yerine geçmediği, yalnızca ön tarama ve kaynak yönlendirme amaçlı olduğu açıkça belirtilir.
