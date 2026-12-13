"""Hedef meme sayfalarından likerleri toplar."""

from __future__ import annotations

import random
import time
from typing import Any, Callable

import db
from config import (
    GUNLUK_LIKER_LIMIT,
    LIKER_SLEEP,
    SAYFA_SLEEP,
)

POST_ARASI_SLEEP = (LIKER_SLEEP[0] / 10, LIKER_SLEEP[1] / 10)


def _username(username: str) -> str:
    return (username or "").strip().lstrip("@").lower()


def _sleep(aralik: tuple[float, float]) -> None:
    time.sleep(random.uniform(*aralik))


def etkin_gunluk_limit(gunluk_limit: int | None = None) -> int:
    """Hedef sayfa için geçerli günlük liker limitini döner (0/None = config varsayılanı)."""

    try:
        deger = int(gunluk_limit or 0)
    except (TypeError, ValueError):
        deger = 0
    return deger if deger > 0 else int(GUNLUK_LIKER_LIMIT)


def _user_medias_al(client: Any, uid: Any, amount: int) -> tuple[list[Any], list[str]]:
    """Instagrapi sürüm/akış farklarına karşı birkaç post okuma yöntemi dener."""

    hatalar: list[str] = []
    istek_miktari = max(1, amount)
    # Bazı Instagram cevapları küçük `count` değerlerinde boş dönüyor;
    # daha büyük paket çekip istenen N kadarını kes.
    api_istek_miktari = max(istek_miktari, 12)

    def dene(metot_adi: str, call) -> list[Any]:
        try:
            sonuc = call()
            liste = list(sonuc.values()) if isinstance(sonuc, dict) else list(sonuc or [])
            return liste
        except Exception as exc:
            hatalar.append(f"{metot_adi}: {exc}")
            db.log_yaz("UYARI", "discovery", f"Post okuma fallback hatası ({metot_adi}): {exc}")
            return []

    methodlar = [
        ("user_medias", lambda: client.user_medias(uid, amount=api_istek_miktari)),
    ]
    if hasattr(client, "user_medias_v1"):
        methodlar.append(("user_medias_v1", lambda: client.user_medias_v1(uid, amount=api_istek_miktari)))
    if hasattr(client, "user_medias_gql"):
        methodlar.append(("user_medias_gql", lambda: client.user_medias_gql(uid, amount=api_istek_miktari)))
    if hasattr(client, "user_medias_paginated_gql"):
        methodlar.append(
            (
                "user_medias_paginated_gql",
                lambda: client.user_medias_paginated_gql(uid, api_istek_miktari, 1, end_cursor=None)[0],
            )
        )
    if hasattr(client, "user_medias_paginated"):
        methodlar.append(
            (
                "user_medias_paginated",
                lambda: client.user_medias_paginated(uid, api_istek_miktari, end_cursor=None)[0],
            )
        )

    for metot_adi, call in methodlar:
        medyalar = dene(metot_adi, call)
        if medyalar:
            return medyalar[:istek_miktari], []
    return [], hatalar


def sayfa_diagnostik(client: Any, sayfa_username: str, post_sayisi: int = 1) -> dict[str, Any]:
    """Tek sayfanın neden boş döndüğünü kişisel veri basmadan teşhis eder."""

    sayfa_username = _username(sayfa_username)
    sonuc: dict[str, Any] = {"username": sayfa_username, "hatalar": []}
    try:
        session_ok = bool(client.get_timeline_feed())
        sonuc["session_dogrulama"] = session_ok
    except Exception as exc:
        sonuc["session_dogrulama"] = False
        sonuc["hatalar"].append(f"session doğrulama hatası: {exc}")

    try:
        profil = client.user_info_by_username(sayfa_username)
        uid = getattr(profil, "pk", None) or getattr(profil, "id", None) or client.user_id_from_username(sayfa_username)
        sonuc.update(
            {
                "kullanici_id_alindi": bool(uid),
                "is_private": bool(getattr(profil, "is_private", False)),
                "media_count": int(getattr(profil, "media_count", 0) or 0),
                "is_verified": bool(getattr(profil, "is_verified", False)),
            }
        )
    except Exception as exc:
        sonuc["hatalar"].append(f"profil bilgisi hatası: {exc}")
        return sonuc

    try:
        medyalar, post_hatalari = _user_medias_al(client, uid, max(1, int(post_sayisi or 1)))
        sonuc["donen_post_sayisi"] = len(medyalar)
        sonuc["hatalar"].extend(post_hatalari)
    except Exception as exc:
        sonuc["hatalar"].append(f"post teşhis hatası: {exc}")
    return sonuc


def sayfa_tara(
    client: Any,
    sayfa_username: str,
    post_sayisi: int,
    ilerleme_callback: Callable[[int, int, str], None] | None = None,
    gunluk_limit: int | None = None,
) -> dict[str, Any]:
    """
    Hedef sayfanın son N postundan tüm likerleri çeker ve `likerler` tablosuna yazar.

    `gunluk_limit` verilmezse/0 ise `config.GUNLUK_LIKER_LIMIT` kullanılır; limit her
    hedef sayfa için ayrı sayılır.

    Returns:
        {"cekilen_liker": N, "post_sayisi": M, "hatalar": [...], ...}
    """

    sayfa_username = _username(sayfa_username)
    if not sayfa_username:
        raise ValueError("Sayfa kullanıcı adı boş olamaz.")
    post_sayisi = max(1, int(post_sayisi or 1))
    limit = etkin_gunluk_limit(gunluk_limit)
    limit_doldu = False

    if db.liker_gunluk_sayisi(sayfa_username) >= limit:
        mesaj = (
            f"{sayfa_username}: Günlük liker limiti doldu "
            f"({db.liker_gunluk_sayisi(sayfa_username)}/{limit}); bu sayfa atlandı."
        )
        db.log_yaz("UYARI", "discovery", mesaj)
        return {
            "cekilen_liker": 0,
            "eklenen_kayit": 0,
            "post_sayisi": 0,
            "istenen_post_sayisi": post_sayisi,
            "gunluk_limit": limit,
            "limit_doldu": True,
            "hatalar": [mesaj],
        }
    hatalar: list[str] = []
    cekilen_liker = 0
    eklenen_kayit = 0
    islenen_post = 0

    profil_bilgi: Any = None
    try:
        if hasattr(client, "user_info_by_username"):
            profil_bilgi = client.user_info_by_username(sayfa_username)
            uid = getattr(profil_bilgi, "pk", None) or getattr(profil_bilgi, "id", None)
            if uid is None:
                uid = client.user_id_from_username(sayfa_username)
        else:
            uid = client.user_id_from_username(sayfa_username)
    except Exception as exc:
        mesaj = f"{sayfa_username} kullanıcı id alınamadı: {exc}"
        db.log_yaz("HATA", "discovery", mesaj)
        return {
            "cekilen_liker": 0,
            "post_sayisi": 0,
            "gunluk_limit": limit,
            "limit_doldu": limit_doldu,
            "hatalar": [mesaj],
        }

    medya_listesi, post_hatalari = _user_medias_al(client, uid, post_sayisi)
    hatalar.extend(post_hatalari)
    toplam = len(medya_listesi)

    if not medya_listesi:
        is_private = bool(getattr(profil_bilgi, "is_private", False))
        media_count = int(getattr(profil_bilgi, "media_count", 0) or 0)
        if is_private:
            mesaj = f"{sayfa_username}: hesap gizli; postlar alınamadı."
            seviye = "UYARI"
        elif media_count > 0:
            mesaj = (
                f"{sayfa_username}: açık hesapta media_count={media_count} ama API 0 post döndürdü. "
                "Olası nedenler: Instagram rate limit / session / challenge / API kısıtı, "
                "geçici hata veya endpoint değişikliği. Aşağıdaki fallback hataları kontrol edin."
            )
            seviye = "UYARI"
        else:
            mesaj = f"{sayfa_username}: kaynak hesapta okunabilir post bulunamadı."
            seviye = "UYARI"
        hatalar.append(mesaj)
        db.log_yaz(seviye, "discovery", mesaj)
        db.hedef_son_tarama(sayfa_username)
        return {
            "cekilen_liker": 0,
            "eklenen_kayit": 0,
            "post_sayisi": 0,
            "istenen_post_sayisi": post_sayisi,
            "media_count": media_count,
            "is_private": int(is_private),
            "gunluk_limit": limit,
            "limit_doldu": limit_doldu,
            "hatalar": hatalar,
        }

    for i, media in enumerate(medya_listesi):
        if db.liker_gunluk_sayisi(sayfa_username) >= limit:
            limit_doldu = True
            mesaj = (
                f"{sayfa_username}: Günlük liker limiti doldu ({limit}); "
                "kalan postlar atlandı."
            )
            hatalar.append(mesaj)
            db.log_yaz("UYARI", "discovery", mesaj)
            break

        if ilerleme_callback:
            ilerleme_callback(i, toplam, f"Post {i + 1}/{toplam} likerleri çekiliyor...")

        media_pk = getattr(media, "pk", None) or getattr(media, "id", None)
        if media_pk is None:
            hata = "Post pk/id bulunamadı."
            hatalar.append(hata)
            db.log_yaz("HATA", "discovery", hata)
            continue

        try:
            likers = client.media_likers(media.pk if hasattr(media, "pk") else media_pk) or []
            liker_listesi = list(likers.values()) if isinstance(likers, dict) else list(likers)
            kaynak_post = str(media_pk)
            kayitlar = [
                (_username(getattr(u, "username", "") or (u.get("username", "") if isinstance(u, dict) else "")),
                 sayfa_username,
                 kaynak_post)
                for u in liker_listesi
                if _username(getattr(u, "username", "") or (u.get("username", "") if isinstance(u, dict) else ""))
            ]
            eklenen_kayit += db.liker_ekle_toplu(kayitlar)
            cekilen_liker += len(kayitlar)
            islenen_post += 1
            db.log_yaz("INFO", "discovery", f"{sayfa_username}/{kaynak_post}: {len(liker_listesi)} liker")
            if db.liker_gunluk_sayisi(sayfa_username) >= limit:
                limit_doldu = True
                if i < toplam - 1:
                    mesaj = (
                        f"{sayfa_username}: Günlük liker limiti doldu ({limit}); "
                        "kalan postlar atlandı."
                    )
                    hatalar.append(mesaj)
                    db.log_yaz("UYARI", "discovery", mesaj)
                    break
        except RuntimeError:
            raise
        except Exception as exc:
            hata = f"{media_pk} liker hatası: {exc}"
            hatalar.append(hata)
            db.log_yaz("HATA", "discovery", hata)

        if i < toplam - 1:
            _sleep(POST_ARASI_SLEEP)

    if toplam:
        _sleep(SAYFA_SLEEP)

    db.hedef_son_tarama(sayfa_username)
    if ilerleme_callback:
        ilerleme_callback(toplam, toplam, "Sayfa taraması tamamlandı.")

    return {
        "cekilen_liker": cekilen_liker,
        "eklenen_kayit": eklenen_kayit,
        "post_sayisi": islenen_post,
        "istenen_post_sayisi": post_sayisi,
        "gunluk_limit": limit,
        "limit_doldu": limit_doldu,
        "hatalar": hatalar,
    }
