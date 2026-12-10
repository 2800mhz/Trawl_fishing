"""Follow kabul eden profiller için derin Instagram OSINT toplama."""

from __future__ import annotations

import json
import random
import re
import time
from datetime import datetime, timezone
from typing import Any, Callable

import db
from config import (
    COLLECTOR_NETWORK_LIMIT,
    COLLECTOR_POST_SAYISI,
    GUNLUK_POST_LIMIT,
    GUNLUK_PROFIL_LIMIT,
    NETWORK_SLEEP,
    POST_SLEEP,
    PROFIL_SLEEP,
)
from modules import bio_parser, cross_signal

HASHTAG_DESENI = re.compile(r"#(\w+)", re.UNICODE)


def _username(username: str) -> str:
    return (username or "").strip().lstrip("@").lower()


def _sleep(aralik: tuple[int, int]) -> None:
    time.sleep(random.uniform(*aralik))


def _hata(hatalar: list[str], mesaj: str, modul: str = "collector") -> None:
    hatalar.append(mesaj)
    db.log_yaz("HATA", modul, mesaj)


def _emit(ilerleme_cb: Callable[..., None] | None, mesaj: str) -> None:
    if not ilerleme_cb:
        return
    try:
        ilerleme_cb(mesaj)
    except TypeError:
        ilerleme_cb(0, 1, mesaj)


def _get(obj: Any, alan: str, varsayilan: Any = None) -> Any:
    if obj is None:
        return varsayilan
    if isinstance(obj, dict):
        return obj.get(alan, varsayilan)
    return getattr(obj, alan, varsayilan)


def _int(deger: Any) -> int | None:
    try:
        return int(deger or 0)
    except (TypeError, ValueError):
        return None


def _bool_int(deger: Any) -> int:
    return int(bool(deger))


def _str(deger: Any) -> str:
    if deger is None:
        return ""
    return str(deger)


def _utc(deger: Any) -> str | None:
    if not deger:
        return None
    if isinstance(deger, datetime):
        dt = deger
    else:
        metin = str(deger).replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(metin)
        except ValueError:
            return metin
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def _user_list(users: Any) -> list[Any]:
    if not users:
        return []
    if isinstance(users, dict):
        return list(users.values())
    return list(users)


def _profil_limit_kontrol() -> None:
    try:
        with db._islem() as conn:
            sayi = conn.execute(
                "SELECT COUNT(*) FROM log WHERE modul='collector_profil' AND date(ts)=date('now')"
            ).fetchone()[0]
    except Exception:
        sayi = 0
    if int(sayi or 0) >= GUNLUK_PROFIL_LIMIT:
        raise RuntimeError(f"Günlük profil limiti aşıldı: {sayi}/{GUNLUK_PROFIL_LIMIT}")


def _post_limit_kontrol(ek: int = 0) -> None:
    try:
        with db._islem() as conn:
            sayi = conn.execute(
                "SELECT COUNT(*) FROM log WHERE modul='collector_post' AND date(ts)=date('now')"
            ).fetchone()[0]
    except Exception:
        sayi = 0
    if int(sayi or 0) + ek > GUNLUK_POST_LIMIT:
        raise RuntimeError(f"Günlük post limiti aşıldı: {sayi}/{GUNLUK_POST_LIMIT}")


def _kullanici_meta(info: Any, username: str, mevcut: dict[str, Any]) -> dict[str, Any]:
    pp_url = (
        _get(info, "profile_pic_url")
        or _get(info, "profile_pic_url_hd")
        or mevcut.get("pp_url")
        or ""
    )
    external_url = _get(info, "external_url") or _get(info, "bio_links") or mevcut.get("external_url") or ""
    if isinstance(external_url, list):
        if external_url:
            first = external_url[0]
            external_url = _get(first, "url") or _str(first)
        else:
            external_url = mevcut.get("external_url") or ""

    return {
        "username": _username(_get(info, "username", username) or username),
        "full_name": _get(info, "full_name", mevcut.get("full_name") or "") or "",
        "bio": _get(info, "biography", _get(info, "bio", mevcut.get("bio") or "")) or "",
        "pp_url": _str(pp_url),
        "pp_hash": mevcut.get("pp_hash"),
        "is_private": _bool_int(_get(info, "is_private", mevcut.get("is_private", 0))),
        "is_verified": _bool_int(_get(info, "is_verified", mevcut.get("is_verified", 0))),
        "is_business": _bool_int(_get(info, "is_business", mevcut.get("is_business", 0))),
        "business_category": _get(info, "category_name", _get(info, "category", mevcut.get("business_category"))) or "",
        "follower_count": _int(_get(info, "follower_count", mevcut.get("follower_count") or 0)),
        "following_count": _int(_get(info, "following_count", mevcut.get("following_count") or 0)),
        "external_url": _str(external_url),
        "public_email": _get(info, "public_email", mevcut.get("public_email")) or "",
        "public_phone": _get(info, "public_phone", mevcut.get("public_phone")) or "",
        "kaynak_sayfa": mevcut.get("kaynak_sayfa") or username,
        "follow_status": mevcut.get("follow_status") or "kabul",
    }


def _image_url(media: Any) -> str:
    for alan in ("image_url", "thumbnail_url", "display_url", "profile_pic_url"):
        value = _get(media, alan)
        if value:
            return _str(value)
    resources = _get(media, "resources") or []
    if isinstance(resources, list) and resources:
        first = resources[0]
        for alan in ("thumbnail_url", "image_url"):
            value = _get(first, alan)
            if value:
                return _str(value)
    return ""


def _location(media: Any) -> str:
    location = _get(media, "location")
    if not location:
        return ""
    if isinstance(location, str):
        return location
    return _str(_get(location, "name") or _get(location, "city") or _get(location, "title") or "")


def _caption(media: Any) -> str:
    return _str(_get(media, "caption") or _get(media, "caption_text") or _get(media, "text") or "")


def _hashtags(media: Any, caption: str) -> str:
    mevcut = _get(media, "hashtags") or []
    if isinstance(mevcut, list) and mevcut:
        etiketler = [_str(x).lower().lstrip("#") for x in mevcut if _str(x).strip()]
    else:
        etiketler = [x.lower() for x in HASHTAG_DESENI.findall(caption)]
    return json.dumps(list(dict.fromkeys(etiketler)), ensure_ascii=False)


def _post_kaydi(media: Any, username: str) -> dict[str, Any]:
    caption = _caption(media)
    image_url = _image_url(media)
    image_hash = ""
    if image_url:
        try:
            from modules.vlm_analyzer import _post_indir

            post_yolu = _post_indir(image_url)
            image_hash = post_yolu.stem if post_yolu else ""
        except Exception:
            image_hash = ""
    if not image_hash:
        import hashlib

        image_hash = hashlib.sha256(image_url.encode("utf-8")).hexdigest() if image_url else None

    return {
        "username": username,
        "image_url": image_url,
        "image_hash": image_hash,
        "caption": caption,
        "hashtags": _hashtags(media, caption),
        "location": _location(media),
        "like_count": _int(_get(media, "like_count") or 0),
        "comment_count": _int(_get(media, "comment_count") or 0),
        "taken_at": _utc(_get(media, "taken_at") or _get(media, "taken_at_utc") or _get(media, "created_at")),
    }


def _tagged_kayit(media: Any, username: str) -> dict[str, Any]:
    tagger = _get(media, "user") or _get(media, "owner") or _get(media, "user_info")
    tagger_username = _username(_get(tagger, "username") or _get(media, "tagger_username") or "")
    return {
        "username": username,
        "tagger_username": tagger_username,
        "image_url": _image_url(media),
        "caption": _caption(media),
        "taken_at": _utc(_get(media, "taken_at") or _get(media, "taken_at_utc")),
    }


def derin_toplama(client: Any, username: str, ilerleme_cb: Callable[..., None] | None = None) -> dict[str, Any]:
    """Kabul eden kullanıcı için meta, post, network, cross-signal ve bio toplar."""

    username = _username(username)
    if not username:
        raise ValueError("Kullanıcı adı boş olamaz.")
    if client is None:
        raise RuntimeError("Instagram client bulunamadı. Önce giriş yapın.")

    hatalar: list[str] = []
    post_sayisi = 0
    following_sayisi = 0
    follower_sayisi = 0
    tagged_sayisi = 0
    mevcut = db.kullanici_al(username) or {}
    _profil_limit_kontrol()

    _emit(ilerleme_cb, f"{username}: profil meta bilgisi alınıyor.")
    try:
        info = client.user_info_by_username(username)
        meta = _kullanici_meta(info, username, mevcut)
        db.kullanici_upsert(meta)
        db.log_yaz("INFO", "collector_profil", username)
    except Exception as exc:
        _hata(hatalar, f"{username}: meta bilgi hatası: {exc}")
        return {"post": 0, "following": 0, "follower": 0, "hatalar": hatalar}

    _sleep(PROFIL_SLEEP)
    kullanici = db.kullanici_al(username) or mevcut
    is_private = bool(kullanici.get("is_private"))
    uid = _get(info, "pk") or _get(info, "id")
    if uid is None:
        try:
            uid = client.user_id_from_username(username)
        except Exception as exc:
            _hata(hatalar, f"{username}: kullanıcı id hatası: {exc}")
            return {"post": 0, "following": 0, "follower": 0, "hatalar": hatalar}

    if is_private:
        db.log_yaz("UYARI", "collector", f"{username}: gizli hesap; postlar/network atlanıyor.")
        _emit(ilerleme_cb, f"{username}: gizli hesap; postlar/network atlanıyor.")
    else:
        # Son postlar
        _emit(ilerleme_cb, f"{username}: son {COLLECTOR_POST_SAYISI} post alınıyor.")
        try:
            _post_limit_kontrol(COLLECTOR_POST_SAYISI)
            medias = list(client.user_medias(uid, amount=COLLECTOR_POST_SAYISI) or [])
            post_kayitlari = [_post_kaydi(media, username) for media in medias[:COLLECTOR_POST_SAYISI]]
            db.postlar_kullanici_temizle(username)
            post_sayisi = db.post_ekle_toplu(post_kayitlari)
            for _ in range(post_sayisi):
                db.log_yaz("INFO", "collector_post", username)
        except Exception as exc:
            _hata(hatalar, f"{username}: post toplama hatası: {exc}")
        _sleep(POST_SLEEP)

        # Following
        _emit(ilerleme_cb, f"{username}: takip ettikleri alınıyor.")
        try:
            following = _user_list(client.user_following(uid, amount=COLLECTOR_NETWORK_LIMIT))
            kayitlar = [
                (username, _username(_get(u, "username") or ""), "following")
                for u in following[:COLLECTOR_NETWORK_LIMIT]
                if _username(_get(u, "username") or "")
            ]
            db.network_kullanici_temizle(username, "following")
            following_sayisi = db.network_ekle_toplu(kayitlar)
        except Exception as exc:
            _hata(hatalar, f"{username}: following toplama hatası: {exc}")
        _sleep(NETWORK_SLEEP)

        # Followers
        _emit(ilerleme_cb, f"{username}: takipçileri alınıyor.")
        try:
            followers = _user_list(client.user_followers(uid, amount=COLLECTOR_NETWORK_LIMIT))
            kayitlar = [
                (username, _username(_get(u, "username") or ""), "follower")
                for u in followers[:COLLECTOR_NETWORK_LIMIT]
                if _username(_get(u, "username") or "")
            ]
            db.network_kullanici_temizle(username, "follower")
            follower_sayisi = db.network_ekle_toplu(kayitlar)
        except Exception as exc:
            _hata(hatalar, f"{username}: follower toplama hatası: {exc}")
        _sleep(NETWORK_SLEEP)

        # Tagged posts (varsa)
        _emit(ilerleme_cb, f"{username}: etiketli postlar kontrol ediliyor.")
        try:
            if hasattr(client, "user_tagged"):
                tagged = list(client.user_tagged(uid, amount=COLLECTOR_POST_SAYISI) or [])
                tagged_kayitlari = [_tagged_kayit(media, username) for media in tagged[:COLLECTOR_POST_SAYISI]]
                tagged_kayitlari = [k for k in tagged_kayitlari if k.get("username")]
                tagged_sayisi = db.tagged_post_ekle_toplu(tagged_kayitlari)
        except Exception as exc:
            _hata(hatalar, f"{username}: tagged post toplama hatası: {exc}")
        _sleep(POST_SLEEP)

    # Cross-signal
    _emit(ilerleme_cb, f"{username}: cross-signal üretiliyor.")
    try:
        cross_signal.calistir(username)
    except Exception as exc:
        _hata(hatalar, f"{username}: cross-signal hatası: {exc}")

    # Bio parse
    _emit(ilerleme_cb, f"{username}: bio ayrıştırılıyor.")
    try:
        bio = kullanici.get("bio") or (db.kullanici_al(username) or {}).get("bio") or ""
        parsed = bio_parser.parse(bio)
        db.kullanici_upsert({"username": username, **parsed})
    except Exception as exc:
        _hata(hatalar, f"{username}: bio parse hatası: {exc}")

    db.kullanici_guncelle_alan(username, "guncelleme_ts", db.utc_simdi())
    db.log_yaz(
        "INFO",
        "collector",
        f"{username}: derin toplama tamamlandı. post={post_sayisi}, following={following_sayisi}, follower={follower_sayisi}.",
    )
    return {
        "post": post_sayisi,
        "following": following_sayisi,
        "follower": follower_sayisi,
        "tagged": tagged_sayisi,
        "hatalar": hatalar,
    }
