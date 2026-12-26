# 📡 RegRadar — Türkçe Kullanım Rehberi

**Açık kaynaklı, kaynak doğrulamalı mevzuat takip ajanı — Kurum profilinizle gereksiz Resmî Gazete gürültüsünü eleyin, şirketinizin yararına (Fırsat) ve zararına (Risk/Yükümlülük) olan maddeleri ayırın, kırmızı/yeşil madde farklarını (diff) inceleyin ve iç politikalarınızdaki çakışmaları yakalayın.**

[🇺🇸 English README (Primary)](README.md) &nbsp;|&nbsp; 🇹🇷 **Türkçe**

[![CI](https://github.com/mervebyrk/reg-radar/actions/workflows/ci.yml/badge.svg)](https://github.com/mervebyrk/reg-radar/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB.svg)](#hızlı-başlangıç)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Ollama Yerel](https://img.shields.io/badge/Gizlilik-%25100%20Yerel%20Ollama-10b981)](#kvkk-dostu-yerel-çalıştırma-ollama)

---

## Neye Çözüm Sunuyor?

Şirketler, hukuk/uyum (compliance) ekipleri ve girişimciler her sabah Resmî Gazete'yi taramak zorunda kalır; üstelik değişiklikler çoğunlukla bağlamsız gelir:

> *"X Yönetmeliğinin 16 ncı maddesindeki 'otuz gün' ibaresi 'on beş gün' şeklinde değiştirilmiştir."*

Mevcut RegTech ürünleri kapalı kaynaklı, yüksek maliyetli kurumsal SaaS çözümleridir ve hassas şirket belgelerini dış bulutlara göndermeyi gerektirir. **RegRadar** bu probleme 5 temel çözüm sunar:

1. **🏢 Kurum Profili & Yararımıza / Zararımıza Ayrımı:** Şirket bilgilerinizi sıfırdan elle girin (veya hazır şablondan başlayın / `.json` içe aktarın): çalışan ölçeği, ciro bandı, sektörler, sahip olunan lisanslar/operasyonlar, takip edilen kurumlar, öncelikli kelimeler ve hariç tutulacak gürültü konuları. RegRadar ilgisiz yönetmelikleri (ör. orman, atama kararları) otomatik eler ve kalan maddeleri şirketiniz özelinde ayırır:
   - **🔴 Zararımıza (Risk / Yükümlülük):** Yeni yükümlülük, süre daralması, maliyet artışı, teknik zorunluluk veya ceza.
   - **🟢 Yararımıza (Fırsat / Avantaj):** Hibe, teşvik, vergi muafiyeti, süreç kolaylığı veya dijital başvuru imkânı.
   - **⚪ Nötr (Bilgilendirme):** Doğrudan ek maliyet veya avantaj yaratmayan usul güncellemeleri.
2. **🔀 GitHub Tarzı Madde Diff'i:** Değiştirilen maddenin eski ve yeni hâlini satır + kelime düzeyinde kırmızı/yeşil farklarla gösterir ve süre/eşik değişimlerini (`72 saat → 24 saat`, `30 gün → 15 gün`) otomatik özetler.
3. **🛡️ Halüsinasyon Kalkanı (`guardrails.py`):** Yapay zekânın ürettiği her aksiyon maddesinde eksiksiz birebir alıntı ve `RG Tarih / Sayı / Madde` atfı zorunludur; Python kodu bunları kaynak metinde mekanik olarak doğrular. Kurumu ilgilendiren değişiklik yoksa uydurmak yerine **çekimser (*abstention*)** kalır.
4. **📄 İç Politika Çakışma Kontrolü:** KVKK Aydınlatma Metni, Mesafeli Satış Sözleşmesi veya Bilgi Güvenliği Politikanızı `.pdf`, `.md`, `.txt` olarak yükleyin ya da metni doğrudan yapıştırın. Güncel Resmî Gazete hükümleriyle çelişen paragraflar çift taraflı birebir doğrulamayla işaretlenir.
5. **⚡ Kurulumsuz Demo + BYOK Bulut + %100 Yerel Ollama:** API anahtarsız anında Demo modunda deneyebilir, kendi anahtarınızla (**Google Gemini, OpenAI, Anthropic Claude, xAI Grok**) çalıştırabilir veya hassas belgeler için **Ollama ile %100 yerel (cihazdan sıfır veri çıkışı)** kullanabilirsiniz.

---

## Hızlı Başlangıç (10 Saniye, API Anahtarı Gerekmez)

```bash
# 1. Repoyu klonlayın ve bağımlılıkları kurun
git clone https://github.com/mervebyrk/reg-radar.git
cd reg-radar
uv sync --no-editable --extra dev

# 2. Web arayüzünü başlatın (sol menüden Türkçe seçebilirsiniz)
.venv/bin/streamlit run app/streamlit_app.py
```

> **macOS iCloud İpucu:** Proje `~/Documents` altındaysa `uv sync --no-editable` kullanmak macOS iCloud gizli dosya (`UF_HIDDEN`) kaynaklı import sorunlarını önler.

### Terminal (CLI) Kullanımı

```bash
# Kurum profiliyle çevrimdışı hızlı özet (Riskler + Fırsatlar + Elenen Gürültü)
.venv/bin/reg-radar digest --profile data/demo/company_profile.json --lang tr

# Yalnızca şirket yararına olan Fırsatları (hibe/teşvik) listele
.venv/bin/reg-radar digest --profile data/demo/company_profile.json --direction opportunity --lang tr

# Canlı Resmî Gazete + Google Gemini (.env içindeki GEMINI_API_KEY otomatik okunur)
.venv/bin/reg-radar digest --live --profile data/demo/company_profile.json --provider gemini --lang tr

# %100 yerel KVKK dostu Ollama çalıştırma
.venv/bin/reg-radar digest --live --profile data/demo/company_profile.json --provider ollama --model qwen3:8b --lang tr
```

---

## Web Arayüzü (4 Sekme)

| Sekme | Ne İşe Yarar? |
| :--- | :--- |
| **📋 Etki Özeti (Yarar / Zarar)** | `🔴 Zararımıza`, `🟢 Yararımıza`, `🧹 Elenen Gürültü` ve `🛡️ Kaynak Doğrulama` sayaçlarını görün; Yarar/Zarar, İlgi Puanı, Önem Derecesi ve Kurum bazlı anında filtreleyin. Sonuçlar önbelleğe alındığı için filtre değişiminde ekstra API çağrısı yapılmaz. |
| **🏢 Kurum Profili & Filtreler** | **Boş Form Aç** ile kendi şirketinizi sıfırdan elle girin, hazır şablonlardan (Fintek, E-Ticaret, Yapay Zekâ SaaS) başlayın veya profilinizi `.json` olarak indirip/yükleyin. |
| **🔀 Madde Diff Görüntüleyici** | Değişen maddelerin eski ve yeni metinlerini kırmızı/yeşil farklarla inceleyin veya kendi iki metninizi karşılaştırın. |
| **🛡️ İç Politika Çakışma Kontrolü** | `.pdf/.md/.txt` dosya yükleyin, metin yapıştırın veya örnek iç politika ile tek tıkla çakışma analizi çalıştırın. |

**Canlı Resmî Gazete Kaynağı:** Sol menüden canlı moda geçtiğinizde **Bugün**, **Son 3 Gün**, **Son 7 Gün**, **Tek Tarih** veya **Tarih Aralığı** (14 güne kadar, hafta sonu/tatil günlerini otomatik atlayarak) seçebilir; **Tarama Derinliği** (`Hızlı 5/gün`, `Dengeli 10/gün`, `Kapsamlı 20/gün`), mevzuat türü (`YÖNETMELİK`, `TEBLİĞ`, `KANUN` vb.) ve başlık kelimesine göre ön filtreleme yapabilirsiniz.

---

## KVKK Dostu Yerel Çalıştırma (Ollama) & API Sağlayıcıları

`.env.example` dosyasını `.env` olarak kopyalayıp istediğiniz API anahtarını ekleyebilirsiniz; CLI ve Streamlit `.env` dosyasını otomatik okur ve anahtarları asla URL veya loglara yazmaz.

```bash
# Tamamen yerel (internetsiz / sıfır veri çıkışı) kullanım:
ollama pull qwen3:8b
ollama serve
```

- **Hızlı Demo:** Sıfır API anahtarı, deterministik kaynak doğrulamalı demo
- **Yerel Ollama:** `format=Pydantic.model_json_schema()` gramer kısıtlı yerel çalışma
- **Google Gemini (BYOK):** `v1/interactions` API + `store=false` (`gemini-3.5-flash-lite` / `gemini-helium`)
- **OpenAI / Anthropic Claude / xAI Grok (BYOK):** Yapılandırılmış JSON çıktı + otomatik `429/503` yeniden deneme

---

## Testler, Eval ve Otomasyon

```bash
.venv/bin/ruff check src app evals tests
.venv/bin/pytest -v
.venv/bin/python -m evals.citation_eval
```

- **Birim & Entegrasyon Testleri:** **26 / 26 geçti**
- **Kaynak Doğrulama & Halüsinasyon Kalkanı Eval Seti:** **18 / 18 (%100 Doğruluk / %100 Halüsinasyon Yakalama)**
- **Günlük Otomasyon:** [`.github/workflows/daily_digest.yml`](.github/workflows/daily_digest.yml) hafta içi her sabah **07:30 TR**'de çalışıp Slack, Discord veya Telegram'a özet gönderir.
- **Opsiyonel MCP Sunucusu:** `uv sync --extra mcp && .venv/bin/python -m reg_radar.mcp_server` ile Claude Desktop, Cursor veya Gemini CLI'a bağlanabilir.

---

## Yasal Uyarı

> RegRadar yalnızca otomatik mevzuat ön taraması ve kaynak yönlendirme amaçlı açık kaynaklı bir araçtır. Üretilen özetler, Yarar/Zarar sınıflandırmaları, madde farkları ve iç politika çakışma uyarıları **hukuki danışmanlık yerine geçmez**. Nihai kararlar için Resmî Gazete'deki resmî metni ve uzman hukuk görüşünü esas alınız.

---

👉 **English documentation:** [🇺🇸 README.md](README.md)
