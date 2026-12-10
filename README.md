# Trawl Fishing

**Trawl Fishing**, açık kaynaklı (OSINT) sosyal medya verilerinden **doğru hedef kitleyi keşfetmek, ayıklamak ve anlamlandırmak** için geliştirilmiş, lokal ve promptlanabilir bir **Türkçe Profil İstihbarat Paneli**dir.

İster bir topluluk yöneticisi, ister marka/ajans, ister araştırmacı ya da ürün geliştirici olun; aradığınız kitleyi (niş içerik üreticileri, sektör profesyonelleri, akademisyenler, teknoloji toplulukları, belirli şehir/üniversite çevreleri vb.) kendi belirlediğiniz kurallara ve güven skalasına göre bulup analiz etmenizi sağlar.

> **Etik & KVKK Çerçevesi:** Araç yalnızca kamuya açık profil sinyallerini inceler; otomatik takip, mesaj veya spam işlemi yapmaz. Kişisel veri işleme süreçleri KVKK/GDPR kapsamındadır ve kullanım sorumluluğu kullanıcıya aittir. Gelir, siyasi görüş, mezhep, köken, sağlık, cinsellik veya suç tahmini yapılmaz.

---

## Ne İşe Yarar?

Klasik araçlar profilleri "3 kelimelik yüzeysel ilgi alanı" ve rastgele güven puanlarıyla etiketler. **Trawl Fishing** ise her profili katmanlı biçimde okur:

1. **Hedef Kitleyi & Güven Skalasını Kendin Promptla**
   - Sistemin neye "uygun" ve "güvenilir" diyeceğini sabit kodlara mahkûm etmezsiniz.
   - Panelden hazır şablonlardan birini seçebilir veya kendi **Hedef Persona & Güven Skalası Promptu**nuzu yazabilirsiniz.

2. **Gerçek Kişi / Sayfa / Bot Ayrımı**
   - Profil fotoğrafı tipi (`pp_tipi`), isim tutarlılığı, bio sinyalleri ve takip/takipçi dengesi çapraz kontrol edilir.
   - Hesabın gerçek bir birey mi (`gercek_kisi`), işletme/marka mı (`isletme_marka`), tema/mizah sayfası mı (`tema_sayfasi`) yoksa bot/spam şüphesi mi (`bot_supheli`) olduğu kanıtlı gerekçesiyle ayrılır.

3. **Derin Bio Okuma & Varlık Çıkarımı**
   - Üniversite ve bölüm kısaltmalarını (`İTÜ`, `ODTÜ`, `DEÜ`, `CENG`, `EEE` vb.) tam adlarına çözer.
   - Şehir, ilçe/semt (`Bornova`, `Kadıköy`, `Çankaya` vb.), plaka ve kampüs üzerinden konum çıkarımı yapar.
   - Bio'daki `@mention` bağlamlarını (iş/proje, yedek hesap, arkadaş/partner), alıntı/replikleri, dini/kültürel ifadeleri ve harici platform linklerini (`Linktree`, `GitHub`, `LinkedIn`, `YouTube`, `Spotify` vb.) yakalar.

4. **Doğal Dille "Kriterle Ayır & Ayıkla"**
   - Karmaşık filtrelerle uğraşmak yerine Türkçe kriter yazarsınız *(ör. "İstanbul veya İzmir'deki yazılım/tasarım odaklı gerçek profilleri ayıkla")*.
   - Sistem **0-token yerel kurallarla** veya **adım adım düşünen LLM** ile profilleri `UYGUN` / `ELENDI` / `BELIRSIZ` olarak ayırır, gerekçesini yazar ve CSV olarak dışa aktarır.

5. **Canlı Web Araştırması & Kapsamlı Profil Raporu**
   - Profil detay sayfasında bilinmeyen kısaltmalar, alıntılar ve Linktree alt linkleri web üzerinden araştırılır; tüm sinyaller 7 bölümlü, kanıta dayalı bir raporda birleştirilir.

---

## Sistem Akışı

```text
Hedef Sayfalar (Discovery)
   │  └─ Son paylaşımlardan etkileşimdeki profiller (rate-limit uyumlu)
   ▼
Bio Varlık Çıkarımı + İsim/Hesap Sinyalleri
   │  └─ Okul, bölüm, şehir/semt, @mention, link, alıntı
   ▼
Promptlanabilir VLM/LLM Sınıflandırma & Kalibrasyon
   │  └─ Hesap tipi + kalibreli gerçeklik/güven skoru + gerekçe
   ▼
Kriterle Ayır & Ayıkla  ──►  UYGUN / ELENDI / BELIRSIZ + CSV
   │
   ▼
Web Araştırması & Kapsamlı Profil İstihbarat Raporu
```

---

## Kurulum

```bash
git clone https://github.com/2800mhz/Trawl_fishing.git
cd Trawl_fishing

python -m venv .venv
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# Linux / macOS
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env   # PowerShell: Copy-Item .env.example .env
```

`.env` dosyasına `FAL_KEY` ekleyebilir veya paneldeki **VLM Ayarları** sayfasından doğrudan girebilirsiniz.

```bash
streamlit run app.py
```

---

## Proje Yapısı

| Dosya / Klasör | Açıklama |
|---|---|
| `app.py` | Ana panel, özet metrikler ve sistem akışı |
| `db.py` | WAL modunda SQLite (`data/app.db`) ve otomatik şema migrasyonu |
| `modules/ui.py` | Brutalist gri-mavi arayüz ve Plotly tema yardımcıları |
| `modules/bio_parser.py` | Okul, bölüm, şehir/semt, `@mention`, alıntı, ilişki ve link ayrıştırıcı |
| `modules/bio_intel.py` | Web araştırması (DuckDuckGo), Linktree analizi ve güven kalibrasyonu |
| `modules/vlm_analyzer.py` | fal.ai / OpenRouter VLM çağrıları, token bütçesi, persona promptlama ve rapor sentezi |
| `modules/discovery.py` & `collector.py` | Instagram rate-limit uyumlu veri toplama |
| `modules/cross_signal.py` & `analyzer.py` | Hashtag, emoji, aktif saat, dil oranı ve KMeans segmentasyonu |
| `pages/1_Ayarlar.py` .. `8_Analiz.py` | Çok sayfalı Streamlit arayüzü |
