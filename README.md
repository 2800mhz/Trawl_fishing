# Trawl Fishing

**Trawl Fishing**, akademisyenler, araştırmacılar, niş içerik üreticileri (influencer/creator), teknoloji toplulukları veya özel hedef kitleleri **etik sınırlar ve şeffaf kanıt zinciri** içinde keşfetmek ve analiz etmek için geliştirilmiş, lokal, tek kullanıcılık bir **Türkçe OSINT ve Profil İstihbarat Paneli**dir.

> **Etik & KVKK İlkesi:** Bu araç yalnızca açık kaynaklı verileri (OSINT) analiz eder, otomatik takip veya spam işlemi yapmaz. Kişisel veri toplama ve işleme faaliyetleri KVKK/GDPR kapsamındadır; kullanım sorumluluğu tamamen kullanıcıya aittir. Gelir, siyasi görüş, mezhep, köken, sağlık, cinsellik veya suç tahmini kesinlikle yapılmaz.

---

## Sistem Nasıl Çalışır?

1. **Promptlanabilir Hedef Persona & Güven Skalası (`2_VLM_Ayarlari.py`)**
   - Sabit/tek tip skorlama yerine sistemin neyi arayacağını ve güven/gerçeklik skorunu neye göre puanlayacağını doğrudan arayüzden promptlayabilirsiniz.
   - Hazır şablonlar: **Genel Etik Analiz**, **Akademisyen & Araştırmacı**, **İçerik Üreticisi / Influencer**, **Teknoloji & Girişimci** veya **Özel Serbest Prompt**.

2. **Keşif ve Veri Toplama (`3_Tarama.py`, `modules/discovery.py`, `modules/collector.py`)**
   - Belirlenen hedef sayfaların son paylaşımlarından etkileşimde bulunan profiller Instagram oran sınırlarına (`LIKER_SLEEP`, `PROFIL_SLEEP`, günlük limitler) uyularak tek thread ile toplanır.

3. **Kapsamlı Bio Ayrıştırma & Kalibreli Sınıflandırma (`modules/bio_parser.py`, `modules/bio_intel.py`, `modules/vlm_analyzer.py`)**
   - **Bio Varlık Çıkarımı**: Üniversite/bölüm kısaltmaları (İTÜ, ODTÜ, BOUN, DEÜ, CENG vb.), şehir/semt/plaka çıkarımları, `@mention` bağlamları (partner, yedek hesap, iş/proje), dini/felsefi referanslar, kitap/film/şarkı alıntıları ve harici platform linkleri (Linktree, GitHub, Spotify, LinkedIn vb.) ayrıştırılır.
   - **Kalibreli İnsan Sınıflandırması**: VLM çıktısı (`pp_tipi`, `hesap_tipi`: `gercek_kisi`, `isletme_marka`, `tema_sayfasi`, `bot_supheli`) isim ve hesap metrikleriyle çapraz kontrol edilerek gerçekçi bir `gerceklik_skoru` ve `siniflandirma_gerekcesi` üretilir.

4. **Doğal Dille Kriterle Ayır & Ayıkla (`4_Siniflandirma.py`)**
   - *"Akademisyen veya yüksek lisans/doktora öğrencisi olan gerçek profilleri ayıkla"* gibi doğal dilde kurallar yazarak profilleri **0-token yerel kurallarla** veya **adım adım düşünen LLM** ile `UYGUN` / `ELENDI` / `BELIRSIZ` şeklinde ayıklayıp CSV olarak dışa aktarabilirsiniz.

5. **Canlı Web Araştırması & Kapsamlı İstihbarat Raporu (`7_Profil_Detay.py`)**
   - Bilinmeyen kısaltmalar, ayet/alıntı/replik kaynakları ve Linktree alt linkleri DuckDuckGo + scraper ile (lokal cache'li) araştırılır; tüm bulgular 7 bölümlü kanıta dayalı bir raporda birleştirilir.

---

## Kurulum

```bash
python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# Linux / macOS
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env   # PowerShell: Copy-Item .env.example .env
```

`.env` dosyasına `FAL_KEY` ekleyebilir veya doğrudan paneldeki **VLM Ayarları** sayfasından kaydedebilirsiniz.

```bash
streamlit run app.py
```

---

## Mimari Özet

- `app.py` — Ana sayfa, sistem akışı ve özet metrikler.
- `db.py` — WAL modunda SQLite (`data/app.db`) ve idempotent şema migrasyonu.
- `modules/ui.py` — Brutalist gri-mavi arayüz ve Plotly teması.
- `modules/bio_parser.py` — Okul, bölüm, şehir/semt, ilişki sinyali, `@mention`, alıntı ve link çıkarımı.
- `modules/bio_intel.py` — DuckDuckGo web araştırması, Linktree analizi ve güven/gerçeklik kalibrasyonu.
- `modules/vlm_analyzer.py` — fal.ai / OpenRouter VLM çağrıları, token bütçe takibi, persona/güven promptlama, kriter ayıklama ve rapor sentezi.
- `modules/cross_signal.py` & `modules/analyzer.py` — Hashtag/emoji/saat/dil analizi ve KMeans segmentasyonu.
- `pages/` — `1_Ayarlar.py` .. `8_Analiz.py` Streamlit çok sayfalı arayüzü.
