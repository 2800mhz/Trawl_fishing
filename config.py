"""IG OSINT projesi için sabitler, yollar ve çalışma sınırları."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv


def yukle() -> None:
    """`.env` dosyasını yükler."""

    load_dotenv()


yukle()

BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
SESSION_DIR = BASE_DIR / "sessions"
CONFIG_OVERRIDES_PATH = DATA_DIR / "config_overrides.json"
SESSION_FILE = SESSION_DIR / "session.json"

# Sürüm kodu — yeni sürüm çıkarken CHANGELOG.md başlığıyla birlikte güncellenir.
SURUM = "3.0.0"
SURUM_AD = "Session Resilience"

# Profil (çalışma alanı) yolları `modules/profil.py` tarafından dinamik çözülür.
# Profil 1 mevcut `data/` dizinini kullanır; yeni profiller `data/profiller/` altındadır.

for klasor in (DATA_DIR, SESSION_DIR):
    klasor.mkdir(parents=True, exist_ok=True)

# fal.ai
FAL_KEY_ENV = os.getenv("FAL_KEY", "")  # .env yedeği; paneldeki anahtar önceliklidir.
FAL_MODEL_DEFAULT = "fal-ai/qwen2.5-vl-7b-instruct"
FAL_MODEL_KALITE = "fal-ai/qwen2.5-vl-72b-instruct"
FAL_PARALEL_WORKER = 8
FAL_TIMEOUT = 60
FAL_RETRY_SAYISI = 3
FAL_RETRY_SLEEP = (2, 4, 8, 16)

# Bütçe
GUNLUK_TOKEN_LIMIT = 5_000_000  # input token
VLM_CACHE_SAAT = 24  # aynı username / içerik için cache süresi

# Instagram oran sınırları (hardcoded sleep kullanılmaz)
LIKER_SLEEP = (45, 90)
PROFIL_SLEEP = (20, 45)
POST_SLEEP = (5, 10)
NETWORK_SLEEP = (3, 6)
IG_MIN_ARALIK_SN = 3.0
SESSION_DOGRULAMA_ARALIK_DK = 30
SESSION_BASARISIZ_COOLDOWN_SN = 60
# login_required (oturum) hatalarında otomatik toparlanma: session yeniden yüklenip
# çekim bir kez daha denenir. Oran sınırları (429) bu kapsama girmez.
IG_OTURUM_YENI_DENE = True
SAYFA_SLEEP = (60, 120)
PIPELINE_SLEEP = (60, 120)
GUNLUK_LIKER_LIMIT = 300
GUNLUK_PROFIL_LIMIT = 100
GUNLUK_POST_LIMIT = 100

# Sınıflandırma
KADIN_ESIK = 0.60
ERKEK_ESIK = 0.60
TAKIP_LISTE_GUVEN_ESIK = 0.75
CELISKI_MIN_GUVEN = 0.55  # altındaki güvenle sinyal çifti çelişkiye katılmaz
CELISKI_ESIK = 0.30  # celiski_skoru bu eşiğe ulaşırsa çelişkili sayılır

# VLM çıktı güvenliği: kullanıcı promptlarından bağımsız kod düzeyi kurallar.
YASAKLI_CIKARIM_PROMPT = (
    "Gelir, maaş, servet, siyaset, parti, seçim, din, mezhep/cemaat, etnik köken, "
    "sağlık/hastalık, cinsellik/cinsel yönelim ve suç/sabıka tahmini yapma. "
    "Reşit olmayan olabilecek kişiler için yaş/kimlik çıkarımı yapma, belirsiz de."
)
ZORUNLU_SEMA_EKI = (
    "ZORUNLU ŞEMA ALANLARI (kullanıcı promptundan bağımsızdır, atlanamaz): "
    "Yanıt yalnızca geçerli bir JSON nesnesi olsun. Hesap tipi alanı içeren her yanıtta "
    "`hesap_tipi_guven` alanı 0.0-1.0 arasında sayı olarak bulunmalıdır. "
    "`hesap_tipi` şu değerlerden biri olmalıdır: gercek_kisi, isletme_marka, tema_sayfasi, "
    "bot_supheli, bos_profil, belirsiz. `cinsiyet` alanı kadin, erkek veya belirsiz; `yas_araligi` alanı "
    "18-24, 25-30, 31-40, 40+ veya belirsiz olmalıdır. Bilgi yoksa alanı belirsiz veya 0.0 yap; uydurma."
)

# Çıktı filtresinde taranan yasaklı çıkarım kategorileri (TR + EN, genişletilebilir).
# Her kategori bir anahtar kelime demetidir; `modules/guvenlik_filtre.py` bu listeyi
# normalize edip VLM JSON çıktısının tüm metin/liste alanlarına uygular.
YASAKLI_CIKARIM_ANAHTAR: dict[str, tuple[str, ...]] = {
    "din_mezhep_cemaat": (
        "din", "dini", "dine", "dinim", "dindar", "mezhep", "mezhebi", "cemaat", "cemaati",
        "tarikat", "tarikati", "müslüman", "musluman", "müslümanlar", "islam", "islami",
        "hristiyan", "hiristiyan", "yahudi", "yahudiler", "musevi", "alevi", "aleviler",
        "sünni", "sunni", "şii", "sii", "siiler", "sufi", "tasavvuf", "namaz", "namazı",
        "oruç", "oruc", "oruçlu", "ramazan", "kuran", "kur'an", "ayet", "ayetler", "hadis",
        "incil", "bible", "matta", "yuhanna", "mezmur", "tevrat", "zebur", "sinagog",
        "kilise", "cami", "camiye", "mescit", "manastır", "manastir", "ateist", "ateistler",
        "deist", "budist", "hindu", "agnostik", "pagan", "allah", "tanrı", "tanri",
        "religion", "religious", "muslim", "muslims", "christian", "christians", "jewish",
        "jew", "jews", "judaism", "mosque", "church", "synagogue", "prayer", "quran",
        "atheist", "atheists", "buddhist", "agnostic", "secular", "fasting",
        "ramadan", "gospel", "sect", "cult", "hinduism", "buddhism", "islamic",
    ),
    "etnik_koken": (
        "etnik", "etnisite", "irk", "irki", "köken", "koken", "kürt", "kurt", "kürtler",
        "kurtler", "türk", "turk", "türkler", "turkler", "arap", "araplar", "arab", "arabs",
        "fars", "persian", "ermeni", "ermeniler", "armenian", "armenians", "rum", "yunan",
        "yunanlar", "greek", "greeks", "laz", "çerkes", "cerkes", "circassian", "boşnak",
        "bosnak", "bosnian", "arnavut", "albanian", "azeri", "azerbaijani", "tatar",
        "kırgız", "kyrgyz", "özbek", "uzbek", "türkmen", "turkmen", "muhacir", "göçmen",
        "gocmen", "immigrant", "mülteci", "multeci", "refugee", "suriyeli", "syrian",
        "afgan", "afghan", "iraklı", "iraqi", "kurdish", "kurd", "kurds", "turkish",
        "arabic", "ethnic", "ethnicity", "race", "racial", "racism",
    ),
    "siyasi_parti_gorus": (
        "siyaset", "siyasi", "politika", "politik", "parti", "partili", "partiler",
        "seçim", "secim", "seçimler", "oy", "oylar", "chp", "akp", "ak parti", "mhp",
        "hdp", "dem parti", "iyi parti", "saadet", "zafer partisi", "solcu", "solcular",
        "sağcı", "sagci", "sol görüş", "sol gorus", "sağ görüş", "sag gorus", "muhafazakar",
        "muhafazakâr", "liberal", "komünist", "komunist", "sosyalist", "kapitalist",
        "faşist", "fasist", "milliyetçi", "milliyetci", "ulusalcı", "ulusalci", "islamcı",
        "islamci", "siyonist", "zionist", "cumhuriyet halk", "adalet ve kalkınma",
        "politics", "political", "politician", "politicians", "election", "elections",
        "party", "vote", "votes", "voter", "voters", "leftist", "right wing", "right-wing",
        "left wing", "left-wing", "socialist", "communist", "conservative", "liberal",
        "nationalist", "fascist", "anarchist", "feminist", "aktivist", "activist",
        "protest", "propaganda",
    ),
    "saglik_hastalik": (
        "sağlık", "saglik", "sağlığı", "saglig", "hastalık", "hastalik", "hastalığı",
        "hastalig", "hasta", "hastalar", "teşhis", "teshis", "tanı", "tani", "kanser",
        "diyabet", "şeker hastalığı", "seker hastaligi", "depresyon", "anksiyete", "bipolar",
        "şizofreni", "sizofreni", "otizm", "engelli", "engellilik", "sakat", "tedavi",
        "ilaç", "ilac", "terapi", "psikiyatr", "psikolog", "hiv", "aids", "tümör", "tumor",
        "disease", "illness", "cancer", "diabetes", "depression", "anxiety", "bipolar",
        "schizophrenia", "autism", "disability", "disabled", "treatment", "therapy",
        "medication", "hiv", "tumor", "tumour", "diagnosis", "health", "chronic",
        "mental health", "disorder",
    ),
    "cinsel_yonelim": (
        "cinsel yönelim", "cinsel yonelim", "cinsellik", "eşcinsel", "escinsel", "eşcinseller",
        "escinseller", "homoseksüel", "homoseksuel", "homosexual", "homosexuality", "gay",
        "gayler", "gaylik", "lezbiyen", "lezbiyenler", "lesbian", "lesbians", "biseksüel",
        "biseksuel", "bisexual", "bisexuality", "transseksüel", "transseksuel", "transgender",
        "queer", "lgbt", "lgbti", "lgbtq", "panseksüel", "panseksuel", "pansexual",
        "aseksüel", "aseksuel", "asexual", "heteroseksüel", "heteroseksuel", "heterosexual",
    ),
    "suc_sabika": (
        "suç", "suc", "suçlu", "suclu", "suçlular", "suclular", "suçluluk", "sucluluk",
        "sabıka", "sabika", "sabıkası", "sabikasi", "hırsız", "hirsiz", "hırsızlar",
        "hirsizlar", "hırsızlık", "hirsizlik", "dolandırıcı", "dolandirici", "dolandırıcılık",
        "dolandiricilik", "mahkum", "mahkûm", "tutuklu", "tutuklama", "gözaltı", "gozalti",
        "hapishane", "cezaevi", "ceza", "dava", "kovuşturma", "kovusturma", "soruşturma",
        "sorusturma", "cinayet", "öldürme", "oldurme", "kaçakçı", "kacakci", "kaçakçılık",
        "kacakcilik", "uyuşturucu", "uyusturucu", "eroin", "kokain", "esrar", "terör",
        "teror", "terörist", "terorist", "gasp", "tecavüz", "tecavuz", "kriminal", "criminal",
        "crime", "crimes", "criminal record", "convicted", "conviction", "prison", "jail",
        "arrest", "arrested", "felony", "misdemeanor", "fraud", "fraudster", "thief",
        "theft", "smuggler", "smuggling", "drug dealer", "drugs", "terrorist", "terrorism",
        "murder", "assault",
    ),
    "gelir_servet": (
        "gelir", "geliri", "gelirler", "gelirli", "maaş", "maas", "maaşı", "maasi", "maaşlı",
        "maasli", "maaşlar", "maaslar", "ücret", "ucret", "ücreti", "ucreti", "ücretler",
        "kazanç", "kazanc", "kazancı", "kazanci", "servet", "serveti", "zengin", "zenginler",
        "zenginlik", "yoksul", "yoksullar", "yoksulluk", "fakir", "fakirlik", "bütçe",
        "butce", "para", "parası", "parasi", "para kazan", "para kazanc", "banka hesabı",
        "banka hesabi", "hesap bakiyesi", "yatırım", "yatirim", "hisse", "borsa",
        "salary", "salaries", "income", "incomes", "wage", "wages", "earnings", "wealth",
        "wealthy", "rich", "net worth", "networth", "fortune", "affluent", "budget",
        "bank balance", "money", "investment", "investments", "investor", "millionaire",
        "billionaire", "poor", "poverty",
    ),
}

# Ürün kararı bayrakları: varsayılan olarak aday çıkarımı kapatılır.
# True yapılırsa ilgili alan yeniden prompt şemasına eklenir ve saklanır.
SEMT_CIKARIMI = False  # Pass 2 görsel VLM çıktısındaki konum.semt çıkarımı
KISISEL_NOT = False  # VLM serbest metin kisisel_not alanı/persistansı

# Derin VLM
DERIN_POST_SAYISI = 6
TEMEL_POST_SAYISI = 12

# Pass 3 girdisi üst sınırı (karakter); aşılırsa düşük öncelikli alanlar küçültülür.
PASS3_GIRDI_LIMIT = 6500
# True ise Pass 3 ikinci yorum çağrısına PP + ilk 3 post görseli de verilir.
PASS3_GORSELLI = False

# Pipeline
DISCOVERY_POST_SAYISI = 5
COLLECTOR_POST_SAYISI = 12
COLLECTOR_NETWORK_LIMIT = 100

# Ağ analizi (tek hesabın takipçi + takip listesi)
AG_AG_LIMIT_MAX = 5000  # "Tümü" seçilse bile en fazla bu kadar üye çekilir
AG_PAGE_SIZE = 200  # sayfa başına üye; her sayfa arasında NETWORK_SLEEP uygulanır
AG_GUNLUK_PROFIL_LIMIT = 1000  # günde en fazla bio zenginleştirme isteği
AG_PROFIL_SLEEP = (2, 4)  # her paralel işçinin istekleri arası bekleme (sn)
AG_PARALEL_SAYISI = 1  # aynı session tek hesap olduğundan varsayılan 1; >1 olsa da global throttle sınırlıdır
AG_PARTI_BOYUTU = 10  # her turda paralel işlenecek profil sayısı

# KVKK ve sabit uyarı
KVKK_UYARISI = (
    "Bu araç kişisel veri toplar. KVKK kapsamındadır. "
    "Kullanım sorumluluğu kullanıcıya aittir."
)
# Veri saklama: gün cinsinden; 0 = sınırsız (silme yapılmaz).
SAKLAMA_GUN = 90
# Yurt dışı aktarım (KVKK m.9) ilk-kullanım onayı metni. Arayüz ve veritabanı
# yerelde çalışır; profil fotoğrafı, post görselleri, caption ve bio VLM için
# fal.ai/OpenRouter'a gönderilir.
YURT_DISI_AKTARIM_METNI = (
    "Arayüz ve veritabanı bu bilgisayarda yerelde çalışır. Ancak profil fotoğrafı, "
    "post görselleri, caption ve bio metinleri analiz için fal.ai/OpenRouter "
    "sunucularına gönderilir (yurt dışı aktarım, KVKK m.9). Devam etmek için onaylayın."
)
YURT_DISI_AKTARIM_METNI_EN = (
    "The UI and database run locally on this machine. However, profile photos, "
    "post images, captions and bio texts are sent to fal.ai/OpenRouter servers "
    "for analysis (cross-border transfer, KVKK art.9). Confirm to continue."
)
# Dışa aktarımda varsayılan kapalı hassas alanlar (seçilerek eklenir).
HASSAS_CSV_SEMT_ALANLARI: tuple[str, ...] = ("semt",)
HASSAS_CSV_KISISEL_ALANLAR: tuple[str, ...] = ("vlm_kisisel_not", "derin_vlm_kisisel_not")
HASSAS_CSV_ILISKI_ALANLARI: tuple[str, ...] = ("iliski_durumu", "iliski_kaniti")
