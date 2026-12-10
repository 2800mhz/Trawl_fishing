"""Caption embedding + KMeans segment kümeleme."""

from __future__ import annotations

import re
from collections import Counter
from typing import Any

import db

SEGMENTLER = ["moda", "spor", "muzik", "seyahat", "yemek", "teknoloji", "sanat", "gece_hayati"]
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
    "ben",
    "sen",
    "biz",
    "siz",
    "var",
    "yok",
}

SEGMENT_ESLEME: dict[str, list[str]] = {
    "moda": ["moda", "kıyafet", "ayakkabı", "shopping", "style", "fashion", "kombin", "elbise", "çanta", "mont"],
    "spor": ["spor", "koşu", "gym", "fitness", "futbol", "basketbol", "hiking", "yoga", "antrenman", "fitness"],
    "muzik": ["müzik", "muzik", "concert", "konser", "song", "şarkı", "piano", "gitar", "album", "albüm"],
    "seyahat": ["seyahat", "travel", "tatil", "plaj", "beach", "mountain", "dağ", "otel", "uçak", "tur", "koy"],
    "yemek": ["yemek", "food", "restaurant", "restoran", "kafe", "cafe", "cheese", "pizza", "burger", "kahvaltı"],
    "teknoloji": ["teknoloji", "technology", "ai", "python", "code", "yazılım", "software", "telefon", "iphone", "android"],
    "sanat": ["sanat", "art", "resim", "müze", "museum", "tiyatro", "film", "fotoğraf", "stüdyo", "tasarım"],
    "gece_hayati": ["gece", "night", "bar", "party", "parti", "kulüp", "club", "kokteyl", "drink", "meyhane"],
}


def _kelimeler(metin: str) -> list[str]:
    kelimeler = re.findall(r"[\wçğıöşüÇĞİÖŞÜ']+", (metin or "").lower())
    return [k.strip("'") for k in kelimeler if len(k.strip("'")) > 2 and k.strip("'") not in STOP_KELIMELER]


def _segment_bul(metin: str) -> str:
    kelimeler = set(_kelimeler(metin))
    puanlar = {segment: 0 for segment in SEGMENTLER}
    for segment, anahtarlar in SEGMENT_ESLEME.items():
        for anahtar in anahtarlar:
            if anahtar.lower() in kelimeler or anahtar.lower() in (metin or "").lower():
                puanlar[segment] += 1
    en_iyi = max(puanlar, key=puanlar.get)
    return en_iyi if puanlar[en_iyi] > 0 else "sanat"


def _etiket_bul(kume_metinleri: list[str]) -> str:
    sayac = Counter(kelime for metin in kume_metinleri for kelime in _kelimeler(metin))
    top_kelimeler = [kelime for kelime, _ in sayac.most_common(12)]
    birlesik = " ".join(top_kelimeler + kume_metinleri[:3])
    segment = _segment_bul(birlesik)
    return segment if segment in SEGMENTLER else SEGMENTLER[0]


def _kullanici_belgeleri() -> list[tuple[str, str]]:
    kullanicilar = db.kullanici_listele({"follow_status": "kabul"})
    if not kullanicilar:  # panelde test için sınıflandırılmışlara düş
        kullanicilar = db.kullanici_listele()
    belgeler: list[tuple[str, str]] = []
    for kullanici in kullanicilar:
        username = kullanici["username"]
        postlar = db.tum_postlar(username, limit=1000)
        captions = [(p.get("caption") or "").strip() for p in postlar if (p.get("caption") or "").strip()]
        if captions:
            belgeler.append((username, " ".join(captions)))
    return belgeler


def segment_uret() -> list[dict[str, Any]]:
    """Kabul edenlerin caption'larını embed et, KMeans(k=8) kümele, segment etiketle."""

    belgeler = _kullanici_belgeleri()
    if not belgeler:
        return []

    usernames = [u for u, _ in belgeler]
    metinler = [m for _, m in belgeler]
    atama: dict[str, list[tuple[int, float]]] = {}

    if len(belgeler) < len(SEGMENTLER):
        # Az veride KMeans k>N çalışmaz; anahtar kelime fallback'i kullan.
        kayitlar = [(u, _segment_bul(metin), 1.0) for u, metin in belgeler]
    else:
        try:
            import numpy as np
            from sentence_transformers import SentenceTransformer
            from sklearn.cluster import KMeans

            model = SentenceTransformer("emrecan/bert-base-turkish-cased-mean-nli-stsb-tr")
            embeddings = model.encode(metinler, normalize_embeddings=True)
            k = len(SEGMENTLER)
            kmeans = KMeans(n_clusters=k, random_state=42, n_init=10)
            kmeans.fit(embeddings)

            kume_metinleri: dict[int, list[str]] = {i: [] for i in range(k)}
            for metin, kume in zip(metinler, kmeans.labels_):
                kume_metinleri[int(kume)].append(metin)
            kume_etiketleri = {kume: _etiket_bul(kume_metinleri.get(kume, [])) for kume in range(k)}

            # Etiket çakışmalarını sabit segment listesinden en iyi boş etikete çöz.
            kayitlar = []
            for idx, username in enumerate(usernames):
                kume = int(kmeans.labels_[idx])
                segment = kume_etiketleri.get(kume, _segment_bul(metinler[idx]))
                kayitlar.append((username, segment, 1.0))
        except Exception as exc:
            db.log_yaz("UYARI", "analyzer", f"Embedding/KMeans çalışmadı; anahtar kelime fallback kullanılıyor: {exc}")
            kayitlar = [(u, _segment_bul(metin), 1.0) for u, metin in belgeler]

    db.segmentler_temizle()
    db.segmentler_yaz(kayitlar)
    db.log_yaz("INFO", "analyzer", f"Segment üretimi tamamlandı: {len(kayitlar)} kullanıcı.")
    return [{"username": u, "segment": s, "skor": skor} for u, s, skor in kayitlar]
