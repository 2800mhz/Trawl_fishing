"""Akıllı keşif, post skorlama, co-occurrence, yorumcu toplama ve benzersiz limit (v2)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import db
from modules import discovery


def _taken_dt(media: Any) -> datetime | None:
    dt = getattr(media, "taken_at", None)
    if isinstance(dt, datetime):
        return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    return None


def post_skoru_hesapla(media: Any, follower_count: int) -> float:
    """`post_skoru = (like_count / follower_count) * tazelik_çarpanı * tip_ağırlığı`."""

    like_count = int(getattr(media, "like_count", 0) or 0)
    fc = max(1, int(follower_count or 1))
    oran = like_count / fc

    # Anormal düşük (shadowban) veya anormal yüksek (bot) postları düşür
    if follower_count >= 100 and (oran < 0.0005 or oran > 0.80):
        return 0.0

    dt = _taken_dt(media)
    tazelik = 1.0
    if dt is not None:
        yas_gun = (datetime.now(timezone.utc) - dt).total_seconds() / 86400.0
        tazelik = 1.5 if yas_gun <= 7 else (1.0 if yas_gun <= 30 else 0.5)

    mtype = int(getattr(media, "media_type", 1) or 1)
    tip_agirligi = 1.2 if mtype == 8 else (0.9 if mtype == 2 else 1.0)

    return round(oran * tazelik * tip_agirligi, 6)


def akilli_post_sec(
    medias: list[Any],
    follower_count: int,
    hedef_adet: int = 5,
    son_48_saat: bool = False,
) -> list[Any]:
    """Bilgi değeri en yüksek N postu seçer (opsiyonel 48 saat tazelik filtresiyle)."""

    adaylar = list(medias)
    if son_48_saat:
        esik = datetime.now(timezone.utc) - timedelta(hours=48)
        taze = [m for m in adaylar if (_taken_dt(m) or esik) >= esik]
        if taze:
            adaylar = taze

    skorlu = sorted(
        adaylar,
        key=lambda m: post_skoru_hesapla(m, follower_count),
        reverse=True,
    )
    return skorlu[: max(1, int(hedef_adet))]


def sayfa_tara_v2(
    client: Any,
    sayfa_username: str,
    post_sayisi: int = 5,
    yorumcu_topla: bool = False,
    son_48_saat: bool = False,
    ilerleme_callback: Callable[[int, int, str], None] | None = None,
) -> dict[str, Any]:
    """v2 Akıllı Keşif: akıllı post seçimi, benzersiz günlük limit, co-occurrence ve yorumcular."""

    sayfa = discovery._username(sayfa_username)
    if not sayfa:
        raise ValueError("Hedef sayfa username boş olamaz.")

    hedef_kayit = next((h for h in db.hedef_listele() if h.get("username") == sayfa), None)
    gunluk_limit = discovery.etkin_gunluk_limit((hedef_kayit or {}).get("gunluk_liker_limit"))
    bugun_benzersiz = db.liker_gunluk_benzersiz_sayisi(sayfa)
    if bugun_benzersiz >= gunluk_limit:
        raise RuntimeError(f"Günlük benzersiz liker limiti doldu: {bugun_benzersiz}/{gunluk_limit}.")

    info = client.user_info_by_username(sayfa)
    uid = getattr(info, "pk", None) or getattr(info, "id", None)
    follower_count = int(getattr(info, "follower_count", 0) or 0)

    cekilecek_havuz = max(int(post_sayisi) * 3, 12)
    medias, hatalar = discovery._user_medias_al(client, uid, cekilecek_havuz)
    secilenler = akilli_post_sec(medias, follower_count, hedef_adet=post_sayisi, son_48_saat=son_48_saat)

    eklenen_liker = 0
    eklenen_yorumcu = 0
    toplam = len(secilenler)

    for idx, media in enumerate(secilenler, start=1):
        if db.liker_gunluk_benzersiz_sayisi(sayfa) >= gunluk_limit:
            hatalar.append("Günlük benzersiz liker limitine ulaşıldı.")
            break
        media_id = str(getattr(media, "pk", None) or getattr(media, "id", ""))
        if not media_id:
            continue

        if ilerleme_callback:
            ilerleme_callback(idx, toplam, f"Akıllı post {idx}/{toplam} likerleri çekiliyor...")

        try:
            likers = client.media_likers(media_id)
            kalan = max(0, gunluk_limit - db.liker_gunluk_benzersiz_sayisi(sayfa))
            liker_kayitlari = [
                (getattr(u, "username", ""), sayfa, media_id)
                for u in (likers or [])[:kalan]
                if getattr(u, "username", "")
            ]
            eklenen_liker += db.liker_ekle_toplu(liker_kayitlari)
        except Exception as exc:
            hatalar.append(f"Liker hatası ({media_id}): {exc}")

        if yorumcu_topla and hasattr(client, "media_comments"):
            try:
                if ilerleme_callback:
                    ilerleme_callback(idx, toplam, f"Post {idx}/{toplam} yorumcuları çekiliyor...")
                comments = client.media_comments(media_id, amount=100)
                yorum_kayitlari = [
                    (
                        getattr(getattr(c, "user", None), "username", ""),
                        media_id,
                        sayfa,
                        getattr(c, "text", "") or "",
                    )
                    for c in (comments or [])[:100]
                    if getattr(getattr(c, "user", None), "username", "")
                ]
                eklenen_yorumcu += db.yorumcu_ekle_toplu(yorum_kayitlari)
            except Exception as exc:
                hatalar.append(f"Yorumcu hatası ({media_id}): {exc}")

        if idx < toplam:
            discovery._sleep(discovery.POST_ARASI_SLEEP)

    guncellenen_co = db.liker_co_occurrence_guncelle()
    db.hedef_son_tarama(sayfa)
    db.log_yaz(
        "INFO",
        "discovery_v2",
        f"{sayfa}: secilen_post={len(secilenler)}, liker={eklenen_liker}, yorumcu={eklenen_yorumcu}, co_guncelleme={guncellenen_co}",
    )
    return {
        "username": sayfa,
        "post_sayisi": len(secilenler),
        "cekilen_liker": eklenen_liker,
        "cekilen_yorumcu": eklenen_yorumcu,
        "co_occurrence_guncellenen": guncellenen_co,
        "hatalar": hatalar,
    }
