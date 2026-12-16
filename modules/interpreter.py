"""5 katmanlı profil anlatısı ve gözlem/çıkarım ayrımı (v2)."""

from __future__ import annotations

import json
from collections import Counter
from typing import Any

import config
import db
from modules import bio_parser, location_engine


def _json_yukle(deger: Any, varsayilan: Any) -> Any:
    if not deger:
        return varsayilan
    if isinstance(deger, type(varsayilan)):
        return deger
    try:
        return json.loads(deger)
    except (json.JSONDecodeError, TypeError):
        return varsayilan


def _aktif_saat_ozeti(saatler: list[Any]) -> str:
    if not isinstance(saatler, list) or len(saatler) < 24 or sum(int(x or 0) for x in saatler) == 0:
        return "veri yok"
    bloklar = {
        "sabah (06-12)": sum(int(saatler[h] or 0) for h in range(6, 12)),
        "öğle/akşamüstü (12-18)": sum(int(saatler[h] or 0) for h in range(12, 18)),
        "akşam (18-24)": sum(int(saatler[h] or 0) for h in range(18, 24)),
        "gece (00-06)": sum(int(saatler[h] or 0) for h in range(0, 6)),
    }
    sirali = [k for k, v in sorted(bloklar.items(), key=lambda x: x[1], reverse=True) if v > 0]
    return ", ".join(sirali[:2]) if sirali else "veri yok"


def anlati_uret(username: str, kaydet: bool = True) -> dict[str, Any]:
    """Toplanan tüm gözlemlerden 5 katmanlı profil anlatısı üretir; spekülasyonları ayırır."""

    temiz_user = (username or "").strip().lstrip("@").lower()
    kullanici = db.kullanici_al(temiz_user) or {"username": temiz_user}
    postlar = db.tum_postlar(temiz_user, limit=50)
    following = db.network_listele(temiz_user, "following")

    konum = _json_yukle(kullanici.get("konum_v2_json"), {})
    if not konum:
        konum = location_engine.analiz_et(temiz_user, kaydet=kaydet)

    bio_varlik = _json_yukle(kullanici.get("bio_varliklar"), {})
    if not bio_varlik:
        bio_varlik = bio_parser.parse_detayli(kullanici.get("bio"), external_url=kullanici.get("external_url"))

    # 1. Demografi (gözlem)
    okullar = [o.get("tam_ad") for o in (bio_varlik.get("okullar") or []) if o.get("tam_ad")]
    bolumler = [b.get("tam_ad") for b in (bio_varlik.get("bolumler") or []) if b.get("tam_ad")]
    egitim_metin = " / ".join(okullar[:2] + bolumler[:2]) if (okullar or bolumler) else "belirsiz"

    sehir_bilgi = konum.get("sehir") or {}
    semt_bilgi = konum.get("semt") or {}
    sehir_gosterim = sehir_bilgi.get("deger") or kullanici.get("sehir") or "belirsiz"
    if getattr(config, "SEMT_CIKARIMI", False) and semt_bilgi.get("deger") and sehir_gosterim != "belirsiz":
        sehir_gosterim = f"{sehir_gosterim}, {semt_bilgi['deger']}"

    demografi = {
        "hesap_tipi": kullanici.get("hesap_tipi") or "belirsiz",
        "cinsiyet": kullanici.get("vlm_cinsiyet") or "belirsiz",
        "yas_araligi": kullanici.get("vlm_yas_araligi") or "belirsiz",
        "muhtemel_egitim": egitim_metin,
        "sehir": sehir_gosterim,
        "guven": round(float(kullanici.get("gerceklik_skoru") or kullanici.get("vlm_cinsiyet_guven") or 0.0), 2),
    }

    # 2. Davranış (gözlem)
    saatler = _json_yukle(kullanici.get("aktif_saatler"), [])
    davranis = {
        "aktif_saatler": _aktif_saat_ozeti(saatler),
        "toplanan_post_sayisi": len(postlar),
        "gizli_hesap": bool(kullanici.get("is_private")),
        "icerik_tipi": "özel/kapalı" if kullanici.get("is_private") else ("aktif paylaşım" if postlar else "düşük paylaşım"),
        "guven": 0.75 if postlar else 0.45,
    }

    # 3. İlgi & Mekan & Marka (gözlem)
    ilgi_list = _json_yukle(kullanici.get("vlm_ilgi_alanlari"), [])
    derin_ilgi = _json_yukle(kullanici.get("derin_vlm_ilgi"), [])
    birlesik_ilgi = list(dict.fromkeys([str(x) for x in (derin_ilgi + ilgi_list) if str(x).strip()]))
    markalar = _json_yukle(kullanici.get("derin_vlm_marka_ipuclari"), [])
    mekanlar = _json_yukle(kullanici.get("derin_vlm_mekan_tipleri"), [])

    ilgi = {
        "ana_kategori": birlesik_ilgi[:6],
        "hayat_tarzi": _json_yukle(kullanici.get("vlm_hayat_tarzi"), [])[:5],
        "marka_ipuclari": [str(x) for x in markalar[:6]],
        "mekan_tipleri": [str(x) for x in mekanlar[:6]],
        "guven": 0.78 if (derin_ilgi or markalar or mekanlar) else (0.60 if ilgi_list else 0.30),
    }

    # 4. Sosyal çevre (network gözlemi)
    net_sehirler = []
    net_kategoriler = []
    for n in following[:60]:
        u = db.kullanici_al(n.get("follows_username") or "")
        if u:
            if u.get("sehir"):
                net_sehirler.append(u["sehir"])
            if u.get("business_category"):
                net_kategoriler.append(u["business_category"])
    agirlikli_sehir = Counter(net_sehirler).most_common(1)[0][0] if net_sehirler else "veri yok"
    ortak_kumeler = [k for k, _ in Counter(net_kategoriler).most_common(4)]

    liker_ozet = [x for x in db.liker_oncelikli_listele(limit=500) if x["username"] == temiz_user]
    etkilesim_tipi = liker_ozet[0]["kaynak_tip"] if liker_ozet else "standart"

    sosyal_cevre = {
        "agirlikli_sehir": agirlikli_sehir,
        "ortak_takip_kumeleri": ortak_kumeler,
        "etkilesim_tipi": etkilesim_tipi,
        "takip_edilen_orneklem": len(following),
        "guven": 0.65 if len(following) >= 10 else 0.35,
    }

    # 5. Gözleme dayalı özet + ayrıştırılmış Spekülasyonlar
    parcalar: list[str] = []
    if sehir_gosterim != "belirsiz":
        parcalar.append(f"{sehir_gosterim} çevresinde konumlanan")
    if egitim_metin != "belirsiz":
        parcalar.append(f"{egitim_metin} bağlantılı")
    if birlesik_ilgi:
        parcalar.append(f"{', '.join(birlesik_ilgi[:3])} odaklı")
    parcalar.append(f"hesap tipi '{demografi['hesap_tipi']}' olan profil.")
    kisisel_not = " ".join(parcalar)
    if getattr(config, "KISISEL_NOT", False) and kullanici.get("vlm_kisisel_not"):
        kisisel_not += f" VLM notu: {kullanici['vlm_kisisel_not']}"

    spekulasyonlar: list[str] = []
    if len(markalar) >= 2 or len(mekanlar) >= 2:
        spekulasyonlar.append(
            f"Görülen marka/mekan yoğunluğu ({', '.join((markalar + mekanlar)[:3])}) belirli bir yaşam tarzı segmentine işaret edebilir — DÜŞÜK GÜVEN, gözlem değil çıkarım."
        )
    if konum.get("yurt_disi_suphesi"):
        spekulasyonlar.append(
            "Türkçe isim + yurt dışı konum sinyali nedeniyle diaspora/öğrenci/çalışan profili olabilir — ÇIKARIM."
        )
    if not spekulasyonlar:
        spekulasyonlar.append("Mevcut gözlemlerin ötesinde ek spekülatif çıkarım üretilmedi.")

    anlati = {
        "demografi": demografi,
        "davranis": davranis,
        "ilgi": ilgi,
        "sosyal_cevre": sosyal_cevre,
        "kisisel_not": kisisel_not,
        "spekulasyonlar": spekulasyonlar,
    }

    if kaydet and temiz_user:
        db.kullanici_upsert({"username": temiz_user, "anlati_json": json.dumps(anlati, ensure_ascii=False)})

    return anlati
