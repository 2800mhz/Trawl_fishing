"""Bio varlık araştırması (web/link/mention) ve gerçekçi insan/güven kalibrasyonu."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any
from urllib.parse import quote_plus

import requests
from bs4 import BeautifulSoup

import db
from modules import bio_parser, cross_signal, profil

WEB_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
}

ACIK_KISALTMA_RE = re.compile(r"\b([A-ZÇĞİÖŞÜ]{2,6})\b")
BILINEN_GENEL_KISALTMALAR = {
    "TR", "TC", "DM", "PR", "CEO", "CTO", "CFO", "COO", "HR", "AI", "ML", "UI", "UX",
    "IG", "FB", "YT", "X", "TV", "DJ", "MC", "VIP", "VS", "OK", "NO", "YES", "PM", "AM",
    "NYC", "LA", "UK", "USA", "EU", "DE", "NL", "FR", "IT", "ES", "B2B", "B2C", "NFT",
}


def duckduckgo_ara(sorgu: str, max_sonuc: int = 3) -> list[dict[str, str]]:
    """DuckDuckGo HTML üzerinden hafif, cache'li web araması yapar."""

    temiz_sorgu = (sorgu or "").strip()
    if not temiz_sorgu or len(temiz_sorgu) < 3:
        return []

    cache_yolu = profil.intel_cache() / f"ddg_{hashlib.md5(temiz_sorgu.encode('utf-8')).hexdigest()}.json"
    if cache_yolu.exists():
        try:
            veri = json.loads(cache_yolu.read_text(encoding="utf-8"))
            if isinstance(veri, list):
                return veri[:max_sonuc]
        except (json.JSONDecodeError, OSError):
            pass

    sonuclar: list[dict[str, str]] = []
    try:
        url = f"https://html.duckduckgo.com/html/?q={quote_plus(temiz_sorgu)}"
        resp = requests.get(url, headers=WEB_HEADERS, timeout=8)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        for item in soup.select(".result")[:max_sonuc]:
            baslik_el = item.select_one(".result__a")
            ozet_el = item.select_one(".result__snippet")
            baslik = baslik_el.get_text(" ", strip=True) if baslik_el else ""
            ozet = ozet_el.get_text(" ", strip=True) if ozet_el else ""
            href = baslik_el.get("href", "") if baslik_el else ""
            if baslik or ozet:
                sonuclar.append({"baslik": baslik, "ozet": ozet[:320], "url": str(href)})
    except Exception as exc:
        db.log_yaz("UYARI", "bio_intel", f"Web araması başarısız ({temiz_sorgu[:40]}): {exc}")
        return []

    if sonuclar:
        try:
            cache_yolu.write_text(json.dumps(sonuclar, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return sonuclar[:max_sonuc]


def _linktree_alt_linkler(url: str) -> list[str]:
    """Linktree/Beacons gibi sayfalardan alt profil linklerini çıkarır."""

    try:
        resp = requests.get(url, headers=WEB_HEADERS, timeout=10)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        hedefler: list[str] = []
        for a in soup.find_all("a", href=True):
            href = str(a["href"]).strip()
            if href.startswith("http") and not any(
                x in href.lower() for x in ("linktr.ee", "beacons.ai", "cookie", "privacy", "terms")
            ):
                if href not in hedefler:
                    hedefler.append(href)
        return hedefler[:10]
    except Exception:
        return []


def varlik_arastir(
    bio: str | None,
    external_url: str | None = None,
    client: Any | None = None,
    web_arastirma: bool = True,
) -> dict[str, Any]:
    """Bio içindeki okul, ayet, replik, @mention ve linkleri ayrıştırıp araştırır."""

    varliklar = bio_parser.parse_detayli(bio, external_url=external_url)
    arastirma: dict[str, Any] = {
        "dini_bulgular": [],
        "alinti_bulgular": [],
        "bilinmeyen_kisaltmalar": [],
        "mention_profilleri": [],
        "link_ozetleri": [],
    }

    metin = (bio or "").strip()

    # 1. Bilinmeyen büyük harfli kısaltmaları tespit et ve araştır
    bilinen_okul_ve_bolum = set(bio_parser.OKUL_KISALTMA_SOZLUK.keys()) | set(bio_parser.BOLUM_KISALTMA_SOZLUK.keys())
    kisaltma_adaylari: list[str] = []
    for m in ACIK_KISALTMA_RE.finditer(metin):
        token = m.group(1)
        kucuk = bio_parser._turkce_kucuk(token)
        if token not in BILINEN_GENEL_KISALTMALAR and kucuk not in bilinen_okul_ve_bolum:
            if token not in kisaltma_adaylari:
                kisaltma_adaylari.append(token)

    if web_arastirma:
        for kisaltma in kisaltma_adaylari[:2]:
            bulgu = duckduckgo_ara(f"{kisaltma} nedir üniversite bölüm topluluk", max_sonuc=2)
            if bulgu:
                arastirma["bilinmeyen_kisaltmalar"].append({"kisaltma": kisaltma, "sonuclar": bulgu})

        # 2. Dini referans / ayet araştırması
        for ref in varliklar.get("dini_referanslar", [])[:2]:
            if any(ch.isdigit() for ch in ref) or len(ref) >= 6:
                bulgu = duckduckgo_ara(f'"{ref}" ayet meali anlamı', max_sonuc=2)
                if bulgu:
                    arastirma["dini_bulgular"].append({"referans": ref, "sonuclar": bulgu})

        # 3. Alıntı / film repliği / şarkı sözü araştırması
        for alinti in varliklar.get("alinti_adaylari", [])[:2]:
            temiz_alinti = alinti.strip(" \"'“”«»")
            if len(temiz_alinti) >= 10:
                bulgu = duckduckgo_ara(f'"{temiz_alinti[:90]}" kim söyledi film kitap şarkı', max_sonuc=2)
                if bulgu:
                    arastirma["alinti_bulgular"].append({"alinti": temiz_alinti, "sonuclar": bulgu})

    # 4. Etiketlenmiş @mention profillerini kontrol et (önce lokal DB, yoksa opsiyonel IG client)
    for mention in varliklar.get("mentions", [])[:4]:
        m_user = mention["username"]
        kayitli = db.kullanici_al(m_user)
        if kayitli:
            arastirma["mention_profilleri"].append({
                "username": m_user,
                "baglam": mention["baglam"],
                "full_name": kayitli.get("full_name") or "",
                "bio": (kayitli.get("bio") or "")[:200],
                "kaynak": "lokal_db",
            })
        elif client is not None:
            try:
                info = client.user_info_by_username(m_user)
                arastirma["mention_profilleri"].append({
                    "username": m_user,
                    "baglam": mention["baglam"],
                    "full_name": getattr(info, "full_name", "") or "",
                    "bio": (getattr(info, "biography", "") or "")[:200],
                    "kaynak": "instagram",
                })
            except Exception:
                arastirma["mention_profilleri"].append({
                    "username": m_user,
                    "baglam": mention["baglam"],
                    "full_name": "",
                    "bio": "",
                    "kaynak": "erisim_yok",
                })

    # 5. Harici link içeriklerini özetle
    for link_obj in varliklar.get("linkler", [])[:2]:
        url = link_obj["url"]
        if any(x in url.lower() for x in ("instagram.com", "ig.me")):
            continue
        icerik = cross_signal.bio_link_scrape(url)
        alt_linkler = _linktree_alt_linkler(url) if any(x in url.lower() for x in ("linktr.ee", "beacons.ai", "taplink.cc")) else []
        arastirma["link_ozetleri"].append({
            "platform": link_obj["platform"],
            "url": url,
            "title": icerik.get("title", ""),
            "description": icerik.get("description", ""),
            "alt_linkler": alt_linkler,
            "hata": icerik.get("hata", ""),
        })

    return {"varliklar": varliklar, "arastirma": arastirma}


# ------------------------------ Güven & İnsan Sınıflandırma Kalibrasyonu ------------------------------


def _guven_sinirla(deger: Any) -> float:
    try:
        return max(0.0, min(1.0, float(deger if deger is not None else 0.0)))
    except (TypeError, ValueError):
        return 0.0


def kalibre_et(
    vlm_sonuc: dict[str, Any],
    kullanici: dict[str, Any],
) -> dict[str, Any]:
    """VLM çıktısını isim, bio, profil fotoğrafı tipi ve hesap metrikleriyle kalibre eder."""

    full_name = kullanici.get("full_name") or ""
    username = kullanici.get("username") or ""
    bio = kullanici.get("bio") or ""
    is_business = bool(kullanici.get("is_business"))
    is_verified = bool(kullanici.get("is_verified"))
    follower_count = int(kullanici.get("follower_count") or 0)
    following_count = int(kullanici.get("following_count") or 0)

    isim_sig = bio_parser.isim_sinyali(full_name, username)
    isim_cinsiyet = isim_sig["isim_cinsiyet"]
    sayfa_ipucu = isim_sig["sayfa_marka_ipucu"]

    cinsiyet = vlm_sonuc.get("cinsiyet") or "belirsiz"
    cinsiyet_guven = float(vlm_sonuc.get("cinsiyet_guven") or 0.0)
    yas_araligi = vlm_sonuc.get("yas_araligi") or "belirsiz"
    yas_guven = float(vlm_sonuc.get("yas_guven") or 0.0)
    pp_tipi = vlm_sonuc.get("pp_tipi") or "belirsiz"
    hesap_tipi = vlm_sonuc.get("hesap_tipi") or "belirsiz"
    hesap_tipi_guven = _guven_sinirla(vlm_sonuc.get("hesap_tipi_guven"))
    gerceklik_skoru = float(vlm_sonuc.get("gerceklik_skoru") or 0.5)

    nedenler: list[str] = []

    # 1. Hesap tipi & gerçeklik skoru kalibrasyonu
    if is_business or sayfa_ipucu or pp_tipi == "logo_metin":
        if hesap_tipi in ("belirsiz", "gercek_kisi") and (is_business or pp_tipi == "logo_metin"):
            hesap_tipi = "isletme_marka" if is_business else "tema_sayfasi"
        if hesap_tipi in ("isletme_marka", "tema_sayfasi"):
            hesap_tipi_guven = max(hesap_tipi_guven, 0.85)
        gerceklik_skoru = min(gerceklik_skoru, 0.40)
        nedenler.append("İşletme/marka veya logo/sayfa sinyali mevcut")

    if pp_tipi == "tek_kisi_yuz" and not sayfa_ipucu and not is_business:
        if hesap_tipi == "belirsiz":
            hesap_tipi = "gercek_kisi"
        if hesap_tipi == "gercek_kisi":
            hesap_tipi_guven = max(hesap_tipi_guven, 0.70)
        gerceklik_skoru = max(gerceklik_skoru, 0.72)
        nedenler.append("Profil fotoğrafında tek gerçek kişi yüzü tespit edildi")
    elif pp_tipi in ("nesne_manzara", "cizim_anime", "bos_varsayilan"):
        gerceklik_skoru = min(gerceklik_skoru, 0.55)
        nedenler.append(f"Profil fotoğrafı gerçek kişi yüzü değil ({pp_tipi})")

    if isim_sig["gercek_isim_olasiligi"] == "yuksek":
        gerceklik_skoru = min(0.98, gerceklik_skoru + 0.12)
        nedenler.append(f"Gerçek kişi ismi saptandı ({', '.join(isim_sig['eslesen_isimler'])})")

    if is_verified:
        gerceklik_skoru = max(gerceklik_skoru, 0.85)
        nedenler.append("Doğrulanmış hesap")

    # Bot / spam sinyali
    if following_count > 1500 and follower_count < 150 and not bio.strip():
        hesap_tipi = "bot_supheli"
        hesap_tipi_guven = max(hesap_tipi_guven, 0.85)
        gerceklik_skoru = min(gerceklik_skoru, 0.25)
        nedenler.append("Yüksek takip / düşük takipçi ve boş bio (bot/spam şüphesi)")

    # 2. Cinsiyet güveni kalibrasyonu
    if hesap_tipi in ("isletme_marka", "tema_sayfasi", "bot_supheli", "bos_profil"):
        cinsiyet = "belirsiz"
        cinsiyet_guven = min(cinsiyet_guven, 0.25)
        nedenler.append("Bireysel kişi hesabı olmadığı için cinsiyet belirsiz tutuldu")
    else:
        if pp_tipi in ("nesne_manzara", "logo_metin", "cizim_anime", "bos_varsayilan", "belirsiz"):
            if isim_cinsiyet in ("kadin", "erkek"):
                # Görsel yok/belirsiz ama isim net
                cinsiyet = isim_cinsiyet
                cinsiyet_guven = min(max(cinsiyet_guven, 0.62), 0.76)
                nedenler.append(f"Görsel yetersiz ({pp_tipi}); cinsiyet yalnızca isim sinyaline dayalı ({isim_cinsiyet})")
            else:
                cinsiyet_guven = min(cinsiyet_guven, 0.40)
                if cinsiyet_guven < 0.35:
                    cinsiyet = "belirsiz"
                nedenler.append("Görsel ve isimde yeterli cinsiyet kanıtı yok")
        elif pp_tipi == "tek_kisi_yuz":
            if isim_cinsiyet == cinsiyet and cinsiyet in ("kadin", "erkek"):
                cinsiyet_guven = min(0.97, max(cinsiyet_guven, 0.86))
                nedenler.append("Görsel ve isim sinyali birbiriyle tutarlı")
            elif isim_cinsiyet in ("kadin", "erkek") and cinsiyet in ("kadin", "erkek") and isim_cinsiyet != cinsiyet:
                cinsiyet_guven = min(cinsiyet_guven, 0.52)
                nedenler.append(f"Çelişki: görsel={cinsiyet}, isim={isim_cinsiyet} (güven düşürüldü)")
            else:
                cinsiyet_guven = min(cinsiyet_guven, 0.84)

        if pp_tipi in ("nesne_manzara", "logo_metin", "cizim_anime", "bos_varsayilan"):
            yas_guven = min(yas_guven, 0.35)
            if yas_guven < 0.30 and not re.search(r"\b(1[5-9]|2[0-9]|3[0-5])\b", bio):
                yas_araligi = "belirsiz"

    gerekce_vlm = (vlm_sonuc.get("siniflandirma_gerekcesi") or "").strip()
    birlesik_gerekce = " | ".join(nedenler)
    if gerekce_vlm:
        birlesik_gerekce = f"{gerekce_vlm} — [{birlesik_gerekce}]" if birlesik_gerekce else gerekce_vlm

    return {
        "cinsiyet": cinsiyet,
        "cinsiyet_guven": round(max(0.0, min(1.0, cinsiyet_guven)), 3),
        "yas_araligi": yas_araligi,
        "yas_guven": round(max(0.0, min(1.0, yas_guven)), 3),
        "hesap_tipi": hesap_tipi,
        "hesap_tipi_guven": round(hesap_tipi_guven, 3),
        "pp_tipi": pp_tipi,
        "gerceklik_skoru": round(max(0.0, min(1.0, gerceklik_skoru)), 3),
        "siniflandirma_gerekcesi": birlesik_gerekce,
    }
