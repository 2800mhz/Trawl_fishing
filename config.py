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
GUNLUK_TOKEN_LIMIT = 2_000_000  # input token
VLM_CACHE_SAAT = 24  # aynı username / içerik için cache süresi

# Instagram oran sınırları (hardcoded sleep kullanılmaz)
LIKER_SLEEP = (45, 90)
PROFIL_SLEEP = (20, 45)
POST_SLEEP = (5, 10)
NETWORK_SLEEP = (3, 6)
IG_MIN_ARALIK_SN = 3.0
SESSION_DOGRULAMA_ARALIK_DK = 30
SESSION_BASARISIZ_COOLDOWN_SN = 60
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
    "Gelir, maaş, siyaset, parti, seçim, mezhep/cemaat, etnik köken, cinsellik/cinsel yönelim, "
    "sağlık/hastalık, suç/sabıka veya servet tahmini yapma. Reşit olmayan olabilecek kişiler için "
    "yaş/kimlik çıkarımı yapma; kanıt yoksa belirsiz de."
)
ZORUNLU_SEMA_EKI = (
    "ZORUNLU ŞEMA ALANLARI (kullanıcı promptundan bağımsızdır, atlanamaz): "
    "Yanıt yalnızca geçerli bir JSON nesnesi olsun. Hesap tipi alanı içeren her yanıtta "
    "`hesap_tipi_guven` alanı 0.0-1.0 arasında sayı olarak bulunmalıdır. "
    "`hesap_tipi` şu değerlerden biri olmalıdır: gercek_kisi, isletme_marka, tema_sayfasi, "
    "bot_supheli, bos_profil, belirsiz. `cinsiyet` alanı kadin, erkek veya belirsiz; `yas_araligi` alanı "
    "18-24, 25-30, 31-40, 40+ veya belirsiz olmalıdır. Bilgi yoksa alanı belirsiz veya 0.0 yap; uydurma."
)

# Derin VLM
DERIN_POST_SAYISI = 6
TEMEL_POST_SAYISI = 12

# Pass 3 girdisi üst sınırı (karakter); aşılırsa düşük öncelikli alanlar küçültülür.
PASS3_GIRDI_LIMIT = 6500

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
