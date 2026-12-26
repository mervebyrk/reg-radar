# MevzuatRadar — Geliştirme Yol Haritası & Yayın Planı

## Hafta 1: Veri Toplama, Ayrıştırma & Madde Diff Motoru
- [ ] Resmî Gazete günlük fihrist ve metin/PDF çekici (`resmi_gazete.py`).
- [ ] Madde bazlı ayrıştırıcı (`parser.py`) ve eski/yeni metin diff motoru (`article_diff.py`).
- [ ] Demo modu için 2–3 gerçek günden seçilmiş zengin örnek veri seti (`data/demo/`).

## Hafta 2: Sağlayıcı Katmanı (BYOK + Ollama) & Kaynak Kalkanı
- [ ] ProjeRadar tecrübesiyle OpenAI/Claude/Grok + **Ollama** sağlayıcı soyutlaması.
- [ ] Pydantic şemalı sektörel etki ajanı (`impact_agent.py`) ve alıntı doğrulayıcı (`guardrails.py`).
- [ ] İç politika çakışma kontrolü (`policy_gap.py`).

## Hafta 3: Arayüz, Otomasyon & Eval
- [ ] Streamlit arayüzü (Günlük Özet, Madde Diff Görüntüleyici, İç Politika Çakışma Kontrolü).
- [ ] `daily_digest.yml` GitHub Actions cron job + Slack/Telegram webhook örneği.
- [ ] `evals/citation_eval.py` ile kaynak doğrulama metriklerinin README'ye eklenmesi.

## LinkedIn & GitHub Yayın Kurgusu
- **Hikâye Açısı:** *"ProjeRadar'dan sonra bu kez Türkiye'deki mevzuat takibi için açık kaynak, kaynak doğrulamalı ve Ollama ile tamamen yerel (KVKK dostu) çalışabilen MevzuatRadar'ı geliştirdim."*
- **Görsel Kanca:** Kırmızı/yeşil **Madde Diff'i** + yanında 3 maddelik kaynak atıflı aksiyon özeti ekran görüntüsü / 20 sn demo videosu.
- **Yorum Sorusu:** *"Kurum içinde hukuki veya hassas dokümanları AI ile analiz ederken bulut API'leri yerine yerel modelleri (Ollama/vLLM) tercih ediyor musunuz, en büyük engel ne oluyor?"*
