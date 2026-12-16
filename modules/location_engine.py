"""7 katmanlı konum füzyon motoru (v2)."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from typing import Any

import config
import db
from modules import bio_parser

LANDMARK_SEHIR: dict[str, tuple[str, str | None]] = {
    "galata": ("istanbul", "beyoğlu"),
    "taksim": ("istanbul", "beyoğlu"),
    "istiklal": ("istanbul", "beyoğlu"),
    "bağdat caddesi": ("istanbul", "kadıköy"),
    "bagdat caddesi": ("istanbul", "kadıköy"),
    "moda sahil": ("istanbul", "kadıköy"),
    "bebek sahil": ("istanbul", "beşiktaş"),
    "ortaköy": ("istanbul", "beşiktaş"),
    "kız kulesi": ("istanbul", "üsküdar"),
    "boğaz": ("istanbul", None),
    "bosphorus": ("istanbul", None),
    "karaköy": ("istanbul", "beyoğlu"),
    "nişantaşı": ("istanbul", "şişli"),
    "kordon": ("izmir", "konak"),
    "alsancak": ("izmir", "konak"),
    "bostanlı": ("izmir", "karşıyaka"),
    "konak meydan": ("izmir", "konak"),
    "saat kulesi": ("izmir", "konak"),
    "alaçatı": ("izmir", "çeşme"),
    "anıtkabir": ("ankara", "çankaya"),
    "tunalı": ("ankara", "çankaya"),
    "atakule": ("ankara", "çankaya"),
    "kızılay": ("ankara", "çankaya"),
    "kapadokya": ("nevşehir", None),
    "uludağ": ("bursa", None),
    "pamukkale": ("denizli", None),
    "kaleiçi": ("antalya", "muratpaşa"),
    "konyaaltı": ("antalya", "konyaaltı"),
}

YURT_DISI_SEHIRLER = {
    "berlin": "DE",
    "munich": "DE",
    "münih": "DE",
    "london": "UK",
    "londra": "UK",
    "paris": "FR",
    "amsterdam": "NL",
    "new york": "US",
    "milano": "IT",
    "vienna": "AT",
    "viyana": "AT",
}

SEHIR_ADLARI = {
    "istanbul": "İstanbul",
    "izmir": "İzmir",
    "ankara": "Ankara",
    "bursa": "Bursa",
    "antalya": "Antalya",
    "adana": "Adana",
    "konya": "Konya",
    "kayseri": "Kayseri",
    "mersin": "Mersin",
    "eskişehir": "Eskişehir",
    "trabzon": "Trabzon",
    "kocaeli": "Kocaeli",
    "samsun": "Samsun",
    "muğla": "Muğla",
    "bodrum": "Muğla",
    "nevşehir": "Nevşehir",
    "denizli": "Denizli",
    "berlin": "Berlin",
    "munich": "Münih",
    "münih": "Münih",
    "london": "Londra",
    "paris": "Paris",
    "amsterdam": "Amsterdam",
    "new york": "New York",
    "milano": "Milano",
    "vienna": "Viyana",
}


def _sehir_normalize(ham: str | None) -> str | None:
    if not ham:
        return None
    k = bio_parser._turkce_kucuk(ham.strip())
    for anahtar in SEHIR_ADLARI:
        if anahtar in k:
            return anahtar
    for semt, sehir in bio_parser.SEMT_SEHIR_SOZLUK.items():
        if semt in k:
            return sehir
    return None


def _semt_normalize(ham: str | None) -> str | None:
    if not ham:
        return None
    k = bio_parser._turkce_kucuk(ham.strip())
    for semt in bio_parser.SEMT_SEHIR_SOZLUK:
        if semt in k:
            return semt.capitalize()
    return None


def _json_yukle(deger: Any, varsayilan: Any) -> Any:
    if not deger:
        return varsayilan
    if isinstance(deger, type(varsayilan)):
        return deger
    try:
        return json.loads(deger)
    except (json.JSONDecodeError, TypeError):
        return varsayilan


def analiz_et(username: str, kaydet: bool = True) -> dict[str, Any]:
    """7 katmanlı konum füzyonu çalıştırır ve yapılandırılmış konum çıktısı döner."""

    temiz_user = (username or "").strip().lstrip("@").lower()
    kullanici = db.kullanici_al(temiz_user) or {"username": temiz_user}
    postlar = db.tum_postlar(temiz_user, limit=100)
    bio = kullanici.get("bio") or ""
    full_name = kullanici.get("full_name") or ""

    katmanlar: dict[str, dict[str, Any]] = {}
    sehir_oy: dict[str, float] = defaultdict(float)
    sehir_kaynak: dict[str, list[str]] = defaultdict(list)
    semt_oy: dict[str, float] = defaultdict(float)
    semt_kaynak: dict[str, list[str]] = defaultdict(list)

    def _oy_ekle(katman_adi: str, sehir: str | None, semt: str | None, agirlik: float, detay: str) -> None:
        katmanlar[katman_adi] = {"sehir": sehir, "semt": semt, "guven": round(agirlik, 2), "detay": detay}
        if sehir:
            sehir_oy[sehir] += agirlik
            sehir_kaynak[sehir].append(katman_adi)
        if semt:
            semt_oy[semt] += agirlik
            semt_kaynak[semt].append(katman_adi)

    # KATMAN 1 — Explicit bio
    bio_sehir = bio_parser.sehir_cikar(bio)
    k1_sehir = bio_sehir.get("sehir")
    k1_semt = _semt_normalize(bio)
    if k1_sehir:
        _oy_ekle("bio", k1_sehir, k1_semt, 0.95, "; ".join(bio_sehir.get("kanitlar") or []))

    # KATMAN 2 — Post location tags
    loc_sayac: Counter[str] = Counter()
    for p in postlar:
        loc = (p.get("location") or "").strip()
        if loc:
            loc_sayac[loc] += 1
    if loc_sayac:
        en_sik_loc, sayi = loc_sayac.most_common(1)[0]
        k2_sehir = _sehir_normalize(en_sik_loc)
        k2_semt = _semt_normalize(en_sik_loc)
        if k2_sehir:
            _oy_ekle("post_tag", k2_sehir, k2_semt, 0.85, f"{en_sik_loc} ×{sayi}")

    # KATMAN 3 — Caption landmark & mekanlar
    captions = [(p.get("caption") or "") for p in postlar if (p.get("caption") or "").strip()]
    cap_birlesik = bio_parser._turkce_kucuk(" ".join(captions))
    k3_bulunan: list[tuple[str, str | None, str]] = []
    for lm, (sehir, semt) in LANDMARK_SEHIR.items():
        if lm in cap_birlesik:
            k3_bulunan.append((sehir, semt, lm))
    for m in bio_parser.SEHIR_DESENI.finditer(cap_birlesik):
        s = bio_parser._turkce_kucuk(m.group(0))
        k3_bulunan.append((s, None, s))
    if k3_bulunan:
        s_sayac = Counter(x[0] for x in k3_bulunan)
        top_s = s_sayac.most_common(1)[0][0]
        top_semt = next((x[1] for x in k3_bulunan if x[0] == top_s and x[1]), None)
        ornekler = list(dict.fromkeys(x[2] for x in k3_bulunan if x[0] == top_s))[:3]
        _oy_ekle("caption_mekan", top_s, top_semt, 0.70, ", ".join(ornekler))

    # KATMAN 4 — Hashtag konum sinyali
    top_tags = _json_yukle(kullanici.get("top_hashtagler"), [])
    tag_metni = " ".join(str(t.get("hashtag") if isinstance(t, dict) else t) for t in top_tags)
    tag_kucuk = bio_parser._turkce_kucuk(tag_metni + " " + " ".join(re.findall(r"#(\w+)", cap_birlesik)))
    k4_sehirler = [_sehir_normalize(m.group(0)) for m in bio_parser.SEHIR_DESENI.finditer(tag_kucuk)]
    k4_sehirler = [s for s in k4_sehirler if s]
    if k4_sehirler:
        top_h_sehir, h_sayi = Counter(k4_sehirler).most_common(1)[0]
        _oy_ekle("hashtag", top_h_sehir, None, 0.60, f"#{top_h_sehir} ×{h_sayi}")

    # KATMAN 5 — Görsel VLM (post_gorsel_vlm / derin_vlm_mekan_tipleri)
    # P2-1: SEMT_CIKARIMI kapalıyken VLM semt oyu kullanılmaz; şehir düzeyi kalır.
    post_vlm = _json_yukle(kullanici.get("post_gorsel_vlm"), {})
    vlm_konum = post_vlm.get("konum") if isinstance(post_vlm, dict) else {}
    vlm_sehir = _sehir_normalize((vlm_konum or {}).get("sehir")) if isinstance(vlm_konum, dict) else None
    vlm_semt = _semt_normalize((vlm_konum or {}).get("semt")) if isinstance(vlm_konum, dict) else None
    if not getattr(config, "SEMT_CIKARIMI", False):
        vlm_semt = None
    if vlm_sehir:
        _oy_ekle("gorsel_vlm", vlm_sehir, vlm_semt, 0.50, f"VLM mekan/landmark: {vlm_sehir}")

    # KATMAN 6 — Network konumu
    following = db.network_listele(temiz_user, "following")
    net_sehirler: list[str] = []
    for n in following[:50]:
        u = db.kullanici_al(n.get("follows_username") or "")
        if u and u.get("sehir"):
            ns = _sehir_normalize(u["sehir"])
            if ns:
                net_sehirler.append(ns)
    if len(net_sehirler) >= 3:
        top_n_sehir, n_sayi = Counter(net_sehirler).most_common(1)[0]
        if n_sayi >= 2:
            _oy_ekle("network", top_n_sehir, None, 0.55, f"Takip edilenlerden {n_sayi} kişi {top_n_sehir}")

    # KATMAN 7 — Zaman dilimi + dil/lehçe
    saatler = _json_yukle(kullanici.get("aktif_saatler"), [])
    tr_isim = bio_parser.isim_sinyali(full_name, temiz_user).get("gercek_isim_olasiligi") == "yuksek"
    ege_ipucu = any(k in bio_parser._turkce_kucuk(bio + " " + cap_birlesik) for k in ("gevrek", "çiğdem", "domat", "kordon"))
    karadeniz_ipucu = any(k in bio_parser._turkce_kucuk(bio + " " + cap_birlesik) for k in ("yayla", "hamsi", "karadeniz"))
    if ege_ipucu:
        _oy_ekle("dil_saat", "izmir", None, 0.45, "Bölgesel kelime/Ege sinyali")
    elif karadeniz_ipucu:
        _oy_ekle("dil_saat", "trabzon", None, 0.40, "Bölgesel kelime/Karadeniz sinyali")
    elif isinstance(saatler, list) and len(saatler) == 24 and sum(saatler) > 0:
        gece_payi = sum(saatler[0:5]) / max(1, sum(saatler))
        katmanlar["dil_saat"] = {
            "sehir": None,
            "semt": None,
            "guven": 0.45,
            "detay": f"Gece (00-05 UTC) aktivite oranı: {gece_payi:.2f}",
        }

    # FÜZYON & ÇELİŞKİ
    sirali_sehirler = sorted(sehir_oy.items(), key=lambda x: x[1], reverse=True)
    final_sehir_kod = sirali_sehirler[0][0] if sirali_sehirler else None
    final_sehir_ad = SEHIR_ADLARI.get(final_sehir_kod, final_sehir_kod.title()) if final_sehir_kod else None
    toplam_oy = sum(sehir_oy.values()) or 1.0
    final_guven = round(min(0.98, (sirali_sehirler[0][1] / max(1.0, toplam_oy)) * min(1.0, sirali_sehirler[0][1] / 0.95)), 2) if sirali_sehirler else 0.0

    celiski = None
    if len(sirali_sehirler) >= 2 and sirali_sehirler[1][1] >= 0.55 and sirali_sehirler[0][1] - sirali_sehirler[1][1] < 0.40:
        s1_ad = SEHIR_ADLARI.get(sirali_sehirler[0][0], sirali_sehirler[0][0])
        s2_ad = SEHIR_ADLARI.get(sirali_sehirler[1][0], sirali_sehirler[1][0])
        celiski = f"Şehir çelişkisi: {s1_ad} ({sirali_sehirler[0][1]:.2f}) vs {s2_ad} ({sirali_sehirler[1][1]:.2f})"
        final_guven = round(min(final_guven, 0.55), 2)

    final_semt = max(semt_oy.items(), key=lambda x: x[1])[0].title() if semt_oy else None

    yurt_disi_kod = YURT_DISI_SEHIRLER.get(final_sehir_kod or "")
    ulke_deger = yurt_disi_kod or ("TR" if (final_sehir_kod or tr_isim) else "belirsiz")
    yurt_disi_suphesi = bool(yurt_disi_kod and tr_isim)

    sonuc = {
        "ulke": {"deger": ulke_deger, "guven": 0.90 if ulke_deger != "belirsiz" else 0.0, "kaynaklar": list(katmanlar.keys())},
        "sehir": {
            "deger": final_sehir_ad,
            "guven": final_guven,
            "kaynaklar": sehir_kaynak.get(final_sehir_kod or "", []),
        },
        "semt": {
            "deger": final_semt,
            "guven": round(min(0.95, max(semt_oy.values())), 2) if semt_oy else 0.0,
            "kaynaklar": semt_kaynak.get((final_semt or "").lower(), []),
        },
        "yurt_disi_suphesi": yurt_disi_suphesi,
        "celiski": celiski,
        "katman_detay": katmanlar,
    }

    if kaydet and temiz_user:
        db.kullanici_upsert(
            {
                "username": temiz_user,
                "konum_v2_json": json.dumps(sonuc, ensure_ascii=False),
                "ulke": ulke_deger,
                "sehir": final_sehir_kod or kullanici.get("sehir"),
                "semt": final_semt,
                "konum_guven": final_guven,
            }
        )

    return sonuc
