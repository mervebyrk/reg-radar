# MevzuatRadar — Proje Şartnamesi (Spec)

## 1. Proje Özeti
**MevzuatRadar**, Türkiye'deki Resmî Gazete (ve seçili düzenleyici kurum) değişikliklerini günlük olarak tarayan; seçilen sektöre (fintek, e-ticaret, SaaS, sağlık vb.) göre **kaynak doğrulamalı etki özetleri**, **GitHub tarzı madde diff'leri** ve **iç politika çakışma kontrolleri** üreten açık kaynak, BYOK + yerel model (Ollama) destekli bir AI takip ajanıdır.

## 2. Çözdüğü Problem
- Şirketler ve uyum (compliance) ekipleri her sabah Resmî Gazete ve kurum duyurularını taramak zorunda kalır; değişiklikler çoğu zaman *"X yönetmeliğinin 5. maddesindeki ibare değiştirilmiştir"* şeklinde bağlamsız gelir.
- Mevcut çözümler (Regvion, Regulfy, QRegu) büyük kurumlara yönelik kapalı kaynak, ücretli SaaS ürünleridir.
- Hem veri gizliliği (KVKK) nedeniyle **yerel modelle (Ollama)** çalışabilen hem de şeffaf kaynak doğrulamalı açık kaynak bir ajan mimarisi pazarda boşluk oluşturmaktadır.

## 3. Rakip Analizi & Konumlandırma
| Rakip | Konumlandırma | Boşluk / Farkımız |
| :--- | :--- | :--- |
| **Regvion (Ekolsoft)** | Finans odaklı kurumsal AI RegTech | Kapalı kaynak kurumsal yazılım; açık kaynak geliştirici/KOBİ alternatifi yok. |
| **Regulfy** | 50+ kaynaklı SaaS mevzuat takibi | Ücretli kapalı SaaS; BYOK / Ollama yerel çalıştırma ve şeffaf RAG yok. |
| **QRegu** | Finans & uluslararası uyum takibi | Büyük kurumsal B2B odaklı. |
| **Mevzuat.gov.tr / Lexpera** | Resmî arşiv & hukuk veritabanı | Proaktif sektörel ajan özeti, madde diff'i ve iç politika çakışma kontrolü sunmuyor. |

## 4. MVP Kapsamı (v0.1.0)
1. **Günlük Resmî Gazete Toplayıcı:** Tarihe göre günlük başlıkları ve ilgili yönetmelik/tebliğ metinlerini çekip yapılandırılmış JSON/Markdown'a dönüştürme.
2. **Sektörel Filtreleme & Etki Analizi:** Kullanıcının seçtiği sektör profiline göre *"Bizi etkileyenler / Aksiyon maddeleri / Son tarihler"* özeti.
3. **GitHub Tarzı Madde Diff'i:** Değişiklik yapılan maddenin eski metni ile yeni metnini yan yana kırmızı/yeşil fark (diff) + sadeleştirilmiş Türkçe özet olarak gösterme.
4. **Sıkı Kaynak Doğrulama (Halüsinasyon Kalkanı):** Her aksiyon maddesinde zorunlu `Resmî Gazete Sayı / Tarih / Madde` atfı; kaynakta karşılığı olmayan sorularda açıkça bilgi olmadığını belirten *abstention* kuralı.
5. **İç Politika Çakışma Kontrolü (Policy Gap Check):** Kullanıcının yüklediği örnek Markdown/PDF dokümanda (ör. KVKK Aydınlatma Metni veya Mesafeli Satış Sözleşmesi) yeni düzenlemeyle çelişebilecek paragrafların işaretlenmesi.
6. **BYOK + Ollama + Demo Modu:**
   - API anahtarsız **hazır örnek günlük rapor demo modu** (ProjeRadar'daki başarılı deneyim).
   - Canlı modda **OpenAI / Claude / Grok (BYOK)** veya **Ollama (tamamen yerel / KVKK dostu)**.
7. **Sıfır Sunucu Maliyetli Otomasyon:** GitHub Actions cron job (her sabah 07:30 TR) + isteğe bağlı Slack/Discord/Telegram webhook bildirimi.

## 5. Başarı Kriterleri
- API anahtarı olmadan 10 saniyede incelenebilen canlı demo arayüzü.
- Madde diff'i ve kaynak atfı doğruluğunu ölçen otomatik eval test seti (ör. 15–20 gerçek değişiklik maddesi).
- ProjeRadar ile uyumlu temiz kullanıcı deneyimi ve dokümantasyon.
