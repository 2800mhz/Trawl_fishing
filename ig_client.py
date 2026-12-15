"""instagrapi login, session cache ve 2FA desteği."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any

import db
from config import FAL_KEY_ENV, SESSION_FILE  # FAL_KEY_ENV kullanılmaz; config yüklemesi için.  # noqa: F401

try:  # pragma: no cover - instagrapi kurulum testlerde mocklanır
    from instagrapi import Client
except Exception:  # pragma: no cover
    Client = Any  # type: ignore[assignment]

_CLIENT: Any | None = None
_SON_HATA = ""
_SON_KONTROL = ""


def _zaman() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hata_kaydet(modul_mesaj: str, exc: Exception) -> None:
    global _SON_HATA
    _SON_HATA = str(exc)
    try:
        db.log_yaz("HATA", "ig_client", f"{modul_mesaj}: {exc}")
    except Exception:
        print(f"IG hatası: {modul_mesaj}: {exc}")


def session_yukle() -> Any | None:
    """`sessions/session.json` varsa yükle, doğrula, dön; hata loglanır `None` döner."""

    global _CLIENT, _SON_KONTROL, _SON_HATA
    if _CLIENT is not None:
        _SON_KONTROL = _zaman()
        return _CLIENT

    _SON_KONTROL = _zaman()
    if not SESSION_FILE.exists():
        _SON_HATA = "Session dosyası bulunamadı."
        db.log_yaz("UYARI", "ig_client", _SON_HATA)
        return None

    try:
        cl = Client()
        cl.load_settings(str(SESSION_FILE))
        cl.get_timeline_feed()
        _CLIENT = cl
        _SON_HATA = ""
        db.log_yaz("INFO", "ig_client", "Kayıtlı Instagram session'ı yüklendi.")
        return cl
    except Exception as exc:
        _hata_kaydet("Session yüklenemedi", exc)
        return None


def giris_yap(username: str, password: str, dogrulama_kodu: str | None = None) -> Any | None:
    """Yeni login, session kaydet. Hata loglanır, exception fırlatmaz, `None` döner."""

    global _CLIENT, _SON_HATA, _SON_KONTROL
    _SON_KONTROL = _zaman()
    _SON_HATA = ""

    kullanici = (username or "").strip().lstrip("@")
    if not kullanici or not password:
        _SON_HATA = "Kullanıcı adı ve şifre zorunludur."
        db.log_yaz("HATA", "ig_client", _SON_HATA)
        return None

    try:
        cl = Client()
        kod = (dogrulama_kodu or "").strip()
        if kod:
            cl.challenge_code_handler = lambda u, c: kod
        # TOTP/challenge akışlarında verilen kodu mümkünse iki kanaldan da ilet.
        cl.challenge_code_handler = lambda u, c: kod if kod else None

        try:
            if kod:
                cl.login(kullanici, password, verification_code=kod)
            else:
                cl.login(kullanici, password)
        except TypeError:
            cl.login(kullanici, password)

        cl.dump_settings(str(SESSION_FILE))
        cl.get_timeline_feed()
        _CLIENT = cl
        db.log_yaz("INFO", "ig_client", f"Instagram girişi başarılı: {kullanici}")
        return cl
    except Exception as exc:
        _CLIENT = None
        _hata_kaydet(f"Giriş yapılamadı ({kullanici})", exc)
        return None


def client_al() -> Any:
    """Cache'li client döner. Önce session_yukle, yoksa hata."""

    cl = session_yukle()
    if cl is None:
        raise RuntimeError(_SON_HATA or "Instagram session'ı yok. Önce giriş yapın.")
    return cl


def istemci_kopyasi() -> Any:
    """Aynı session ayarlarıyla bağımsız bir client üretir.

    Paralel bio zenginleştirmede her iş parçacığı kendi client'ını kullanır;
    böylece instagrapi'nin paylaşılan `requests.Session` durumu çakışmaz.
    """

    if not SESSION_FILE.exists():
        raise RuntimeError("Session dosyası bulunamadı.")
    cl = Client()
    cl.load_settings(str(SESSION_FILE))
    dogrulama = getattr(cl, "_has_private_auth", None)
    if callable(dogrulama) and not dogrulama():
        raise RuntimeError("Session özel API yetkisi taşımıyor.")
    return cl


def oturum_durumu() -> dict[str, Any]:
    """`{bagli, username, son_kontrol}` durum özeti."""

    global _SON_KONTROL
    _SON_KONTROL = _zaman()
    cl = _CLIENT
    if cl is None and SESSION_FILE.exists():
        cl = session_yukle()
    username = ""
    if cl is not None:
        username = getattr(cl, "username", "") or getattr(cl, "user", "") or ""
        if isinstance(username, dict):
            username = username.get("username", "")
    return {
        "bagli": cl is not None,
        "username": username,
        "son_kontrol": _SON_KONTROL,
        "hata": _SON_HATA,
        "session_dosyasi": str(SESSION_FILE),
    }


def session_durumu() -> dict[str, Any]:
    """`oturum_durumu` için Türkçe uyumlu kısa ad."""

    return oturum_durumu()


def session_sil() -> None:
    """Session cache ve session dosyasını siler."""

    global _CLIENT, _SON_HATA
    _CLIENT = None
    _SON_HATA = ""
    try:
        if SESSION_FILE.exists():
            SESSION_FILE.unlink()
        db.log_yaz("INFO", "ig_client", "Instagram session'ı silindi.")
    except Exception as exc:
        _hata_kaydet("Session silinemedi", exc)
