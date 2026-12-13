"""Kalite kontrol, çoklu bot skoru, sinyal çelişki matrisi ve güven kalibrasyonu (v2)."""

from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any

import db
from modules import bio_parser

KRIPTO_SPAM_RE = re.compile(
    r"\b(crypto|btc|eth|usdt|forex|trading|airdrop|giveaway|dm for promo|promo|onlyfans|18\+|yatırım|kazanç)\b",
    re.IGNORECASE,
)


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
) -> dict[str, Any]:
    """Davranışsal, görsel, dilsel ve isim sinyallerinden çoklu bot skoru üretir."""

    skor = 0.0
    nedenler: list[str] = []

    takipci = int(kullanici.get("follower_count") or 0)
    takip = int(kullanici.get("following_count") or 0)
    hesap_yasi = int(kullanici.get("hesap_yasi_tahmini") or 0)
    bio = (kullanici.get("bio") or "").strip()
    full_name = (kullanici.get("full_name") or "").strip()
    pp_tip = pp_tipi or kullanici.get("pp_tipi") or "belirsiz"
    post_sayisi = len(postlar) if postlar is not None else 0

    # 1. Davranışsal
    if takipci < 50 and takip > 500:
        skor += 0.30
        nedenler.append("Follow-back bot paterni (takipçi < 50, takip > 500)")
    if postlar is not None and post_sayisi < 3 and hesap_yasi > 180 and not kullanici.get("is_private"):
        skor += 0.20
        nedenler.append("Eski ama çok az postlu hesap")

    # 2. Görsel
    if pp_tip == "bos_varsayilan" or not (kullanici.get("pp_url") or "").strip():
        skor += 0.25
        nedenler.append("Varsayılan/boş profil fotoğrafı")
    elif pp_tip in ("nesne_manzara", "cizim_anime"):
        skor += 0.10
        nedenler.append(f"Profil fotoğrafında yüz yok ({pp_tip})")
    if stok_foto_ipucu:
        skor += 0.30
        nedenler.append("Stok fotoğraf şüphesi")

    # 3. Dilsel
    if bio:
        harf_sayisi = sum(ch.isalnum() for ch in bio)
        anlamsiz_oran = 1.0 - (harf_sayisi / max(1, len(bio.replace(" ", ""))))
        if len(bio) >= 8 and harf_sayisi == 0:
            skor += 0.15
            nedenler.append("Bio sadece emoji/sembol")
        elif len(bio) >= 12 and anlamsiz_oran > 0.45:
            skor += 0.20
            nedenler.append("Bio'da yüksek sembol/anlamsız karakter oranı")
        if KRIPTO_SPAM_RE.search(bio):
            skor += 0.40
            nedenler.append("Kripto/promo/spam anahtar kelimesi")

    # 4. İsim
    if full_name:
        rakam_sayisi = sum(ch.isdigit() for ch in full_name)
        if rakam_sayisi >= 4 or (len(full_name) >= 6 and rakam_sayisi / len(full_name) > 0.4):
            skor += 0.30
            nedenler.append("İsimde rastgele sayı/karakter yoğunluğu")
    if not full_name and not bio and pp_tip in ("bos_varsayilan", "belirsiz"):
        skor += 0.40
        nedenler.append("İsim, bio ve PP sinyali yok")

    skor = round(min(1.0, skor), 3)
    etiket = "bot_supheli" if skor >= 0.60 else ("belirsiz_bot" if skor >= 0.30 else "gercek_kisi")

    return {
        "bot_skoru": skor,
        "bot_etiket": etiket,
        "nedenler": nedenler,
    }


def celiski_matrisi_hesapla(sinyaller: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Sinyaller arası çapraz çelişki ağırlıklarını hesaplar (>0.3 -> belirsiz)."""

    ciftler = [
        ("isim", "pp", 0.40, "İsim vs PP"),
        ("pp", "postlar", 0.30, "PP vs Post görselleri"),
        ("bio", "isim", 0.20, "Bio vs İsim"),
        ("network", "pp", 0.15, "Network vs PP"),
    ]
    toplam = 0.0
    notlar: list[str] = []

    for a, b, agirlik, etiket in ciftler:
        va = (sinyaller.get(a) or {}).get("cinsiyet") or "belirsiz"
        vb = (sinyaller.get(b) or {}).get("cinsiyet") or "belirsiz"
        if va in ("kadin", "erkek") and vb in ("kadin", "erkek") and va != vb:
            toplam += agirlik
            notlar.append(f"{etiket}: {va} ≠ {vb} (+{agirlik:.2f})")

    toplam = round(min(1.0, toplam), 3)
    return {
        "celiski_skoru": toplam,
        "celiski_var": toplam > 0.30,
        "celiski_notu": " | ".join(notlar),
    }


def sinyal_saglik_ozeti() -> dict[str, Any]:
    """Analiz sayfası için sinyal sağlığı, çelişki ve ground truth metriklerini döner."""

    kullanicilar = db.kullanici_listele()
    siniflandirilan = [k for k in kullanicilar if k.get("vlm_ts") or k.get("pass1_ts")]
    celiskili = [k for k in siniflandirilan if float(k.get("celiski_skoru") or 0) > 0.30]
    botlar = [k for k in siniflandirilan if float(k.get("bot_skoru") or 0) >= 0.60 or k.get("hesap_tipi") == "bot_supheli"]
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
        "pass1": pass1,
        "pass2": pass2,
        "pass3": pass3,
        "ground_truth_sayisi": len(ground_truth),
        "inceleme_kuyrugu": len(db.inceleme_kuyrugu_listele()),
    }
