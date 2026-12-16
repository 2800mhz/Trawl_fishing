"""Post, bio ve konum sinyallerinden çapraz OSINT üretir."""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timezone
from typing import Any

import requests
from bs4 import BeautifulSoup

import db
from modules import profil
from modules.bio_parser import SEHIR_DESENI

EMOJI_DESENI = re.compile(
    "[\U0001f300-\U0001faff\U00002600-\U000027bf\U0001f1e6-\U0001f1ff]"
)
HASHTAG_DESENI = re.compile(r"#(\w+)", re.UNICODE)
STOP_KELIMELER = {
    "ve",
    "bir",
    "bu",
    "da",
    "de",
    "için",
    "ile",
    "mi",
    "mı",
    "mu",
    "mü",
    "çok",
    "daha",
    "gibi",
    "ama",
    "ki",
    "the",
    "and",
    "for",
    "with",
    "you",
    "this",
    "that",
    "from",
}


def _json_liste(deger: Any) -> list[str]:
    if not deger:
        return []
    if isinstance(deger, list):
        return [str(x).strip().lower().lstrip("#") for x in deger if str(x).strip()]
    if isinstance(deger, str):
        try:
            okunan = json.loads(deger)
            if isinstance(okunan, list):
                return [str(x).strip().lower().lstrip("#") for x in okunan if str(x).strip()]
        except json.JSONDecodeError:
            return [x.strip().lower().lstrip("#") for x in deger.split(",") if x.strip()]
    return []


def _tarih(deger: Any) -> datetime | None:
    if isinstance(deger, datetime):
        dt = deger
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    if not deger:
        return None
    metin = str(deger).replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(metin)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%Y-%m-%dT%H:%M:%S"):
            try:
                return datetime.strptime(str(deger), fmt)
            except ValueError:
                continue
    return None


def _hashtagler(post: dict[str, Any]) -> list[str]:
    kayitli = _json_liste(post.get("hashtags"))
    if kayitli:
        return kayitli
    caption = post.get("caption") or ""
    return [m.lower() for m in HASHTAG_DESENI.findall(caption)]


def _emoji_imzasi(captions: list[str]) -> list[dict[str, Any]]:
    sayac = Counter(emoji for caption in captions for emoji in EMOJI_DESENI.findall(caption))
    return [{"emoji": emoji, "sayi": sayi} for emoji, sayi in sayac.most_common(10)]


def _dil_orani(captions: list[str]) -> dict[str, float]:
    gecerli = [c.strip() for c in captions if c and len(c.strip()) >= 3]
    if not gecerli:
        return {"tr": 0.0, "en": 0.0, "other": 0.0}
    try:
        from langdetect import DetectorFactory, detect

        DetectorFactory.seed = 0
    except Exception:
        return {"tr": 0.0, "en": 0.0, "other": 1.0}

    sayac = Counter()
    for caption in gecerli:
        try:
            dil = detect(caption)
            sayac["tr" if dil == "tr" else "en" if dil == "en" else "other"] += 1
        except Exception:
            sayac["other"] += 1
    toplam = sum(sayac.values()) or 1
    return {dil: round(sayac.get(dil, 0) / toplam, 3) for dil in ("tr", "en", "other")}


def _konum_ipleri(postlar: list[dict[str, Any]], captions: list[str]) -> list[dict[str, Any]]:
    sayac = Counter()
    for post in postlar:
        konum = post.get("location")
        if konum:
            sayac[str(konum).strip()] += 1
    for caption in captions:
        for sehir in SEHIR_DESENI.findall(caption.lower()):
            sayac[sehir.lower()] += 1
    return [{"konum": konum, "sayi": sayi} for konum, sayi in sayac.most_common(10)]


def bio_link_scrape(url: str) -> dict[str, str]:
    """Bio link içeriğini basit requests + BeautifulSoup ile çeker."""

    if not url or not re.match(r"^https?://", url, re.IGNORECASE):
        return {"hata": "Geçersiz veya boş bağlantı."}

    cache = profil.link_cache() / f"{hashlib.md5(url.encode()).hexdigest()}.json"
    if cache.exists():
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass

    try:
        response = requests.get(url, timeout=15, headers={"User-Agent": "Mozilla/5.0"})
        response.raise_for_status()
        if response.encoding == "ISO-8859-1":
            response.encoding = response.apparent_encoding
        soup = BeautifulSoup(response.text, "lxml")

        title = soup.title.string.strip() if soup.title and soup.title.string else ""
        aciklama_etiketi = soup.find("meta", attrs={"name": "description"}) or soup.find(
            "meta", attrs={"property": "og:description"}
        )
        description = ""
        if aciklama_etiketi and aciklama_etiketi.get("content"):
            description = str(aciklama_etiketi.get("content", "")).strip()

        metin = soup.get_text(" ", strip=True)[:2000]
        data = {"title": title, "description": description, "text": metin}
        if not title and not description and not metin:
            db.log_yaz("UYARI", "bio_link", f"Bağlantı içeriği boş döndü: {url}")
        cache.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return data
    except Exception as exc:
        db.log_yaz("HATA", "bio_link", f"Bağlantı okunamadı: {url} - {exc}")
        return {"hata": str(exc)}


def calistir(username: str) -> dict[str, Any]:
    """Tüm cross-signal alanlarını üretip `kullanicilar` tablosuna yazar."""

    username = (username or "").strip().lstrip("@").lower()
    kullanici = db.kullanici_al(username) or {}
    postlar = db.tum_postlar(username, limit=1000)
    captions = [(p.get("caption") or "").strip() for p in postlar if (p.get("caption") or "").strip()]

    hashtag_sayaci = Counter(tag for post in postlar for tag in _hashtagler(post))
    top_hashtagler = [{"hashtag": tag, "sayi": sayi} for tag, sayi in hashtag_sayaci.most_common(10)]

    saatler = [0] * 24
    gunler = [0] * 7
    for post in postlar:
        taken_at = _tarih(post.get("taken_at") or post.get("cekilme_ts"))
        if not taken_at:
            continue
        saatler[taken_at.hour] += 1
        gunler[taken_at.weekday()] += 1

    konum_ipuclari = _konum_ipleri(postlar, captions)
    dil_orani = _dil_orani(captions)
    emoji_imzasi = _emoji_imzasi(captions)

    bio_link_icerik: dict[str, Any] = {}
    external_url = (kullanici.get("external_url") or "").strip()
    if external_url:
        bio_link_icerik = bio_link_scrape(external_url)
    else:
        bio_link_icerik = {}

    alanlar = {
        "top_hashtagler": json.dumps(top_hashtagler, ensure_ascii=False),
        "aktif_saatler": json.dumps(saatler, ensure_ascii=False),
        "aktif_gunler": json.dumps(gunler, ensure_ascii=False),
        "emoji_imzasi": json.dumps(emoji_imzasi, ensure_ascii=False),
        "dil_orani": json.dumps(dil_orani, ensure_ascii=False),
        "bio_link_icerik": json.dumps(bio_link_icerik, ensure_ascii=False),
        "konum_ipuclari": json.dumps(konum_ipuclari, ensure_ascii=False),
    }

    db.kullanici_upsert({"username": username, **alanlar})
    db.log_yaz("INFO", "cross_signal", f"{username}: cross-signal üretildi ({len(postlar)} post).")
    return {**alanlar, "post_sayisi": len(postlar), "caption_sayisi": len(captions)}
