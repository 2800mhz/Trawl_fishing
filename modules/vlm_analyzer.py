"""fal.ai Vision Language Model analizi, cache, bütçe ve JSON doğrulama."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Literal

import requests
import yaml
from PIL import Image, ImageOps
from pydantic import BaseModel, Field, ValidationError, field_validator

import config
import db
from config import (
    CONFIG_OVERRIDES_PATH,
    DERIN_POST_SAYISI,
    FAL_KEY_ENV,
    FAL_MODEL_DEFAULT,
    FAL_MODEL_KALITE,
    FAL_PARALEL_WORKER,
    FAL_RETRY_SAYISI,
    FAL_RETRY_SLEEP,
    FAL_TIMEOUT,
    GUNLUK_TOKEN_LIMIT,
    YASAKLI_CIKARIM_PROMPT,
    ZORUNLU_SEMA_EKI,
)
from modules import bio_intel, bio_parser, guvenlik_filtre, ig_throttle, profil, quality

# ------------------------------ Varsayılan promptlar ------------------------------


def temel_system_sablonu() -> str:
    """Bayraklara göre Pass 1 temel sistem promptu (`KISISEL_NOT` kapalıyken `kisisel_not` yok)."""

    kisisel_kural = (
        "- `kisisel_not`: Profilin genel duruşu, iletişim tonu ve kanıt kalitesi hakkında analitik not.\n"
        if getattr(config, "KISISEL_NOT", False)
        else ""
    )
    kisisel_sema = ',\n  "kisisel_not": "..."' if getattr(config, "KISISEL_NOT", False) else ""
    return f"""Sen deneyimli bir açık kaynak istihbarat (OSINT) profil analistisin. Görevin, kullanıcının profil fotoğrafı, kullanıcı adı, görünen adı, hesap metrikleri ve bio metnini birlikte değerlendirerek GERÇEKÇİ bir insan sınıflandırması ve kapsamlı bio çıkarımı yapmaktır.

ZORUNLU KURALLAR:
- Yalnızca geçerli JSON döndür; açıklama, markdown veya kod bloğu ekleme.
- {YASAKLI_CIKARIM_PROMPT}
- ÖNCELİKLE hesabın gerçek bir birey mi yoksa işletme/marka, mizah/tema sayfası veya bot/sahte hesap mı olduğunu belirle (`hesap_tipi`). `hesap_tipi_guven` alanında bu karara duyduğun güveni 0.0-1.0 arasında ver.
- `pp_tipi` alanını dürüstçe seç: profil fotoğrafında net tek insan yüzü yoksa (`nesne_manzara`, `logo_metin`, `cizim_anime`, `bos_varsayilan`) cinsiyet ve yaş güvenini ASLA yüksek (0.80+) verme; kanıt yoksa `belirsiz` ve düşük güven (0.0 - 0.40) ver.
- `cinsiyet` yalnızca `kadin`, `erkek`, `belirsiz`.
- `yas_araligi` yalnızca `18-24`, `25-30`, `31-40`, `40+`, `belirsiz`.
- `siniflandirma_gerekcesi`: Kararı hangi somut görsel ve metinsel kanıtlara dayandırdığını 1-2 cümleyle açıkça yaz.
- `bio_analiz`: Bio'daki okul/bölüm kısaltmalarını, @mention ilişkilerini, film/kitap repliklerini ve harici linkleri derinlemesine yorumla (sadece 3 kelime yazma).
{kisisel_kural}- Tüm metinler Türkçe olsun.

JSON şeması:
{{
  "hesap_tipi": "gercek_kisi | isletme_marka | tema_sayfasi | bot_supheli | bos_profil | belirsiz",
  "hesap_tipi_guven": 0.0,
  "pp_tipi": "tek_kisi_yuz | grup | nesne_manzara | logo_metin | cizim_anime | bos_varsayilan | belirsiz",
  "gerceklik_skoru": 0.0,
  "cinsiyet": "kadin | erkek | belirsiz",
  "cinsiyet_guven": 0.0,
  "yas_araligi": "18-24 | 25-30 | 31-40 | 40+ | belirsiz",
  "yas_guven": 0.0,
  "siniflandirma_gerekcesi": "...",
  "ilgi_alanlari": ["..."],
  "hayat_tarzi": ["..."],
  "meslek_ipuclari": ["..."],
  "bio_analiz": "..."{kisisel_sema}
}}"""


def derin_system_sablonu() -> str:
    """Bayraklara göre derin sistem promptu (`KISISEL_NOT` kapalıyken `kisisel_not` yok)."""

    kisisel_sema = ',\n  "kisisel_not": "..."' if getattr(config, "KISISEL_NOT", False) else ""
    return f"""Sen derin sosyal medya profil analistisin. Profil fotoğrafı, bio, kullanıcı adı, görünen ad, son paylaşım görselleri ve caption'larını inceliyorsun. Görevin tekrar eden ilgi alanlarını, mekan tiplerini, marka ipuçlarını ve kişisel konumlandırmayı çıkarmak.

ZORUNLU KURALLAR:
- Yalnızca geçerli JSON döndür; markdown veya açıklama ekleme.
- {YASAKLI_CIKARIM_PROMPT}
- Kanıt zayıfsa boş liste veya kısa belirsizlik notu kullan.
- Marka ipuçları yalnızca görsel/caption içinde açıkça görünen veya yazılan markalar, logolar, ürünler, mekanlar olsun; uydurma.
- Mekan tipleri kısa Türkçe etiketler olsun: kafe, restoran, plaj, dağ, şehir, ev, stüdyo, konser, spor salonu, alışveriş, seyahat, okul, ofis gibi.
- İlgi alanları Türkçe olsun.

JSON şeması:
{{
  "ilgi_alanlari": ["..."],
  "mekan_tipleri": ["..."],
  "marka_ipuclari": ["..."]{kisisel_sema}
}}"""


VARSAYILAN_PROMPTLAR = {
    "temel_system": temel_system_sablonu(),
    "temel_user": """Profili kanıtlara dayalı değerlendir. Kanıt zayıfsa tahmin uydurma, düşük güven ver.

Görünen ad: {full_name}
Kullanıcı adı: {username}
Hesap metrikleri: {hesap_meta}
Bio: {bio}
Ayrıştırılmış bio varlıkları: {bio_varliklar}""",
    "derin_system": derin_system_sablonu(),
    "derin_user": """Son paylaşımlar ve profil kanıtlarını birleştirerek derin profil çıkar. Uydurma.

Görünen ad: {full_name}
Kullanıcı adı: {username}
Bio: {bio}

Caption'lar:
{captions}""",
}


YAS_ARALIGI_SECENEKLERI: tuple[str, ...] = ("18-24", "25-30", "31-40", "40+", "belirsiz")


def _yas_araligi_duzelt(deger: Any) -> Any:
    """Modelin serbest yaş aralığını şemadaki en yakın kovaya oturtur."""

    if not isinstance(deger, str):
        return deger
    metin = deger.strip().lower().replace("–", "-").replace("—", "-").replace(" ", "")
    if metin in YAS_ARALIGI_SECENEKLERI:
        return metin
    if metin.endswith("+"):
        try:
            alt = int(metin[:-1])
        except ValueError:
            return "belirsiz"
        if alt >= 40:
            return "40+"
        if alt >= 31:
            return "31-40"
        if alt >= 25:
            return "25-30"
        return "18-24"
    eslesme = re.fullmatch(r"(\d{1,2})-(\d{1,2})", metin)
    if not eslesme:
        return "belirsiz"
    alt, ust = sorted((int(eslesme.group(1)), int(eslesme.group(2))))
    if alt >= 40:
        return "40+"
    kovalar = (("18-24", 18, 24), ("25-30", 25, 30), ("31-40", 31, 40))
    en_iyi = max(kovalar, key=lambda k: max(0, min(ust, k[2]) - max(alt, k[1]) + 1))
    kesisim = max(0, min(ust, en_iyi[2]) - max(alt, en_iyi[1]) + 1)
    return en_iyi[0] if kesisim else "belirsiz"


class VLMOutput(BaseModel):
    """Temel VLM çıktısı."""

    hesap_tipi: Literal[
        "gercek_kisi", "isletme_marka", "tema_sayfasi", "bot_supheli", "bos_profil", "belirsiz"
    ] = "belirsiz"
    hesap_tipi_guven: float = Field(default=0.0, ge=0, le=1)
    pp_tipi: Literal["tek_kisi_yuz", "grup", "nesne_manzara", "logo_metin", "cizim_anime", "bos_varsayilan", "belirsiz"] = "belirsiz"
    gerceklik_skoru: float = Field(default=0.5, ge=0, le=1)
    cinsiyet: Literal["kadin", "erkek", "belirsiz"]
    cinsiyet_guven: float = Field(ge=0, le=1)
    yas_araligi: Literal["18-24", "25-30", "31-40", "40+", "belirsiz"]
    yas_guven: float = Field(ge=0, le=1)
    siniflandirma_gerekcesi: str = ""
    ilgi_alanlari: list[str] = Field(default_factory=list)
    hayat_tarzi: list[str] = Field(default_factory=list)
    meslek_ipuclari: list[str] = Field(default_factory=list)
    bio_analiz: str = ""
    kisisel_not: str = ""

    @field_validator("yas_araligi", mode="before")
    @classmethod
    def _yas_araligi_uyarla(cls, deger: Any) -> Any:
        return _yas_araligi_duzelt(deger)

    @field_validator("cinsiyet", mode="before")
    @classmethod
    def _cinsiyet_uyarla(cls, deger: Any) -> Any:
        if not isinstance(deger, str):
            return deger
        metin = deger.strip().lower().replace("ı", "i").replace("İ", "i")
        esleme = {"female": "kadin", "woman": "kadin", "male": "erkek", "man": "erkek", "unknown": "belirsiz"}
        return esleme.get(metin, metin)


class VLMDerinOutput(BaseModel):
    """Derin VLM çıktısı."""

    ilgi_alanlari: list[str] = Field(default_factory=list)
    mekan_tipleri: list[str] = Field(default_factory=list)
    marka_ipuclari: list[str] = Field(default_factory=list)
    kisisel_not: str = ""


class BudgetExceededError(RuntimeError):
    """Günlük token bütçesi aşıldığında fırlatılır."""


class VLMParseError(ValueError):
    """VLM JSON çıktısı doğrulanamadı."""


# Fal.ai OpenRouter [Vision] köprüsü: Fal endpoint + OpenRouter model adı.
OPENROUTER_VISION_ENDPOINT = "openrouter/router/vision"
OPENROUTER_MODEL_AYRAC = "::"
OPENROUTER_MODELLER = [
    # Gemma
    "google/gemma-4-26b-a4b-it",
    "google/gemma-4-31b-it",
    "google/gemma-4-26b-a4b-it:free",
    "google/gemma-4-31b-it:free",
    "google/gemma-4-26b-a4b-it:tee",
    "google/gemma-4-31b-it:tee",
    "google/gemma-3-27b-it",
    "google/gemma-3-12b-it",
    "google/gemma-3-4b-it",
    # Qwen + diğer görüntü modelleri
    "qwen/qwen2.5-vl-72b-instruct",
    "qwen/qwen3-vl-8b-instruct",
    "qwen/qwen3-vl-30b-a3b-instruct",
    "qwen/qwen3-vl-235b-a22b-instruct",
    "mistralai/pixtral-large-2502",
    "openai/gpt-4o",
    "openai/gpt-4o-mini",
    "google/gemini-2.5-flash-lite",
    "anthropic/claude-sonnet-4.5",
]

_BUDGET_LOCK = threading.Lock()

PERSONA_SABLONLARI: dict[str, dict[str, str]] = {
    "genel_arastirma": {
        "etiket": "Genel Etik Profil & Gerçeklik Analizi",
        "prompt": (
            "Hesabın gerçek bir birey mi yoksa işletme/tema/bot mu olduğunu objektif kanıtlarla değerlendir. "
            "Profil fotoğrafı net tek insan yüzüyse ve isim/bio tutarlıysa gerçeklik skorunu yüksek (0.75+) tut; "
            "logo, manzara, anonim çizim veya spam sinyali varsa güveni düşür."
        ),
    },
    "akademisyen": {
        "etiket": "Akademisyen & Araştırmacı Keşfi",
        "prompt": (
            "Profilin akademisyen, araştırmacı, öğretim üyesi veya lisansüstü (YL/PhD) araştırmacısı olup olmadığını değerlendir. "
            "Üniversite/fakülte/lab kısaltmaları, Dr./Prof./Doç./PhD unvanları, Google Scholar/ORCID/ResearchGate/GitHub linkleri "
            "ve akademik yayın/konferans sinyalleri varsa güven ve gerçeklik skorunu yüksek tut; alakasız hesaplarda düşük tut."
        ),
    },
    "influencer": {
        "etiket": "İçerik Üreticisi & Influencer Keşfi",
        "prompt": (
            "Profilin aktif bir içerik üreticisi (creator/influencer) olup olmadığını değerlendir. "
            "Belirli bir içerik nişi, PR/işbirliği e-postası, Linktree/Beacons/YouTube/TikTok bağlantıları ve organik profil bütünlüğü "
            "varsa yüksek puan ver; sahte/bot takipçi veya boş profillerde skoru düşür."
        ),
    },
    "teknoloji": {
        "etiket": "Teknoloji, Yazılım & Girişimci Keşfi",
        "prompt": (
            "Profilin yazılım geliştirici, mühendis, veri/YZ uzmanı veya girişimci/kurucu olup olmadığını değerlendir. "
            "GitHub, LinkedIn, teknik bölüm kısaltmaları (CENG/CS/EE vb.), ürün/startup @mention'ları ve sektör sinyalleri "
            "varsa yüksek güven skoru ver."
        ),
    },
}


def _profil_ayar_al() -> dict[str, Any]:
    """Aktif profilin kişisel ayarlarını (`profil.json`) okur."""

    yol = profil.ayar_yolu()
    if not yol.exists():
        return {}
    try:
        veri = json.loads(yol.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    return veri if isinstance(veri, dict) else {}


def _profil_ayar_yaz(veri: dict[str, Any]) -> None:
    """Aktif profilin kişisel ayarlarını atomik olarak yazar."""

    yol = profil.ayar_yolu()
    yol.parent.mkdir(parents=True, exist_ok=True)
    gecici = yol.with_suffix(yol.suffix + ".tmp")
    gecici.write_text(json.dumps(veri, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(gecici, yol)


def persona_ayari_al() -> dict[str, str]:
    """Aktif profilin hedef persona şablonu ve güven skalası promptunu döner."""

    ayar = _profil_ayar_al()
    # Profil 1'in eski global ayarları ilk açılışta `profil.json` içine taşınır.
    if (
        not ayar.get("persona_preset")
        and not ayar.get("guven_skalasi_prompt")
        and profil.aktif_id() == profil.PROFIL1_ID
    ):
        genel = _overrides_al()
        ayar = {
            anahtar: genel[anahtar]
            for anahtar in ("persona_preset", "guven_skalasi_prompt")
            if anahtar in genel
        }

    preset = str(ayar.get("persona_preset") or "genel_arastirma")
    if preset not in PERSONA_SABLONLARI and preset != "ozel":
        preset = "genel_arastirma"
    varsayilan_prompt = PERSONA_SABLONLARI.get(preset, PERSONA_SABLONLARI["genel_arastirma"])["prompt"]
    ozel_prompt = (ayar.get("guven_skalasi_prompt") or "").strip()
    return {
        "preset": preset,
        "prompt": ozel_prompt or varsayilan_prompt,
    }


def persona_ayari_kaydet(preset: str, prompt: str) -> dict[str, str]:
    """Hedef persona ve güven skalası promptunu aktif profile kaydeder."""

    ayar = _profil_ayar_al()
    ayar["persona_preset"] = preset
    ayar["guven_skalasi_prompt"] = (prompt or "").strip()
    _profil_ayar_yaz(ayar)
    db.vlm_cache_temizle()
    db.log_yaz("INFO", "vlm", "Persona ve güven skalası promptu kaydedildi; VLM cache sıfırlandı.")
    return persona_ayari_al()


# ------------------------------ Ayarlar, promptlar, anahtar ------------------------------


def _overrides_al() -> dict[str, Any]:
    if not CONFIG_OVERRIDES_PATH.exists():
        return {}
    try:
        return json.loads(CONFIG_OVERRIDES_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def _api_key_al() -> str:
    """Panelde kayıtlı FAL_KEY varsa o, yoksa `.env` kullanılır."""

    overrides = _overrides_al()
    panel_key = (overrides.get("fal_key") or "").strip()
    return panel_key or (FAL_KEY_ENV or os.getenv("FAL_KEY", "") or "").strip()


def _model_al() -> str:
    overrides = _overrides_al()
    return overrides.get("model") or overrides.get("vlm_model") or FAL_MODEL_DEFAULT


def _openrouter_model_degeri(openrouter_model: str) -> str:
    return f"{OPENROUTER_VISION_ENDPOINT}{OPENROUTER_MODEL_AYRAC}{openrouter_model}"


def openrouter_model_degeri(openrouter_model: str) -> str:
    """Kullanıcının yazdığı OpenRouter model adını panel değerine çevirir."""

    model = (openrouter_model or "").strip()
    prefix = OPENROUTER_VISION_ENDPOINT + OPENROUTER_MODEL_AYRAC
    if model.startswith(prefix):
        model = model[len(prefix) :].strip()
    return _openrouter_model_degeri(model)


def _fal_model_ayristir(model: str) -> tuple[str, str | None]:
    """`openrouter/router/vision::model` biçimini Fal endpoint + OpenRouter model adına ayırır."""

    prefix = OPENROUTER_VISION_ENDPOINT + OPENROUTER_MODEL_AYRAC
    if (model or "").startswith(prefix):
        inner = model[len(prefix) :].strip()
        return OPENROUTER_VISION_ENDPOINT, inner or None
    if model == OPENROUTER_VISION_ENDPOINT:
        return OPENROUTER_VISION_ENDPOINT, None
    return model, None


def model_etiketi(model: str) -> str:
    """Panelde okunabilir model etiketi."""

    if model == FAL_MODEL_DEFAULT:
        return "Qwen2.5-VL 7B (Fal.ai varsayılan)"
    if model == FAL_MODEL_KALITE:
        return "Qwen2.5-VL 72B (Fal.ai kalite)"
    fal_model, inner_model = _fal_model_ayristir(model)
    if fal_model == OPENROUTER_VISION_ENDPOINT and inner_model:
        if inner_model.startswith("google/gemma"):
            return f"OpenRouter Gemma — {inner_model}"
        return f"OpenRouter — {inner_model}"
    return model


def modelleri_listele() -> list[str]:
    """Panelde sunulan varsayılan + opsiyonel Fal.ai / OpenRouter modelleri."""

    secenekler = [FAL_MODEL_DEFAULT, FAL_MODEL_KALITE]
    secenekler.extend(_openrouter_model_degeri(model) for model in OPENROUTER_MODELLER)
    return list(dict.fromkeys(secenekler))


def _versiyon_hesapla(temel_system: str, temel_user: str, derin_system: str, derin_user: str) -> str:
    ham = json.dumps(
        {
            "temel_system": temel_system,
            "temel_user": temel_user,
            "derin_system": derin_system,
            "derin_user": derin_user,
        },
        ensure_ascii=False,
        sort_keys=True,
    )
    return hashlib.sha256(ham.encode("utf-8")).hexdigest()[:8]


def _prompt_dosyasi_yaz(veri: dict[str, Any]) -> None:
    yol = profil.prompts_yolu()
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text(yaml.safe_dump(veri, allow_unicode=True, sort_keys=False), encoding="utf-8")


def prompt_yukle() -> dict[str, Any]:
    """Aktif profilin `prompts.yaml` dosyasından promptları ve versiyon hash'ini okur."""

    prompt_yolu = profil.prompts_yolu()
    if not prompt_yolu.exists():
        return prompt_kaydet(
            temel_system_sablonu(),
            VARSAYILAN_PROMPTLAR["temel_user"],
            derin_system_sablonu(),
            VARSAYILAN_PROMPTLAR["derin_user"],
        )

    try:
        veri = yaml.safe_load(prompt_yolu.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        veri = {}

    # Eski şemadaki (hesap_tipi içermeyen) varsayılan promptu otomatik güncelle
    if "hesap_tipi" not in (veri.get("temel_system") or ""):
        return prompt_kaydet(
            temel_system_sablonu(),
            VARSAYILAN_PROMPTLAR["temel_user"],
            veri.get("derin_system") or derin_system_sablonu(),
            veri.get("derin_user") or VARSAYILAN_PROMPTLAR["derin_user"],
        )

    sonuc = {**VARSAYILAN_PROMPTLAR, **veri}
    sonuc["prompt_versiyon"] = veri.get("prompt_versiyon") or _versiyon_hesapla(
        sonuc["temel_system"], sonuc["temel_user"], sonuc["derin_system"], sonuc["derin_user"]
    )
    return sonuc


def prompt_kaydet(temel_system: str, temel_user: str, derin_system: str, derin_user: str) -> dict[str, Any]:
    """Promptları YAML'a yazar, `prompt_versiyon`'u günceller, cache'i sıfırlar."""

    versiyon = _versiyon_hesapla(temel_system, temel_user, derin_system, derin_user)
    veri = {
        "temel_system": temel_system,
        "temel_user": temel_user,
        "derin_system": derin_system,
        "derin_user": derin_user,
        "prompt_versiyon": versiyon,
    }
    _prompt_dosyasi_yaz(veri)
    db.vlm_cache_temizle()
    db.log_yaz("INFO", "vlm", "Promptlar kaydedildi; VLM cache sıfırlandı.")
    return veri


def prompt_sifirla() -> dict[str, Any]:
    """Varsayılan promptlara döner."""

    return prompt_kaydet(
        temel_system_sablonu(),
        VARSAYILAN_PROMPTLAR["temel_user"],
        derin_system_sablonu(),
        VARSAYILAN_PROMPTLAR["derin_user"],
    )


def sistem_promptu_etkin(system_prompt: str) -> str:
    """Kullanıcı prompt dosyasından bağımsız zorunlu güvenlik ve şema ekini uygular."""

    temel = (system_prompt or "").rstrip()
    if not temel:
        return f"{YASAKLI_CIKARIM_PROMPT}\n\n{ZORUNLU_SEMA_EKI}"
    eksikler: list[str] = []
    if YASAKLI_CIKARIM_PROMPT not in temel:
        eksikler.append(YASAKLI_CIKARIM_PROMPT)
    if ZORUNLU_SEMA_EKI not in temel:
        eksikler.append(ZORUNLU_SEMA_EKI)
    if not eksikler:
        return temel
    return f"{temel}\n\n" + "\n\n".join(eksikler)


def prompt_hash_hesapla(system_prompt: str, ek_baglam: str = "") -> str:
    """Etkin sistem promptu (ve varsa persona bağlamı) için kalıcı izleme hash'i."""

    metin = sistem_promptu_etkin(system_prompt)
    if ek_baglam:
        metin = f"{metin}\n\n{ek_baglam}"
    return hashlib.sha256(metin.encode("utf-8")).hexdigest()


def _prompt_doldur(template: str, alanlar: dict[str, str]) -> str:
    sonuc = template
    for key, value in alanlar.items():
        sonuc = sonuc.replace("{" + key + "}", value or "")
    return sonuc


# ------------------------------ Görsel cache ------------------------------


def _jpg_kaydet(icerik: bytes, hedef: Path, size: tuple[int, int] | None = None) -> bool:
    try:
        image = Image.open(io.BytesIO(icerik))
        image = ImageOps.exif_transpose(image).convert("RGB")
        if size:
            image = image.resize(size)
        hedef.parent.mkdir(parents=True, exist_ok=True)
        image.save(hedef, format="JPEG", quality=85)
        return True
    except Exception as exc:
        db.log_yaz("HATA", "gorsel", f"Görsel işlenemedi: {exc}")
        return False


def _pp_indir(pp_url: str, pp_hash: str | None = None) -> tuple[Path, str] | None:
    """Profil fotoğrafını indirir, aktif profilin pp_cache dizinine koyar."""

    if not pp_url:
        return None
    pp_klasoru = profil.pp_cache()
    if pp_hash:
        cached = pp_klasoru / f"{pp_hash}.jpg"
        if cached.exists():
            return cached, pp_hash
    try:
        response = requests.get(pp_url, timeout=FAL_TIMEOUT, headers={"User-Agent": "Mozilla/5.0"})
        response.raise_for_status()
        icerik = response.content
        hash_degeri = hashlib.sha256(icerik).hexdigest()
        hedef = pp_klasoru / f"{hash_degeri}.jpg"
        if not hedef.exists():
            if not _jpg_kaydet(icerik, hedef):
                return None
        return hedef, hash_degeri
    except Exception as exc:
        db.log_yaz("HATA", "gorsel", f"Profil fotoğrafı indirilemedi: {exc}")
        return None


def _post_indir(image_url: str) -> Path | None:
    """Post görselini indirir, aktif profilin post_cache dizinine koyar."""

    if not image_url:
        return None
    if re.match(r"^https?://", image_url, re.IGNORECASE):
        try:
            response = requests.get(image_url, timeout=FAL_TIMEOUT, headers={"User-Agent": "Mozilla/5.0"})
            response.raise_for_status()
            icerik = response.content
        except Exception as exc:
            db.log_yaz("HATA", "gorsel", f"Post görseli indirilemedi: {exc}")
            return None
        hash_degeri = hashlib.sha256(icerik).hexdigest()
        hedef = profil.post_cache() / f"{hash_degeri}.jpg"
        if not hedef.exists() and not _jpg_kaydet(icerik, hedef):
            return None
        return hedef
    local = Path(image_url)
    return local if local.exists() else None


def _data_uri(image_path: Path, size: tuple[int, int] | None = None) -> str:
    """Yerel görseli base64 data URI'ye çevirir; istenirse resize eder."""

    with Image.open(image_path) as image:
        image = ImageOps.exif_transpose(image).convert("RGB")
        if size:
            image = image.resize(size)
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


# ------------------------------ Token + bütçe ------------------------------


def _token_tahmin(prompt: str, image_sayisi: int = 0) -> int:
    """Görsel başına ~1000 token, metin için tiktoken; yoksa yaklaşık tahmin."""

    try:
        import tiktoken

        enc = tiktoken.get_encoding("cl100k_base")
        metin = len(enc.encode(prompt or ""))
    except Exception:
        metin = max(1, len(prompt or "") // 4)
    return metin + max(0, image_sayisi) * 1000


def _butce_kontrol(tahmini_token: int) -> None:
    with _BUDGET_LOCK:
        bugun = db.bugun_token_toplam_global()
        if bugun + max(0, tahmini_token) > GUNLUK_TOKEN_LIMIT:
            raise BudgetExceededError(
                f"Günlük limit aşıldı: {bugun}/{GUNLUK_TOKEN_LIMIT}. Tahmini ek token: {tahmini_token}."
            )


def _usage_al(result: dict[str, Any], prompt: str, output: str, image_sayisi: int) -> tuple[int, int, int]:
    """Fal.ai usage varsa kullan, yoksa tiktoken + görsel tahmini kullan."""

    usage = result.get("usage") or result.get("token_usage") or {}
    if not isinstance(usage, dict):
        usage = {}

    input_value = usage.get("input_tokens", usage.get("prompt_tokens"))
    output_value = usage.get("output_tokens", usage.get("completion_tokens"))
    tahmini = 0
    if input_value is None:
        input_value = _token_tahmin(prompt, image_sayisi)
        tahmini = 1
    if output_value is None:
        output_value = _token_tahmin(output, 0)
        tahmini = 1
    try:
        return int(input_value or 0), int(output_value or 0), tahmini
    except (TypeError, ValueError):
        return _token_tahmin(prompt, image_sayisi), _token_tahmin(output, 0), 1


def _output_al(result: dict[str, Any]) -> str:
    """Fal.ai output alanını esnek şekilde çıkarır."""

    if isinstance(result.get("output"), str):
        return result["output"]
    if isinstance(result.get("text"), str):
        return result["text"]
    if isinstance(result.get("response"), str):
        return result["response"]
    if isinstance(result.get("result"), str):
        return result["result"]
    output = result.get("output")
    if isinstance(output, dict):
        for key in ("text", "output", "content", "json"):
            if isinstance(output.get(key), str):
                return output[key]
        return json.dumps(output, ensure_ascii=False)
    choices = result.get("choices")
    if isinstance(choices, list) and choices:
        first = choices[0]
        if isinstance(first, dict):
            message = first.get("message") or {}
            if isinstance(message, dict) and isinstance(message.get("content"), str):
                return message["content"]
            if isinstance(first.get("text"), str):
                return first["text"]
    return json.dumps(result, ensure_ascii=False)


# ------------------------------ JSON doğrulama ------------------------------


def _json_cikar(metin: str) -> Any:
    """Markdown/kod bloğu veya ek metin içinden JSON nesnesini çıkarır."""

    if not metin:
        raise VLMParseError("VLM boş çıktı döndürdü.")
    temiz = metin.strip()
    temiz = re.sub(r"^```(?:json)?\s*", "", temiz, flags=re.IGNORECASE)
    temiz = re.sub(r"\s*```$", "", temiz)
    try:
        return json.loads(temiz)
    except json.JSONDecodeError:
        pass

    # İlk dengeli {...} bloğunu bul.
    start = temiz.find("{")
    if start < 0:
        raise VLMParseError("JSON nesnesi bulunamadı.")
    depth = 0
    in_string = False
    escape = False
    for i in range(start, len(temiz)):
        ch = temiz[i]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                aday = temiz[start : i + 1]
                try:
                    return json.loads(aday)
                except json.JSONDecodeError as exc:
                    raise VLMParseError(f"JSON ayrıştırılamadı: {exc}") from exc
    raise VLMParseError("JSON nesnesi tamamlanmadı.")


def _temel_dogrula(metin: str) -> VLMOutput:
    try:
        veri = _json_cikar(metin)
        if isinstance(veri, dict):
            veri = guvenlik_filtre.filtrele(veri)
            veri.setdefault("hesap_tipi_guven", 0.0)
            veri.setdefault("cinsiyet_guven", 0)
            veri.setdefault("yas_guven", 0)
            if not getattr(config, "KISISEL_NOT", False):
                veri.pop("kisisel_not", None)
        return VLMOutput.model_validate(veri)
    except (VLMParseError, ValidationError, TypeError, ValueError) as exc:
        raise VLMParseError(str(exc)) from exc


def _derin_dogrula(metin: str) -> VLMDerinOutput:
    try:
        veri = _json_cikar(metin)
        if isinstance(veri, dict):
            veri = guvenlik_filtre.filtrele(veri)
            if not getattr(config, "KISISEL_NOT", False):
                veri.pop("kisisel_not", None)
        return VLMDerinOutput.model_validate(veri)
    except (VLMParseError, ValidationError, TypeError, ValueError) as exc:
        raise VLMParseError(str(exc)) from exc


def _belirsiz_temel(ham_json: str, mesaj: str = "JSON ayrıştırılamadı.") -> VLMOutput:
    not_mesaji = mesaj if getattr(config, "KISISEL_NOT", False) else ""
    return VLMOutput(
        cinsiyet="belirsiz",
        cinsiyet_guven=0,
        yas_araligi="belirsiz",
        yas_guven=0,
        ilgi_alanlari=[],
        hayat_tarzi=[],
        meslek_ipuclari=[],
        bio_analiz="",
        kisisel_not=not_mesaji,
    )


# ------------------------------ Fal.ai çağrısı ------------------------------


def _hata_metin(e: Exception) -> str:
    key = _api_key_al()
    mesaj = str(e)
    if key:
        mesaj = mesaj.replace(key, "***")
    return mesaj


def _hata_429(e: Exception) -> bool:
    if getattr(e, "status_code", None) == 429:
        return True
    response = getattr(e, "response", None)
    if getattr(response, "status_code", None) == 429:
        return True
    metin = _hata_metin(e).lower()
    return "429" in metin or "rate limit" in metin or "too many requests" in metin


def _hata_timeout(e: Exception) -> bool:
    metin = _hata_metin(e).lower()
    return isinstance(e, TimeoutError) or "timeout" in metin or "timed out" in metin


def _hata_image_urls(e: Exception) -> bool:
    metin = _hata_metin(e).lower()
    return "image_urls" in metin or "image_url" in metin or "image url" in metin or "image urls" in metin


def _fal_cagri_tek(model: str, system_prompt: str, user_prompt: str, image_urls: list[str], max_tokens: int) -> dict[str, Any]:
    """Tek fal.ai `subscribe` çağrısı; `image_urls` / `image_url` uyumsuzluğunda fallback."""

    import fal_client

    key = _api_key_al()
    if not key:
        raise RuntimeError("FAL_KEY bulunamadı. Panelden veya `.env` üzerinden fal.ai API anahtarı girin.")
    os.environ["FAL_KEY"] = key

    fal_model, openrouter_model = _fal_model_ayristir(model)
    base_arguments = {
        "prompt": user_prompt,
        "system_prompt": system_prompt,
        "temperature": 0.1,
        "max_tokens": max_tokens,
    }
    if fal_model == OPENROUTER_VISION_ENDPOINT:
        base_arguments["model"] = openrouter_model or OPENROUTER_MODELLER[0]

    def subscribe(arguments: dict[str, Any], prompt: str | None = None) -> dict[str, Any]:
        args = dict(arguments)
        if prompt is not None:
            args["prompt"] = prompt
        # FAL_TIMEOUT için sınırlı bekleme; timeout durumunda retry katmanı karar verir.
        cagri = profil.gorev_sarmala(fal_client.subscribe)
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(cagri, fal_model, arguments=args, with_logs=False)
            try:
                result = future.result(timeout=FAL_TIMEOUT)
            except Exception:
                future.cancel()
                raise
        return result if isinstance(result, dict) else {"output": str(result)}

    arguments = {**base_arguments, "image_urls": image_urls}
    try:
        return subscribe(arguments)
    except Exception as exc:
        if not image_urls or not _hata_image_urls(exc):
            raise
        db.log_yaz("UYARI", "fal_ai", "Model `image_urls` kabul etmedi; `image_url` fallback deneniyor.")

    # Bazı modeller tek görsel `image_url` bekler.
    if len(image_urls) == 1:
        tek_arguments = {**base_arguments, "image_url": image_urls[0]}
        return subscribe(tek_arguments)

    # Çoklu görsel desteklenmiyorsa tek tek gönderip birleştir.
    parcali_outputlar: list[str] = []
    usage_toplam = {"input_tokens": 0, "output_tokens": 0}
    for i, image_url in enumerate(image_urls, start=1):
        tek_prompt = user_prompt + f"\n\nBu istek tek görsel için. Görsel {i}/{len(image_urls)}."
        tek_result = subscribe({**base_arguments, "image_url": image_url}, prompt=tek_prompt)
        parcali_outputlar.append(_output_al(tek_result))
        usage = tek_result.get("usage") if isinstance(tek_result.get("usage"), dict) else {}
        usage_toplam["input_tokens"] += int(usage.get("input_tokens", usage.get("prompt_tokens", 0)) or 0)
        usage_toplam["output_tokens"] += int(usage.get("output_tokens", usage.get("completion_tokens", 0)) or 0)

    usage = usage_toplam if sum(usage_toplam.values()) > 0 else None
    return {"output": _parcali_json_birlestir(parcali_outputlar), "usage": usage}


def _parcali_json_birlestir(outputs: list[str]) -> str:
    """Tek görsel cevaplarını JSON liste alanlarını birleştirerek tek çıktıya dönüştürür."""

    json_parcalari: list[Any] = []
    for output in outputs:
        try:
            json_parcalari.append(_json_cikar(output))
        except VLMParseError:
            pass
    if not json_parcalari:
        return "\n".join(outputs)

    if all(isinstance(p, dict) for p in json_parcalari):
        birlesik: dict[str, Any] = {}
        liste_alanlari = {"ilgi_alanlari", "mekan_tipleri", "marka_ipuclari", "hayat_tarzi", "meslek_ipuclari"}
        not_alanlari = {"bio_analiz"}
        if getattr(config, "KISISEL_NOT", False):
            not_alanlari = {"kisisel_not", "bio_analiz"}
        for parca in json_parcalari:
            for key, value in parca.items():
                if key in liste_alanlari and isinstance(value, list):
                    mevcut = birlesik.setdefault(key, [])
                    for item in value:
                        if item not in mevcut:
                            mevcut.append(item)
                elif key in not_alanlari and value:
                    mevcut = birlesik.get(key)
                    birlesik[key] = f"{mevcut} {value}".strip() if mevcut else value
                elif key not in birlesik:
                    birlesik[key] = value
        birlesik = guvenlik_filtre.filtrele(birlesik)
        return json.dumps(birlesik, ensure_ascii=False)
    return "\n".join(outputs)


def _fal_cagri_hesapli(
    model: str,
    system_prompt: str,
    user_prompt: str,
    image_urls: list[str],
    max_tokens: int = 800,
    username: str | None = None,
    islem_tipi: str = "temel",
) -> dict[str, Any]:
    """Fal.ai çağrısı + 429/timeout retry + `api_kullanim` kaydı."""

    etkin_sistem = sistem_promptu_etkin(system_prompt)
    prompt_tam = f"{etkin_sistem}\n{user_prompt}"
    input_tahmini = _token_tahmin(prompt_tam, len(image_urls))
    son_hata: Exception | None = None
    max_deneme = FAL_RETRY_SAYISI + 1

    for deneme in range(max_deneme):
        try:
            result = _fal_cagri_tek(model, etkin_sistem, user_prompt, image_urls, max_tokens)
            output = _output_al(result)
            input_tokens, output_tokens, tahmini = _usage_al(result, prompt_tam, output, len(image_urls))
            db.api_kullanim_ekle(
                model=model,
                islem_tipi=islem_tipi,
                username=username,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                tahmini=tahmini,
            )
            return result
        except Exception as exc:
            son_hata = exc
            retryable = _hata_429(exc) or _hata_timeout(exc)
            if not retryable or deneme >= max_deneme - 1:
                db.log_yaz(
                    "HATA",
                    "fal_ai",
                    f"Fal.ai çağrısı başarısız ({username or '-'}): {_hata_metin(exc)}",
                )
                raise
            sleep_sn = FAL_RETRY_SLEEP[min(deneme, len(FAL_RETRY_SLEEP) - 1)]
            db.log_yaz(
                "UYARI",
                "fal_ai",
                f"Fal.ai geçici hata; {sleep_sn}sn sonra tekrar denenecek ({deneme + 1}/{max_deneme - 1}).",
            )
            time.sleep(sleep_sn)

    raise RuntimeError(f"Fal.ai çağrısı başarısız: {son_hata}")


def _fal_cagri(model: str, system_prompt: str, user_prompt: str, image_urls: list[str], max_tokens: int = 800) -> dict[str, Any]:
    """Fal.ai çağrısı için uyumlu sarmalayıcı."""

    return _fal_cagri_hesapli(model, system_prompt, user_prompt, image_urls, max_tokens=max_tokens)


def _ornek_gorsel_data_uri() -> str:
    """Fal endpoint testi için küçük siyah-beyaz test görseli."""

    image = Image.new("RGB", (64, 64), (255, 255, 255))
    pixels = image.load()
    for x in range(16, 48):
        for y in range(16, 48):
            pixels[x, y] = (0, 0, 0)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def fal_endpoint_test(model: str | None = None) -> dict[str, Any]:
    """Seçili Fal.ai endpoint + modeli küçük test görseliyle test eder."""

    secili_model = model or _model_al()
    system_prompt = "Sen bir test asistanısın. Yalnızca geçerli JSON döndür; açıklama ekleme."
    user_prompt = "Görseli incele. `{\"ok\": true}` biçiminde JSON döndür."
    try:
        result = _fal_cagri_hesapli(
            secili_model,
            system_prompt,
            user_prompt,
            [_ornek_gorsel_data_uri()],
            max_tokens=200,
            username="fal_endpoint_test",
            islem_tipi="temel",
        )
        output = _output_al(result)
        json_ok = True
        json_hata = ""
        try:
            _json_cikar(output)
        except VLMParseError as exc:
            json_ok = False
            json_hata = str(exc)
        return {
            "basarili": True,
            "model": secili_model,
            "fal_endpoint": _fal_model_ayristir(secili_model)[0],
            "openrouter_model": _fal_model_ayristir(secili_model)[1],
            "json_ok": json_ok,
            "json_hata": json_hata,
            "output": output[:5000],
            "usage": result.get("usage"),
        }
    except Exception as exc:
        db.log_yaz("HATA", "fal_test", f"Fal endpoint testi başarısız: {_hata_metin(exc)}")
        return {
            "basarili": False,
            "model": secili_model,
            "fal_endpoint": _fal_model_ayristir(secili_model)[0],
            "openrouter_model": _fal_model_ayristir(secili_model)[1],
            "hata": _hata_metin(exc),
        }


# ------------------------------ Kullanıcı meta ------------------------------


def _temiz_username(username: str) -> str:
    return (username or "").strip().lstrip("@").lower()


def _kullanici_meta_al(client: Any | None, username: str) -> dict[str, Any]:
    kullanici = db.kullanici_al(username) or {}
    if kullanici and quality.profil_meta_cekildi(kullanici):
        return {**kullanici, "meta_cekildi": True}
    if client is None:
        if kullanici:
            return {**kullanici, "meta_cekildi": False}
        return {"username": username, "meta_cekildi": False}
    try:
        info = ig_throttle.ig_cagri(client.user_info_by_username, username)
        meta = {
            "username": _temiz_username(getattr(info, "username", username) or username),
            "full_name": getattr(info, "full_name", "") or "",
            "bio": getattr(info, "biography", "") or getattr(info, "bio", "") or "",
            "pp_url": str(getattr(info, "profile_pic_url", "") or ""),
            "is_private": int(bool(getattr(info, "is_private", False))),
            "is_verified": int(bool(getattr(info, "is_verified", False))),
            "is_business": int(bool(getattr(info, "is_business", False))),
            "business_category": str(getattr(info, "business_category", "") or ""),
            "follower_count": int(getattr(info, "follower_count", 0) or 0),
            "following_count": int(getattr(info, "following_count", 0) or 0),
            "external_url": str(getattr(info, "external_url", "") or ""),
            "follow_status": "yok",
        }
        db.kullanici_upsert(meta)
        return {**(db.kullanici_al(username) or meta), "meta_cekildi": True}
    except ig_throttle.IGDurduruldu:
        raise
    except Exception as exc:
        db.log_yaz("HATA", "vlm", f"Kullanıcı meta bilgisi alınamadı: {username} - {exc}")
        if kullanici:
            return {**kullanici, "meta_cekildi": False}
        return {"username": username, "meta_cekildi": False}


def _liste_json_yaz(deger: list[str]) -> str:
    return json.dumps(deger, ensure_ascii=False)


def _model_dogrula(model: str | None) -> str:
    """Onaylı modelleri korur; opsiyonel model yalnızca açıkça geçerse kullanılır."""

    return model or _model_al()


# ------------------------------ Temel analiz ------------------------------


def temel_analiz(client: Any | None, username: str, model: str | None = None, force: bool = False) -> dict[str, Any]:
    """Tek profil için temel VLM analizi."""

    username = _temiz_username(username)
    if not username:
        raise ValueError("Kullanıcı adı boş olamaz.")

    model = _model_dogrula(model)
    prompt_veri = prompt_yukle()
    prompt_versiyon = prompt_veri["prompt_versiyon"]
    persona = persona_ayari_al()
    prompt_hash = prompt_hash_hesapla(
        prompt_veri["temel_system"], f"{prompt_veri['temel_user']}\n\n{persona['prompt']}"
    )
    kullanici = _kullanici_meta_al(client, username)
    pp_url = kullanici.get("pp_url") or ""
    pp_hash = kullanici.get("pp_hash") or ""

    pp_yolu: Path | None = None
    image_urls: list[str] = []
    if pp_url:
        pp_sonuc = _pp_indir(pp_url, pp_hash)
        if pp_sonuc:
            pp_yolu, yeni_hash = pp_sonuc
            pp_hash = pp_hash or yeni_hash
            try:
                image_urls.append(_data_uri(pp_yolu, size=(512, 512)))
            except Exception as exc:
                db.log_yaz("HATA", "gorsel", f"Profil fotoğrafı base64 üretilemedi: {exc}")
    if not pp_hash:
        pp_hash = "foto_yok"

    cache_key = f"{pp_hash}|{model}|{prompt_versiyon}"
    if not force:
        cache = db.vlm_cache_al(cache_key)
        if cache and cache.get("sonuc"):
            onbellek = cache["sonuc"]
            if isinstance(onbellek, dict):
                onbellek = guvenlik_filtre.filtrele(dict(onbellek))
                if not getattr(config, "KISISEL_NOT", False):
                    onbellek.pop("kisisel_not", None)
                izleme_hash = onbellek.get("prompt_hash") or prompt_hash
                izleme_model = onbellek.get("model") or model
                onbellek["prompt_hash"] = izleme_hash
                onbellek["model"] = izleme_model
                izleme: dict[str, Any] = {
                    "username": username,
                    "prompt_hash": izleme_hash,
                    "model": izleme_model,
                }
                if onbellek.get("hesap_tipi_guven") is not None:
                    izleme["hesap_tipi_guven"] = onbellek["hesap_tipi_guven"]
                db.kullanici_upsert(izleme)
            db.log_yaz("INFO", "vlm", f"Cache kullanıldı: {username}")
            return onbellek

    full_name = kullanici.get("full_name") or ""
    bio = kullanici.get("bio") or ""
    external_url = kullanici.get("external_url") or ""
    bio_temel = bio_parser.parse(bio)
    bio_varliklar = bio_parser.parse_detayli(bio, external_url=external_url)
    iliski_sig = bio_varliklar.get("iliski_sinyali") or bio_parser.iliski_sinyali(bio, full_name)
    sehir_sig = bio_varliklar.get("sehir_cikarim") or bio_parser.sehir_cikar(bio)
    hesap_meta = (
        f"takipçi={kullanici.get('follower_count') or 0}, "
        f"takip={kullanici.get('following_count') or 0}, "
        f"gizli={bool(kullanici.get('is_private'))}, "
        f"işletme={bool(kullanici.get('is_business'))}, "
        f"kategori={kullanici.get('business_category') or '-'}, "
        f"doğrulanmış={bool(kullanici.get('is_verified'))}, "
        f"external_url={external_url or '-'}"
    )
    user_prompt = _prompt_doldur(
        prompt_veri["temel_user"],
        {
            "full_name": full_name,
            "username": username,
            "bio": bio,
            "hesap_meta": hesap_meta,
            "bio_varliklar": json.dumps(bio_varliklar, ensure_ascii=False),
        },
    ) + f"\n\nAktif Persona & Güven Skalası Kriteri ({persona['preset']}):\n{persona['prompt']}"
    system_prompt = sistem_promptu_etkin(prompt_veri["temel_system"])

    tahmini = _token_tahmin(f"{system_prompt}\n{user_prompt}", len(image_urls))
    _butce_kontrol(tahmini)

    ham_metinler: list[str] = []
    input_tokens = 0
    output_tokens = 0
    tahmini_token = 0

    sonuc: VLMOutput
    hata_mesaji = ""
    # Parse hatası → 1 retry.
    for deneme in range(2):
        ekstra = "\n\nÖnceki çıktı geçerli şemaya uymadı. Sadece geçerli JSON döndür." if deneme else ""
        try:
            result = _fal_cagri_hesapli(
                model,
                system_prompt,
                user_prompt + ekstra,
                image_urls,
                max_tokens=800,
                username=username,
                islem_tipi="temel",
            )
        except Exception as exc:
            db.log_yaz("HATA", "vlm", f"Temel analiz başarısız: {username} - {_hata_metin(exc)}")
            raise

        ham = _output_al(result)
        ham_metinler.append(ham)
        in_tok, out_tok, tahmini_mi = _usage_al(
            result, f"{system_prompt}\n{user_prompt}{ekstra}", ham, len(image_urls)
        )
        input_tokens += in_tok
        output_tokens += out_tok
        tahmini_token = max(tahmini_token, tahmini_mi)

        try:
            sonuc = _temel_dogrula(ham)
            break
        except VLMParseError as exc:
            hata_mesaji = str(exc)
            db.log_yaz("UYARI", "vlm", f"JSON ayrıştırma hatası ({deneme + 1}/2): {username} - {hata_mesaji}")
            if deneme == 0:
                _butce_kontrol(tahmini)
                continue
            sonuc = _belirsiz_temel("\n\n".join(ham_metinler), "JSON ayrıştırılamadı; ham çıktı kaydedildi.")
    else:  # pragma: no cover - döngü break veya atama ile çıkar
        sonuc = _belirsiz_temel("\n\n".join(ham_metinler), hata_mesaji or "JSON ayrıştırılamadı.")

    sonuc_dict = sonuc.model_dump()
    kalibreli = bio_intel.kalibre_et(sonuc_dict, kullanici)
    sonuc_dict.update(kalibreli)
    sonuc_dict["prompt_hash"] = prompt_hash
    sonuc_dict["model"] = model
    sonuc_dict = guvenlik_filtre.filtrele(sonuc_dict)
    if not getattr(config, "KISISEL_NOT", False):
        sonuc_dict.pop("kisisel_not", None)

    ham_json = "\n\n".join(ham_metinler)
    vlm_ts = db.utc_simdi()

    upsert_verisi: dict[str, Any] = {
        "username": username,
        "pp_hash": pp_hash,
        "hesap_tipi": kalibreli["hesap_tipi"],
        "hesap_tipi_guven": kalibreli["hesap_tipi_guven"],
        "gerceklik_skoru": kalibreli["gerceklik_skoru"],
        "pp_tipi": kalibreli["pp_tipi"],
        "prompt_hash": prompt_hash,
        "model": model,
        "siniflandirma_gerekcesi": kalibreli["siniflandirma_gerekcesi"],
        "vlm_cinsiyet": kalibreli["cinsiyet"],
        "vlm_cinsiyet_guven": kalibreli["cinsiyet_guven"],
        "vlm_yas_araligi": kalibreli["yas_araligi"],
        "vlm_yas_guven": kalibreli["yas_guven"],
        "vlm_ilgi_alanlari": _liste_json_yaz(sonuc.ilgi_alanlari),
        "vlm_hayat_tarzi": _liste_json_yaz(sonuc.hayat_tarzi),
        "vlm_meslek_ipuclari": _liste_json_yaz(sonuc.meslek_ipuclari),
        "vlm_bio_analiz": sonuc.bio_analiz,
        "vlm_model": model,
        "vlm_input_tokens": input_tokens,
        "vlm_output_tokens": output_tokens,
        "vlm_ham_json": ham_json,
        "vlm_ts": vlm_ts,
        "okul": bio_temel.get("okul") or kullanici.get("okul"),
        "sehir": bio_temel.get("sehir") or kullanici.get("sehir"),
        "yas": bio_temel.get("yas") or kullanici.get("yas"),
        "is_": bio_temel.get("is_") or kullanici.get("is_"),
        "iliski_durumu": iliski_sig.get("durum") or "belirsiz",
        "iliski_kaniti": " | ".join(iliski_sig.get("kanitlar") or []),
        "sehir_kaniti": " | ".join(sehir_sig.get("kanitlar") or []),
        "bio_varliklar": json.dumps(bio_varliklar, ensure_ascii=False),
        "follow_status": kullanici.get("follow_status") or "yok",
    }
    if getattr(config, "KISISEL_NOT", False):
        upsert_verisi["vlm_kisisel_not"] = sonuc.kisisel_not
    db.kullanici_upsert(upsert_verisi)
    db.vlm_cache_yaz(cache_key, username, sonuc_dict)
    db.log_yaz("INFO", "vlm", f"Temel analiz tamamlandı: {username} ({kalibreli['hesap_tipi']} / {kalibreli['cinsiyet']}).")
    return sonuc_dict


def temel_analiz_safe(username: str, model: str | None = None, force: bool = False, client: Any | None = None) -> dict[str, Any] | None:
    """Exception'ları loglayıp `None` döndüren güvenli wrapper."""

    try:
        if client is None:
            try:
                import ig_client

                client = ig_client.session_yukle()
            except Exception:
                client = None
        return temel_analiz(client, username, model=model, force=force)
    except BudgetExceededError as exc:
        db.log_yaz("HATA", "vlm", f"Bütçe doldu: {username} - {exc}")
        return None
    except Exception as exc:
        db.log_yaz("HATA", "vlm", f"Temel analiz atlandı: {username} - {_hata_metin(exc)}")
        return None


def toplu_siniflandir(
    username_listesi: list[str],
    ilerleme_cb=None,
    model: str | None = None,
    force: bool = False,
    client: Any | None = None,
) -> list[dict[str, Any]]:
    """ThreadPoolExecutor ile paralel sınıflandırma."""

    kullanicilar = [_temiz_username(u) for u in username_listesi if _temiz_username(u)]
    kullanicilar = list(dict.fromkeys(kullanicilar))
    if not kullanicilar:
        return []

    if client is None:
        try:
            import ig_client

            client = ig_client.session_yukle()
        except Exception:
            client = None

    sonuclar: list[dict[str, Any]] = []
    toplam = len(kullanicilar)
    tamamlanan = 0
    hatalar: list[str] = []

    def calistir(username: str) -> dict[str, Any] | None:
        return temel_analiz_safe(username, model=model, force=force, client=client)

    gorev = profil.gorev_sarmala(calistir)
    with ThreadPoolExecutor(max_workers=FAL_PARALEL_WORKER) as executor:
        futures = {executor.submit(gorev, username): username for username in kullanicilar}
        for future in as_completed(futures):
            username = futures[future]
            tamamlanan += 1
            try:
                sonuc = future.result()
                if sonuc:
                    sonuclar.append(sonuc)
                    hata = None
                else:
                    hata = "Analiz başarısız veya bütçe doldu."
                    hatalar.append(f"{username}: {hata}")
            except Exception as exc:
                hata = _hata_metin(exc)
                hatalar.append(f"{username}: {hata}")
                db.log_yaz("HATA", "vlm", hata)
            if ilerleme_cb:
                ilerleme_cb(tamamlanan, toplam, username, hata)
            if db.bugun_token_toplam_global() >= GUNLUK_TOKEN_LIMIT:
                for bekleyen in futures:
                    bekleyen.cancel()
                break

    return sonuclar


# ------------------------------ Derin analiz ------------------------------


def _caption_blok(postlar: list[dict[str, Any]]) -> str:
    parcalar = []
    for i, post in enumerate(postlar[:DERIN_POST_SAYISI], start=1):
        caption = (post.get("caption") or "").replace("\n", " ").strip()
        parcalar.append(f"{i}. {caption[:500]}")
    return "\n".join(parcalar) if parcalar else "Caption yok."


def derin_analiz(client: Any | None, username: str, force: bool = False, model: str | None = None) -> dict[str, Any]:
    """Kabul edenler için 6 post + PP + bio derin VLM analizi."""

    username = _temiz_username(username)
    kullanici = db.kullanici_al(username) or {}
    follow_status = kullanici.get("follow_status") or "yok"
    if follow_status != "kabul":
        mesaj = f"Derin analiz yalnızca follow_status='kabul' için çalışır. Mevcut: {follow_status}"
        db.log_yaz("UYARI", "vlm_derin", mesaj)
        return {"hata": mesaj}

    model = _model_dogrula(model)
    prompt_veri = prompt_yukle()
    prompt_versiyon = prompt_veri["prompt_versiyon"]

    # Cache anahtarı temel kurallara uygun; derin kayıt varsa ve force değilse cache sayılır.
    if kullanici.get("derin_vlm_ts") and not force:
        cached_derin = guvenlik_filtre.filtrele(
            {
                "ilgi_alanlari": json.loads(kullanici.get("derin_vlm_ilgi") or "[]"),
                "mekan_tipleri": json.loads(kullanici.get("derin_vlm_mekan_tipleri") or "[]"),
                "marka_ipuclari": json.loads(kullanici.get("derin_vlm_marka_ipuclari") or "[]"),
                "kisisel_not": kullanici.get("derin_vlm_kisisel_not") or "",
            }
        )
        if not getattr(config, "KISISEL_NOT", False):
            cached_derin.pop("kisisel_not", None)
        return cached_derin

    postlar = db.son_postlar(username, DERIN_POST_SAYISI)
    if not postlar and client is not None and not kullanici.get("is_private"):
        try:
            uid = client.user_id_from_username(username)
            medias = client.user_medias(uid, amount=DERIN_POST_SAYISI)
            # Collector normalde postları zaten kaydeder; burada sadece caption için hafif fallback.
            postlar = [{"caption": getattr(m, "caption", "") or ""} for m in medias]
        except Exception as exc:
            db.log_yaz("HATA", "vlm_derin", f"Postlar alınamadı: {username} - {exc}")

    image_urls: list[str] = []
    pp_url = kullanici.get("pp_url") or ""
    if pp_url:
        pp_sonuc = _pp_indir(pp_url, kullanici.get("pp_hash"))
        if pp_sonuc:
            try:
                image_urls.append(_data_uri(pp_sonuc[0], size=(512, 512)))
            except Exception as exc:
                db.log_yaz("HATA", "gorsel", f"Derin profil fotoğrafı işlenemedi: {exc}")

    for post in postlar[:DERIN_POST_SAYISI]:
        image_url = post.get("image_url") or ""
        if not image_url:
            continue
        post_path = _post_indir(image_url)
        if not post_path:
            continue
        try:
            image_urls.append(_data_uri(post_path, size=(512, 512)))
        except Exception as exc:
            db.log_yaz("HATA", "gorsel", f"Derin post görseli işlenemedi: {exc}")

    user_prompt = _prompt_doldur(
        prompt_veri["derin_user"],
        {
            "full_name": kullanici.get("full_name") or "",
            "username": username,
            "bio": kullanici.get("bio") or "",
            "captions": _caption_blok(postlar),
        },
    )
    system_prompt = sistem_promptu_etkin(prompt_veri["derin_system"])

    tahmini = _token_tahmin(f"{system_prompt}\n{user_prompt}", len(image_urls))
    _butce_kontrol(tahmini)

    ham_metinler: list[str] = []
    sonuc = VLMDerinOutput()
    for deneme in range(2):
        ekstra = "\n\nÖnceki çıktı geçerli şemaya uymadı. Sadece geçerli JSON döndür." if deneme else ""
        result = _fal_cagri_hesapli(
            model,
            system_prompt,
            user_prompt + ekstra,
            image_urls,
            max_tokens=1000,
            username=username,
            islem_tipi="derin",
        )
        ham = _output_al(result)
        ham_metinler.append(ham)
        try:
            sonuc = _derin_dogrula(ham)
            break
        except VLMParseError as exc:
            db.log_yaz("UYARI", "vlm_derin", f"JSON ayrıştırma hatası ({deneme + 1}/2): {username} - {exc}")
            if deneme == 0:
                _butce_kontrol(tahmini)
                continue
            fallback_not = "JSON ayrıştırılamadı; ham çıktı kaydedildi." if getattr(config, "KISISEL_NOT", False) else ""
            sonuc = VLMDerinOutput(kisisel_not=fallback_not)
            fallback_upsert: dict[str, Any] = {"username": username, "derin_vlm_ts": db.utc_simdi()}
            if getattr(config, "KISISEL_NOT", False):
                fallback_upsert["derin_vlm_kisisel_not"] = sonuc.kisisel_not
            db.kullanici_upsert(fallback_upsert)
            db.log_yaz("HATA", "vlm_derin", f"Derin JSON ayrıştırılamadı. Ham çıktı kaydedildi: {ham[:2000]}")

    sonuc_dict = guvenlik_filtre.filtrele(sonuc.model_dump())
    if not getattr(config, "KISISEL_NOT", False):
        sonuc_dict.pop("kisisel_not", None)
    derin_upsert: dict[str, Any] = {
        "username": username,
        "derin_vlm_ilgi": _liste_json_yaz(sonuc.ilgi_alanlari),
        "derin_vlm_mekan_tipleri": _liste_json_yaz(sonuc.mekan_tipleri),
        "derin_vlm_marka_ipuclari": _liste_json_yaz(sonuc.marka_ipuclari),
        "derin_vlm_ts": db.utc_simdi(),
    }
    if getattr(config, "KISISEL_NOT", False):
        derin_upsert["derin_vlm_kisisel_not"] = sonuc.kisisel_not
    db.kullanici_upsert(derin_upsert)
    db.log_yaz("INFO", "vlm_derin", f"Derin analiz tamamlandı: {username}.")
    return sonuc_dict


def derin_analiz_safe(username: str, force: bool = False, model: str | None = None, client: Any | None = None) -> dict[str, Any] | None:
    """Derin analiz için güvenli wrapper."""

    try:
        return derin_analiz(client, username, force=force, model=model)
    except BudgetExceededError as exc:
        db.log_yaz("HATA", "vlm_derin", f"Bütçe doldu: {username} - {exc}")
        return None
    except Exception as exc:
        db.log_yaz("HATA", "vlm_derin", f"Derin analiz atlandı: {username} - {_hata_metin(exc)}")
        return None


def toplu_derin_analiz(username_listesi: list[str], ilerleme_cb=None, force: bool = False, model: str | None = None, client: Any | None = None) -> list[dict[str, Any]]:
    """Derin analizleri `FAL_PARALEL_WORKER` ile paralel çalıştırır."""

    kullanicilar = list(dict.fromkeys(_temiz_username(u) for u in username_listesi if _temiz_username(u)))
    if not kullanicilar:
        return []
    if client is None:
        try:
            import ig_client

            client = ig_client.session_yukle()
        except Exception:
            client = None

    sonuclar: list[dict[str, Any]] = []
    toplam = len(kullanicilar)
    tamamlanan = 0
    gorev = profil.gorev_sarmala(derin_analiz_safe)
    with ThreadPoolExecutor(max_workers=FAL_PARALEL_WORKER) as executor:
        futures = {executor.submit(gorev, u, force, model, client): u for u in kullanicilar}
        for future in as_completed(futures):
            username = futures[future]
            tamamlanan += 1
            sonuc = future.result()
            hata = None if sonuc else "Derin analiz başarısız veya bütçe doldu."
            if sonuc:
                sonuclar.append(sonuc)
            if ilerleme_cb:
                ilerleme_cb(tamamlanan, toplam, username, hata)
            if db.bugun_token_toplam_global() >= GUNLUK_TOKEN_LIMIT:
                for bekleyen in futures:
                    bekleyen.cancel()
                break
    return sonuclar


# ------------------------------ Kapsamlı OSINT Raporu ------------------------------


RAPOR_SYSTEM_PROMPT = """Sen kıdemli bir açık kaynak istihbarat (OSINT) analistisin. Görevin, bir Instagram profili hakkında toplanan tüm ham verileri, ayrıştırılmış bio varlıklarını, web araştırma bulgularını, etiketlenen @mention profillerini, harici link içeriklerini ve varsa paylaşım caption'larını sentezleyerek DERİN, GERÇEKÇİ ve KANITA DAYALI bir istihbarat raporu yazmaktır.

KURALLAR:
- Yalnızca geçerli JSON döndür.
- Yüzeysel 3 kelimelik etiketler yerine neden-sonuç ilişkisi kuran, analitik ve Türkçe paragraflar yaz.
- Bio'daki okul/bölüm kısaltmalarını, @mention bağlamını (arkadaş, partner, yedek hesap, iş), film/kitap/şarkı repliklerini ve harici linkleri mutlaka yorumla.
- Araştırma sonuçlarından gelen bilgileri kullan; veri yoksa uydurma, "veri yok / doğrulanamadı" diye açıkça belirt.
- Gelir, maaş, siyasi parti, suç veya sağlık teşhisi uydurma.
- Dini/inanç referansı çıkarma ve saklama.

JSON şeması:
{
  "ozet_profil": "2-4 cümlelik yönetici özeti",
  "kimlik_ve_gerceklik": "Hesap tipi (gerçek kişi / işletme / tema / bot), demografik bulgular ve güven/kanıt değerlendirmesi",
  "egitim_meslek_konum": "Okul/bölüm kısaltmaları, mezuniyet yılı, meslek ve şehir/ülke çıkarımları",
  "kulturel_sinyaller": "Film/kitap/şarkı replikleri, dil ve entelektüel/kültürel profil",
  "sosyal_ag_ve_linkler": "Bio'daki @mention ilişkileri ve harici platform linklerinin analizi",
  "psikografik_profil": "İlgi alanları, yaşam tarzı, iletişim tonu ve davranışsal örüntüler",
  "kanit_guven_notu": "Kesin doğrulanan bulgular vs zayıf çıkarımlar vs eksik veriler"
}"""


def kapsamli_rapor_uret(
    client: Any | None,
    username: str,
    force: bool = False,
    model: str | None = None,
    web_arastirma: bool = True,
) -> dict[str, Any]:
    """Bio varlıklarını araştırır ve tüm sinyalleri birleştiren kapsamlı OSINT raporu üretir."""

    username = _temiz_username(username)
    kullanici = _kullanici_meta_al(client, username)

    if kullanici.get("osint_rapor") and not force:
        try:
            mevcut = json.loads(kullanici["osint_rapor"])
            if isinstance(mevcut, dict) and mevcut.get("ozet_profil"):
                return guvenlik_filtre.miras_hassas_temizle(guvenlik_filtre.filtrele(mevcut))
        except (json.JSONDecodeError, TypeError):
            pass

    model = _model_dogrula(model)
    bio = kullanici.get("bio") or ""
    external_url = kullanici.get("external_url") or ""

    # 1. Bio varlık çıkarımı + web / mention / link araştırması
    intel = bio_intel.varlik_arastir(
        bio=bio,
        external_url=external_url,
        client=client,
        web_arastirma=web_arastirma,
    )
    varliklar = intel["varliklar"]
    arastirma = intel["arastirma"]

    # 2. Mevcut post caption'ları
    postlar = db.son_postlar(username, 8)
    captions = [
        (p.get("caption") or "").replace("\n", " ").strip()[:300]
        for p in postlar
        if (p.get("caption") or "").strip()
    ]

    # 3. Görsel (varsa PP)
    image_urls: list[str] = []
    pp_url = kullanici.get("pp_url") or ""
    if pp_url:
        pp_sonuc = _pp_indir(pp_url, kullanici.get("pp_hash"))
        if pp_sonuc:
            try:
                image_urls.append(_data_uri(pp_sonuc[0], size=(512, 512)))
            except Exception:
                pass

    baglam = {
        "username": username,
        "full_name": kullanici.get("full_name") or "",
        "bio": bio,
        "external_url": external_url,
        "hesap_metrikleri": {
            "takipci": kullanici.get("follower_count") or 0,
            "takip": kullanici.get("following_count") or 0,
            "gizli": bool(kullanici.get("is_private")),
            "isletme": bool(kullanici.get("is_business")),
            "kategori": kullanici.get("business_category") or "",
            "dogrulanmis": bool(kullanici.get("is_verified")),
        },
        "vlm_siniflandirma": {
            "hesap_tipi": kullanici.get("hesap_tipi"),
            "gerceklik_skoru": kullanici.get("gerceklik_skoru"),
            "pp_tipi": kullanici.get("pp_tipi"),
            "cinsiyet": kullanici.get("vlm_cinsiyet"),
            "cinsiyet_guven": kullanici.get("vlm_cinsiyet_guven"),
            "yas_araligi": kullanici.get("vlm_yas_araligi"),
            "gerekce": kullanici.get("siniflandirma_gerekcesi"),
        },
        "bio_varliklar": varliklar,
        "web_ve_link_arastirma": arastirma,
        "son_captionlar": captions,
    }

    user_prompt = (
        "Aşağıdaki tüm kanıtları ve araştırma bulgularını sentezleyerek kapsamlı OSINT raporu üret:\n\n"
        + json.dumps(baglam, ensure_ascii=False, indent=2)[:7000]
    )

    etkin_rapor_sistem = sistem_promptu_etkin(RAPOR_SYSTEM_PROMPT)
    tahmini = _token_tahmin(f"{etkin_rapor_sistem}\n{user_prompt}", len(image_urls))
    _butce_kontrol(tahmini)

    result = _fal_cagri_hesapli(
        model,
        etkin_rapor_sistem,
        user_prompt,
        image_urls,
        max_tokens=1400,
        username=username,
        islem_tipi="rapor",
    )
    ham = _output_al(result)
    try:
        rapor = _json_cikar(ham)
        if not isinstance(rapor, dict):
            raise VLMParseError("Rapor JSON nesnesi değil.")
        rapor = guvenlik_filtre.filtrele(rapor)
        rapor = guvenlik_filtre.miras_hassas_temizle(rapor)
    except VLMParseError:
        rapor = {
            "ozet_profil": ham[:1200],
            "kimlik_ve_gerceklik": "",
            "egitim_meslek_konum": "",
            "kulturel_sinyaller": "",
            "sosyal_ag_ve_linkler": "",
            "psikografik_profil": "",
            "kanit_guven_notu": "Model yanıtı JSON şemasına tam uymadığı için ham özet kaydedildi.",
        }
        rapor = guvenlik_filtre.filtrele(rapor)

    rapor_ts = db.utc_simdi()
    varliklar_temiz = guvenlik_filtre.miras_hassas_temizle(varliklar)
    arastirma_temiz = guvenlik_filtre.miras_hassas_temizle(arastirma)
    db.kullanici_upsert(
        {
            "username": username,
            "bio_varliklar": json.dumps(varliklar_temiz, ensure_ascii=False),
            "bio_arastirma": json.dumps(arastirma_temiz, ensure_ascii=False),
            "osint_rapor": json.dumps(rapor, ensure_ascii=False),
            "osint_rapor_ts": rapor_ts,
        }
    )
    db.log_yaz("INFO", "rapor", f"Kapsamlı OSINT raporu üretildi: {username}")
    return rapor


# ------------------------------ Kriterle Ayır & Ayıkla ------------------------------


KRITER_SYSTEM_PROMPT = """Sen titiz bir OSINT profil eleme ve ayıklama analistisin. Kullanıcının verdiği Türkçe eleme/ayıklama kriterine göre tek bir profili ADIM ADIM düşünerek değerlendireceksin.

DÜŞÜNME ADIMLARI:
1. Hesap gerçek bir birey mi (gercek_kisi), yoksa işletme/tema/bot mu?
2. İlişki / partner durumu: Bio'da 💍, ❤️ @kullanici, 🔒, baş harf+kalp, özel tarih, evli/nişanlı/sevgilim/anne gibi partner sinyali var mı?
3. Konum / şehir durumu: Bio'daki şehir, semt/ilçe (örn. Kadıköy/Beşiktaş -> İstanbul), plaka (34/06/35) veya üniversite (İTÜ/ODTÜ/Ege vb.) kanıtları ne diyor?
4. Yaş, meslek, okul, ilgi alanı ve diğer kriterler uyuyor mu?
5. Karar ver:
   - `UYGUN`: Kriterle açıkça uyumlu (veya elenmesini gerektiren bir engel yok ve pozitif kanıtlar güçlü).
   - `ELENDI`: Kriteri açıkça ihlal ediyor (örn. belirli bir şehir istendi ama farklı şehirde; gerçek kişi istendi ama işletme/bot).
   - `BELIRSIZ`: Kriter için bio/profilde yeterli kanıt yok (örn. şehir hiç yazılmamışsa elenmez ama kesin uygun da denmez -> BELIRSIZ).

ZORUNLU KURALLAR:
- Yalnızca geçerli JSON döndür.
- `skor` 0 ile 100 arasında tam sayı olsun (`UYGUN` için genelde 70-100, `BELIRSIZ` için 40-69, `ELENDI` için 0-39).
- `neden`: 1-2 cümlelik net, somut kanıtlı Türkçe açıklama.

JSON şeması:
{
  "karar": "UYGUN | ELENDI | BELIRSIZ",
  "skor": 0,
  "iliski_durumu": "var_evli_nisanli | var_sevgili_muhtemel | bekar_sinyali | belirsiz",
  "tespit_edilen_sehir": "sehir_adi veya belirsiz",
  "neden": "..."
}"""


def yerel_kriter_ayikla(kriter: str, kullanicilar: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """0 token maliyetli, bio_parser + mevcut VLM alanlarıyla anlık kural tabanlı ayıklama."""

    k_kucuk = bio_parser._turkce_kucuk(kriter or "")
    hedef_sehirler = [s.group(0) for s in bio_parser.SEHIR_DESENI.finditer(k_kucuk)]
    iliski_haric = any(
        x in k_kucuk
        for x in ("ilişkisi olmayan", "bekar", "evli olmayan")
    )
    sadece_kadin = any(x in k_kucuk for x in ("kadın", "kadin"))
    sadece_erkek = any(x in k_kucuk for x in ("erkek",))
    sadece_gercek = any(x in k_kucuk for x in ("gerçek", "gercek", "insan", "birey"))

    sonuclar: list[dict[str, Any]] = []
    for u in kullanicilar:
        username = u["username"]
        bio = u.get("bio") or ""
        full_name = u.get("full_name") or ""
        iliski = bio_parser.iliski_sinyali(bio, full_name)
        sehir_bilgi = bio_parser.sehir_cikar(bio)
        sehir = u.get("sehir") or sehir_bilgi.get("sehir")

        nedenler: list[str] = []
        elendi = False
        belirsiz = False
        skor = 75.0

        # 1. Hesap tipi
        hesap_tipi = u.get("hesap_tipi") or "belirsiz"
        if sadece_gercek and hesap_tipi in ("isletme_marka", "tema_sayfasi", "bot_supheli", "bos_profil"):
            elendi = True
            nedenler.append(f"Gerçek kişi değil ({hesap_tipi})")

        # 2. Cinsiyet
        cinsiyet = u.get("vlm_cinsiyet") or "belirsiz"
        if sadece_kadin and cinsiyet == "erkek":
            elendi = True
            nedenler.append("Cinsiyet erkek")
        elif sadece_kadin and cinsiyet == "belirsiz":
            belirsiz = True
            nedenler.append("Cinsiyet belirsiz")
        elif sadece_erkek and cinsiyet == "kadin":
            elendi = True
            nedenler.append("Cinsiyet kadın")

        # 3. İlişki durumu (kriterde açıkça belirtildiyse)
        if iliski_haric:
            if iliski["durum"] in ("var_evli_nisanli", "var_sevgili_muhtemel"):
                elendi = True
                nedenler.append(f"Partner/ilişki sinyali: {'; '.join(iliski['kanitlar'])}")
            else:
                skor += 8
                nedenler.append("Bio'da ilişki/partner sinyali görülmedi")

        # 4. Şehir
        if hedef_sehirler:
            if sehir and sehir in hedef_sehirler:
                skor += 15
                kanit = "; ".join(sehir_bilgi.get("kanitlar") or [f"Kayıtlı şehir: {sehir}"])
                nedenler.append(f"Hedef şehir eşleşti ({kanit})")
            elif sehir and sehir not in hedef_sehirler:
                elendi = True
                nedenler.append(f"Farklı şehir saptandı: {sehir}")
            else:
                belirsiz = True
                nedenler.append("Şehir bilgisi bulunamadı")

        if elendi:
            karar = "ELENDI"
            skor = min(skor, 25.0)
        elif belirsiz:
            karar = "BELIRSIZ"
            skor = min(max(skor, 45.0), 65.0)
        else:
            karar = "UYGUN"
            skor = min(98.0, skor)

        neden_metin = " | ".join(nedenler) if nedenler else "Kriterle çelişen bulgu yok."
        iliski_kanit = " | ".join(iliski.get("kanitlar") or [])
        sehir_kanit = " | ".join(sehir_bilgi.get("kanitlar") or [])

        db.kullanici_upsert(
            {
                "username": username,
                "iliski_durumu": iliski["durum"],
                "iliski_kaniti": iliski_kanit,
                "sehir": sehir,
                "sehir_kaniti": sehir_kanit,
                "kriter_karar": karar,
                "kriter_skor": round(skor, 1),
                "kriter_neden": neden_metin,
                "kriter_sorgu": kriter,
            }
        )
        sonuclar.append(
            {
                "username": username,
                "karar": karar,
                "skor": round(skor, 1),
                "iliski_durumu": iliski["durum"],
                "sehir": sehir or "belirsiz",
                "neden": neden_metin,
            }
        )
    return sonuclar


def llm_kriter_ayikla(
    kriter: str,
    kullanicilar: list[dict[str, Any]],
    model: str | None = None,
    ilerleme_cb=None,
) -> list[dict[str, Any]]:
    """Profilleri kullanıcının Türkçe kriterine göre LLM ile adım adım düşünerek ayıklar."""

    secili_model = _model_dogrula(model)
    sonuclar: list[dict[str, Any]] = []
    toplam = len(kullanicilar)
    tamamlanan = 0

    def _tek_degerlendir(u: dict[str, Any]) -> dict[str, Any] | None:
        username = u["username"]
        bio = u.get("bio") or ""
        full_name = u.get("full_name") or ""
        detay = bio_parser.parse_detayli(bio, external_url=u.get("external_url"))
        iliski = detay.get("iliski_sinyali") or {}
        sehir_bilgi = detay.get("sehir_cikarim") or {}

        profil_ozet = {
            "username": username,
            "full_name": full_name,
            "bio": bio,
            "hesap_tipi": u.get("hesap_tipi") or "belirsiz",
            "gerceklik_skoru": u.get("gerceklik_skoru"),
            "cinsiyet": u.get("vlm_cinsiyet") or "belirsiz",
            "cinsiyet_guven": u.get("vlm_cinsiyet_guven"),
            "yas_araligi": u.get("vlm_yas_araligi") or "belirsiz",
            "is_private": bool(u.get("is_private")),
            "is_business": bool(u.get("is_business")),
            "vlm_bio_analiz": u.get("vlm_bio_analiz") or "",
            "iliski_sinyali": iliski,
            "sehir_cikarim": sehir_bilgi,
            "okullar": detay.get("okullar"),
            "mentions": detay.get("mentions"),
        }
        persona = persona_ayari_al()
        user_prompt = (
            f"AKTİF PERSONA & GÜVEN SKALASI KURALI: {persona['prompt']}\n"
            f"KULLANICI KRİTERİ: {kriter}\n\n"
            f"PROFİL VERİSİ:\n{json.dumps(profil_ozet, ensure_ascii=False, indent=2)}"
        )
        etkin_kriter_sistem = sistem_promptu_etkin(KRITER_SYSTEM_PROMPT)
        tahmini = _token_tahmin(f"{etkin_kriter_sistem}\n{user_prompt}", 0)
        _butce_kontrol(tahmini)
        result = _fal_cagri_hesapli(
            secili_model,
            etkin_kriter_sistem,
            user_prompt,
            [],
            max_tokens=450,
            username=username,
            islem_tipi="kriter_ayikla",
        )
        ham = _output_al(result)
        veri = _json_cikar(ham)
        if isinstance(veri, dict):
            veri = guvenlik_filtre.filtrele(veri)
        karar = str(veri.get("karar") or "BELIRSIZ").upper()
        if karar not in ("UYGUN", "ELENDI", "BELIRSIZ"):
            karar = "BELIRSIZ"
        skor = float(veri.get("skor") or 50)
        neden = str(veri.get("neden") or "")
        tespit_iliski = str(veri.get("iliski_durumu") or iliski.get("durum") or "belirsiz")
        tespit_sehir = str(veri.get("tespit_edilen_sehir") or sehir_bilgi.get("sehir") or "")
        if tespit_sehir.lower() == "belirsiz":
            tespit_sehir = ""

        db.kullanici_upsert(
            {
                "username": username,
                "iliski_durumu": tespit_iliski,
                "iliski_kaniti": " | ".join(iliski.get("kanitlar") or []),
                "sehir": tespit_sehir or u.get("sehir"),
                "sehir_kaniti": " | ".join(sehir_bilgi.get("kanitlar") or []),
                "kriter_karar": karar,
                "kriter_skor": round(max(0.0, min(100.0, skor)), 1),
                "kriter_neden": neden,
                "kriter_sorgu": kriter,
            }
        )
        return {
            "username": username,
            "karar": karar,
            "skor": round(max(0.0, min(100.0, skor)), 1),
            "iliski_durumu": tespit_iliski,
            "sehir": tespit_sehir or "belirsiz",
            "neden": neden,
        }

    gorev = profil.gorev_sarmala(_tek_degerlendir)
    with ThreadPoolExecutor(max_workers=FAL_PARALEL_WORKER) as executor:
        futures = {executor.submit(gorev, u): u["username"] for u in kullanicilar}
        for future in as_completed(futures):
            uname = futures[future]
            tamamlanan += 1
            hata = None
            try:
                res = future.result()
                if res:
                    sonuclar.append(res)
            except Exception as exc:
                hata = _hata_metin(exc)
                db.log_yaz("UYARI", "kriter_ayikla", f"{uname}: {hata}")
            if ilerleme_cb:
                ilerleme_cb(tamamlanan, toplam, uname, hata)
            if db.bugun_token_toplam_global() >= GUNLUK_TOKEN_LIMIT:
                for bekleyen in futures:
                    bekleyen.cancel()
                break
    return sonuclar
