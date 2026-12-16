"""Kalite kontrol, çoklu bot skoru, sinyal çelişki matrisi ve güven kalibrasyonu (v2)."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

import config
import db
from modules import bio_parser

GUCLU_SPAM_RE = re.compile(
    r"(?<!\w)(?:onlyfans|usdt|airdrop|giveaway|dm\s+for\s+promo|btc|forex|kripto|18\+)(?!\w)",
    re.IGNORECASE,
)
BELIRSIZ_SPAM_RE = re.compile(
    r"(?<!\w)(?:trading|yatırım|kazanç|promo|crypto|eth)(?!\w)",
    re.IGNORECASE,
)

_META_ZORUNLU_ALANLAR = ("full_name", "bio", "pp_url")

_KATEGORILER = ("davranissal", "gorsel", "dilsel", "isim")

_EMOJI_ARALIKLARI = (
    (0x1F000, 0x1FAFF),
    (0x2600, 0x27BF),
    (0xFE00, 0xFE0F),
)
_EMOJI_EK_KODLARI = {0x200D, 0x20E3}
_YAYGIN_AYIRICILAR = set("|·•~/–—-")


def _emoji_karakteri_mi(karakter: str) -> bool:
    kod = ord(karakter)
    if kod in _EMOJI_EK_KODLARI:
        return True
    return any(alt <= kod <= ust for alt, ust in _EMOJI_ARALIKLARI)


def _icerik_karakteri_mi(karakter: str) -> bool:
    """Sembol/emoji oranı hesabında paydaya girecek anlamlı içerik karakteri."""

    if karakter.isspace() or karakter in _YAYGIN_AYIRICILAR or _emoji_karakteri_mi(karakter):
        return False
    return unicodedata.category(karakter)[0] not in ("P", "Z", "C", "M")


def _spam_puanlari(bio_norm: str) -> tuple[float, list[str]]:
    """Güçlü ve belirsiz spam anahtar kelimelerini tekrar saymadan puanlar."""

    puan = 0.0
    nedenler: list[str] = []
    guclu_eslesmeler = list(GUCLU_SPAM_RE.finditer(bio_norm))
    kalan_metin = bio_norm
    if guclu_eslesmeler:
        puan += 0.40
        nedenler.append("Güçlü spam/kripto anahtar kelimesi")
        karakterler = list(bio_norm)
        for eslesme in guclu_eslesmeler:
            for indeks in range(eslesme.start(), eslesme.end()):
                karakterler[indeks] = " "
        kalan_metin = "".join(karakterler)
    if BELIRSIZ_SPAM_RE.search(kalan_metin):
        puan += 0.10
        nedenler.append("Belirsiz kripto/promo anahtar kelimesi")
    return puan, nedenler


def profil_meta_cekildi(kullanici: dict[str, Any]) -> bool:
    """Profil meta bilgisinin başarıyla çekilip çekilmediğini belirler.

    `_kullanici_meta_al` sonucunda `meta_cekildi` açıkça bulunur. DB satırından
    okunan kayıtlarda temel meta alanları (isim, bio, PP) doluysa meta çekilmiş
    kabul edilir; bu alanların NULL olması bilinmeyen veri demektir.
    """

    if "meta_cekildi" in kullanici:
        return bool(kullanici.get("meta_cekildi"))
    return all(kullanici.get(alan) is not None for alan in _META_ZORUNLU_ALANLAR)


def _rastgele_rakam_sayisi(metin: str) -> int:
    """Yıl (1881-2030) ve plaka (01-81) benzeri sayıları hariç tutar."""

    toplam = 0
    for eslesme in re.finditer(r"\d+", metin):
        parca = eslesme.group(0)
        if len(parca) == 4 and 1881 <= int(parca) <= 2030:
            continue
        if len(parca) <= 2 and 1 <= int(parca) <= 81:
            continue
        toplam += len(parca)
    return toplam


def guven_etiketi(skor: float) -> str:
    """Kalibre edilmiş güven skorunu insan-okur etikete çevirir."""

    s = float(skor or 0.0)
    if s >= 0.85:
        return "Yüksek güven"
    if s >= 0.60:
        return "Orta"
    if s >= 0.40:
        return "Düşük"
    return "Belirsiz"


def bot_skoru_hesapla(
    kullanici: dict[str, Any],
    postlar: list[dict[str, Any]] | None = None,
    pp_tipi: str | None = None,
    stok_foto_ipucu: bool = False,
    meta_cekildi: bool | None = None,
) -> dict[str, Any]:
    """Davranışsal, görsel, dilsel ve isim sinyallerinden çoklu bot skoru üretir.

    Bilinmeyen veri kanıt sayılmaz: `postlar=None` az-post kuralını atlar,
    `pp_tipi` bilinmiyorsa şekil kuralları puan eklemez, boş `pp_url` yalnızca
    meta verisi çekildiyse değerlendirilir. Tek kategori yüksek puan alsa bile
    `bot_supheli` için en az iki kategoride pozitif puan gerekir.
    """

    kategori: dict[str, float] = {ad: 0.0 for ad in _KATEGORILER}
    nedenler: list[str] = []

    bio = bio_parser.metin_normalize(kullanici.get("bio") or "").strip()
    full_name = (kullanici.get("full_name") or "").strip()
    pp_tip = pp_tipi if pp_tipi is not None else (kullanici.get("pp_tipi") or "belirsiz")
    pp_url_var = bool(str(kullanici.get("pp_url") or "").strip())
    meta_biliniyor = profil_meta_cekildi(kullanici) if meta_cekildi is None else bool(meta_cekildi)

    # 1. Davranışsal (yalnızca bilinen metrikler)
    takipci_ham = kullanici.get("follower_count")
    takip_ham = kullanici.get("following_count")
    if takipci_ham is not None and takip_ham is not None:
        takipci = int(takipci_ham or 0)
        takip = int(takip_ham or 0)
        if takipci < 50 and takip > 500:
            kategori["davranissal"] += 0.30
            nedenler.append("Follow-back bot paterni (takipçi < 50, takip > 500)")
    if postlar is not None:
        hesap_yasi = int(kullanici.get("hesap_yasi_tahmini") or 0)
        if len(postlar) < 3 and hesap_yasi > 180 and not kullanici.get("is_private"):
            kategori["davranissal"] += 0.20
            nedenler.append("Eski ama çok az postlu hesap")

    # 2. Görsel: varsayılan/boş PP ile "isim+bio+PP yok" çift sayılmaz.
    bos_pp_bilinen = pp_tip == "bos_varsayilan" or (meta_biliniyor and not pp_url_var)
    if not full_name and not bio and pp_tip == "bos_varsayilan":
        kategori["gorsel"] += 0.40
        nedenler.append("İsim, bio ve PP sinyali yok")
    elif bos_pp_bilinen:
        kategori["gorsel"] += 0.25
        nedenler.append("Varsayılan/boş profil fotoğrafı")
    elif pp_tip in ("nesne_manzara", "cizim_anime"):
        kategori["gorsel"] += 0.10
        nedenler.append(f"Profil fotoğrafında yüz yok ({pp_tip})")
    if stok_foto_ipucu:
        kategori["gorsel"] += 0.30
        nedenler.append("Stok fotoğraf şüphesi")

    # 3. Dilsel
    if bio:
        icerik = [ch for ch in bio if _icerik_karakteri_mi(ch)]
        if len(icerik) >= 6:
            anlamsiz_oran = sum(1 for ch in icerik if not ch.isalnum()) / len(icerik)
            if anlamsiz_oran > 0.45:
                kategori["dilsel"] += 0.05
                nedenler.append("Bio'da anlamsız sembol dizisi")
        spam_puan, spam_nedenleri = _spam_puanlari(bio)
        if spam_puan:
            kategori["dilsel"] += spam_puan
            nedenler.extend(spam_nedenleri)

    # 4. İsim
    if full_name:
        rakam_sayisi = _rastgele_rakam_sayisi(full_name)
        if rakam_sayisi >= 4 or (len(full_name) >= 6 and rakam_sayisi / len(full_name) > 0.4):
            kategori["isim"] += 0.30
            nedenler.append("İsimde rastgele sayı/karakter yoğunluğu")

    toplam = round(min(1.0, sum(kategori.values())), 3)
    pozitif_kategori = sum(1 for deger in kategori.values() if deger > 0)
    if toplam >= 0.60 and pozitif_kategori < 2:
        toplam = 0.59

    bos_profil = bool(
        not full_name
        and not bio
        and bos_pp_bilinen
        and kategori["davranissal"] == 0
        and kategori["dilsel"] == 0
        and not stok_foto_ipucu
    )

    if bos_profil:
        etiket = "bos_profil"
    elif toplam >= 0.60 and pozitif_kategori >= 2:
        etiket = "bot_supheli"
    elif toplam >= 0.30:
        etiket = "belirsiz_bot"
    else:
        etiket = "gercek_kisi"

    return {
        "bot_skoru": toplam,
        "bot_etiket": etiket,
        "nedenler": nedenler,
        "kategori_puanlari": {ad: round(deger, 3) for ad, deger in kategori.items()},
        "bos_profil": bos_profil,
    }


def _sinyal_guveni(sinyal: dict[str, Any] | None) -> float:
    try:
        return max(0.0, min(1.0, float((sinyal or {}).get("guven") or 0.0)))
    except (TypeError, ValueError):
        return 0.0


def celiski_matrisi_hesapla(sinyaller: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Sinyaller arası çapraz çelişki ağırlıklarını hesaplar (>=0.30 -> belirsiz)."""

    ciftler = [
        ("isim", "pp", 0.40, "İsim vs PP"),
        ("pp", "postlar", 0.30, "PP vs Post görselleri"),
    ]
    toplam = 0.0
    notlar: list[str] = []

    for a, b, agirlik, etiket in ciftler:
        sinyal_a = sinyaller.get(a) or {}
        sinyal_b = sinyaller.get(b) or {}
        va = sinyal_a.get("cinsiyet") or "belirsiz"
        vb = sinyal_b.get("cinsiyet") or "belirsiz"
        if not (va in ("kadin", "erkek") and vb in ("kadin", "erkek") and va != vb):
            continue
        guven_a = _sinyal_guveni(sinyal_a)
        guven_b = _sinyal_guveni(sinyal_b)
        if guven_a < config.CELISKI_MIN_GUVEN or guven_b < config.CELISKI_MIN_GUVEN:
            continue
        etkin_agirlik = agirlik
        if sinyal_a.get("bagimsiz") is False or sinyal_b.get("bagimsiz") is False:
            etkin_agirlik *= 0.5
        katki = etkin_agirlik * min(guven_a, guven_b)
        toplam += katki
        notlar.append(f"{etiket}: {va} ≠ {vb} (+{katki:.2f})")

    toplam = round(min(1.0, toplam), 3)
    return {
        "celiski_skoru": toplam,
        "celiski_var": toplam >= config.CELISKI_ESIK,
        "celiski_notu": " | ".join(notlar),
    }


def sinyal_saglik_ozeti() -> dict[str, Any]:
    """Analiz sayfası için sinyal sağlığı, çelişki ve ground truth metriklerini döner."""

    kullanicilar = db.kullanici_listele()
    siniflandirilan = [k for k in kullanicilar if k.get("vlm_ts") or k.get("pass1_ts")]
    celiskili = [
        k
        for k in siniflandirilan
        if round(float(k.get("celiski_skoru") or 0), 3) >= config.CELISKI_ESIK
    ]
    bos_profiller = [k for k in siniflandirilan if k.get("hesap_tipi") == "bos_profil"]
    botlar = [
        k
        for k in siniflandirilan
        if k.get("hesap_tipi") != "bos_profil"
        and (float(k.get("bot_skoru") or 0) >= 0.60 or k.get("hesap_tipi") == "bot_supheli")
    ]
    pass1 = sum(1 for k in kullanicilar if k.get("pass1_ts"))
    pass2 = sum(1 for k in kullanicilar if k.get("pass2_ts"))
    pass3 = sum(1 for k in kullanicilar if k.get("pass3_ts"))
    ground_truth = db.ground_truth_listele()

    return {
        "toplam_kullanici": len(kullanicilar),
        "siniflandirilan": len(siniflandirilan),
        "celiskili_sayisi": len(celiskili),
        "celiski_orani": round(len(celiskili) / max(1, len(siniflandirilan)), 3),
        "bot_sayisi": len(botlar),
        "bos_profil_sayisi": len(bos_profiller),
        "pass1": pass1,
        "pass2": pass2,
        "pass3": pass3,
        "ground_truth_sayisi": len(ground_truth),
        "inceleme_kuyrugu": len(db.inceleme_kuyrugu_listele()),
    }
