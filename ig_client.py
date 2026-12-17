"""instagrapi login, session cache ve 2FA desteği."""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import config
import db
from config import SESSION_FILE

try:  # pragma: no cover - instagrapi kurulum kontrolü
    from instagrapi import Client as _InstagrapiClient
except ImportError:  # pragma: no cover
    _InstagrapiClient = None

Client: Any = _InstagrapiClient

_CLIENT: Any | None = None
_CLIENTLER: dict[str, Any] = {}
_SON_DOGRULAMA_TS: dict[str, float] = {}
_BASARISIZ_COOLDOWN_TS: dict[str, float] = {}
_SON_HATA = ""
_SON_HATA_TIPI = ""
_SON_KONTROL = ""


class DogrulamaKoduGerekli(RuntimeError):
    """Instagram 2FA/challenge kodu gerektiğinde fırlatılır."""


def _client_sinifi() -> Any:
    if Client is None:
        raise RuntimeError("instagrapi kurulu değil")
    return Client


def _anahtar(session_yolu: Path | None = None) -> str:
    yol = session_yolu or SESSION_FILE
    try:
        return str(Path(yol).resolve())
    except OSError:
        return str(yol)


def _zaman() -> str:
    return datetime.now(UTC).isoformat()


def _hata_siniflandir(exc: BaseException) -> str:
    isim = type(exc).__name__
    metin = str(exc).lower()
    if isim in {"LoginRequired", "ClientLoginRequired"} or "login_required" in metin:
        return "SESSION_SURESI_DOLDU"
    if (
        isim in {"RateLimitError", "PleaseWaitFewMinutes", "FeedbackRequired", "ClientThrottledError"}
        or "429" in metin
        or "too many requests" in metin
        or "feedback_required" in metin
    ):
        return "RATE_LIMIT"
    if isim in {"ChallengeRequired", "TwoFactorRequired", "DogrulamaKoduGerekli"} or "challenge" in metin:
        return "CHALLENGE"
    return "AG_HATASI"


def _hata_kaydet(modul_mesaj: str, exc: Exception, hata_tipi: str | None = None) -> None:
    global _SON_HATA, _SON_HATA_TIPI
    _SON_HATA = str(exc)
    _SON_HATA_TIPI = hata_tipi or _hata_siniflandir(exc)
    try:
        db.log_yaz("HATA", "ig_client", f"{modul_mesaj} [{_SON_HATA_TIPI}]: {exc}")
    except Exception:  # noqa: BLE001 - log yazımı asla asıl hatayı maskelememeli
        print(f"IG hatası: {modul_mesaj}: {exc}")


def _izin_kisitla(yol: Path) -> None:
    try:
        os.chmod(yol, 0o600)
    except OSError:
        pass


def session_yukle() -> Any | None:
    """`sessions/session.json` varsa yükle, periyodik doğrula, dön; hata loglanır `None` döner."""

    global _CLIENT, _SON_KONTROL, _SON_HATA, _SON_HATA_TIPI
    anahtar = _anahtar(SESSION_FILE)
    simdi = time.monotonic()
    _SON_KONTROL = _zaman()

    cached = _CLIENTLER.get(anahtar)
    if cached is not None:
        son_dogrulama = _SON_DOGRULAMA_TS.get(anahtar, 0.0)
        aralik_sn = float(getattr(config, "SESSION_DOGRULAMA_ARALIK_DK", 30) or 30) * 60.0
        if simdi - son_dogrulama < aralik_sn:
            _CLIENT = cached
            return cached
        try:
            cached.get_timeline_feed()
            _SON_DOGRULAMA_TS[anahtar] = simdi
            _SON_HATA = ""
            _SON_HATA_TIPI = ""
            _CLIENT = cached
            return cached
        except Exception as exc:  # noqa: BLE001 - instagrapi hata sınıfları geniş
            _CLIENTLER.pop(anahtar, None)
            _CLIENT = None
            _BASARISIZ_COOLDOWN_TS[anahtar] = simdi
            _hata_kaydet("Periyodik session doğrulaması başarısız", exc)
            return None

    son_basarisiz = _BASARISIZ_COOLDOWN_TS.get(anahtar, 0.0)
    cooldown_sn = float(getattr(config, "SESSION_BASARISIZ_COOLDOWN_SN", 60) or 60)
    if son_basarisiz > 0 and (simdi - son_basarisiz) < cooldown_sn:
        if not _SON_HATA:
            _SON_HATA = "Session doğrulaması geçici olarak ertelendi; kısa süre sonra tekrar deneyin."
            _SON_HATA_TIPI = _SON_HATA_TIPI or "AG_HATASI"
        return None

    if not SESSION_FILE.exists():
        _SON_HATA = "Session dosyası bulunamadı."
        _SON_HATA_TIPI = "SESSION_YOK"
        _BASARISIZ_COOLDOWN_TS[anahtar] = simdi
        db.log_yaz("UYARI", "ig_client", _SON_HATA)
        return None

    try:
        cl = _client_sinifi()()
        cl.load_settings(str(SESSION_FILE))
        cl.get_timeline_feed()
        _CLIENTLER[anahtar] = cl
        _SON_DOGRULAMA_TS[anahtar] = simdi
        _BASARISIZ_COOLDOWN_TS.pop(anahtar, None)
        _CLIENT = cl
        _SON_HATA = ""
        _SON_HATA_TIPI = ""
        db.log_yaz("INFO", "ig_client", "Kayıtlı Instagram session'ı yüklendi.")
        return cl
    except Exception as exc:  # noqa: BLE001 - instagrapi hata sınıfları geniş
        _CLIENT = None
        _BASARISIZ_COOLDOWN_TS[anahtar] = simdi
        _hata_kaydet("Session yüklenemedi", exc)
        return None


def giris_yap(username: str, password: str, dogrulama_kodu: str | None = None) -> Any | None:
    """Yeni login; get_timeline_feed() doğrulamasından sonra session kaydeder."""

    global _CLIENT, _SON_HATA, _SON_HATA_TIPI, _SON_KONTROL
    _SON_KONTROL = _zaman()
    _SON_HATA = ""
    _SON_HATA_TIPI = ""
    anahtar = _anahtar(SESSION_FILE)

    kullanici = (username or "").strip().lstrip("@")
    if not kullanici or not password:
        _SON_HATA = "Kullanıcı adı ve şifre zorunludur."
        _SON_HATA_TIPI = "SESSION_YOK"
        db.log_yaz("HATA", "ig_client", _SON_HATA)
        return None

    try:
        cl = _client_sinifi()()
        kod = (dogrulama_kodu or "").strip()
        durum = {"gonderildi": False}

        def _challenge_handler(_u: Any = None, _choice: Any = None) -> str:
            if not kod:
                raise DogrulamaKoduGerekli("Doğrulama kodu gerekli.")
            if durum["gonderildi"]:
                raise DogrulamaKoduGerekli("Aynı doğrulama kodu tekrar gönderilemez.")
            durum["gonderildi"] = True
            return kod

        cl.challenge_code_handler = _challenge_handler

        if kod:
            cl.login(kullanici, password, verification_code=kod)
        else:
            cl.login(kullanici, password)

        # Önce feed ile doğrula, başarılıysa session dosyasını yaz
        cl.get_timeline_feed()
        SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
        cl.dump_settings(str(SESSION_FILE))
        _izin_kisitla(SESSION_FILE)

        _CLIENTLER[anahtar] = cl
        _SON_DOGRULAMA_TS[anahtar] = time.monotonic()
        _BASARISIZ_COOLDOWN_TS.pop(anahtar, None)
        _CLIENT = cl
        db.log_yaz("INFO", "ig_client", f"Instagram girişi başarılı: {kullanici}")
        return cl
    except Exception as exc:  # noqa: BLE001 - instagrapi hata sınıfları geniş
        _CLIENTLER.pop(anahtar, None)
        _CLIENT = None
        if SESSION_FILE.exists():
            try:
                SESSION_FILE.unlink()
            except OSError:
                pass
        _hata_kaydet(f"Giriş yapılamadı ({kullanici})", exc)
        return None


def sessionid_ile_giris(sessionid: str) -> Any | None:
    """Tarayıcıdan alınan `sessionid` çerezi ile giriş yapar ve session kaydeder."""

    global _CLIENT, _SON_HATA, _SON_HATA_TIPI, _SON_KONTROL
    _SON_KONTROL = _zaman()
    _SON_HATA = ""
    _SON_HATA_TIPI = ""
    anahtar = _anahtar(SESSION_FILE)

    temiz_sid = unquote((sessionid or "").strip().strip('"').strip("'"))
    if not temiz_sid:
        _SON_HATA = "Session ID boş olamaz."
        _SON_HATA_TIPI = "SESSION_YOK"
        db.log_yaz("HATA", "ig_client", _SON_HATA)
        return None

    try:
        cl = _client_sinifi()()
        cl.login_by_sessionid(temiz_sid)
        cl.get_timeline_feed()
        SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
        cl.dump_settings(str(SESSION_FILE))
        _izin_kisitla(SESSION_FILE)

        _CLIENTLER[anahtar] = cl
        _SON_DOGRULAMA_TS[anahtar] = time.monotonic()
        _BASARISIZ_COOLDOWN_TS.pop(anahtar, None)
        _CLIENT = cl
        kullanici = getattr(cl, "username", "") or "sessionid"
        db.log_yaz("INFO", "ig_client", f"Session ID ile giriş başarılı: {kullanici}")
        return cl
    except Exception as exc:  # noqa: BLE001 - instagrapi hata sınıfları geniş
        _CLIENTLER.pop(anahtar, None)
        _CLIENT = None
        if SESSION_FILE.exists():
            try:
                SESSION_FILE.unlink()
            except OSError:
                pass
        _hata_kaydet("Session ID ile giriş yapılamadı", exc)
        return None


def client_al() -> Any:
    """Cache'li client döner. Önce session_yukle, yoksa hata."""

    cl = session_yukle()
    if cl is None:
        raise RuntimeError(_SON_HATA or "Instagram session'ı yok. Önce giriş yapın.")
    return cl


def oturum_yenile() -> Any | None:
    """Önbellekteki client'ı düşürüp session'ı diskten yeniden doğrular.

    `login_required` sonrası çağrılır; session sağlıklıysa taze bir client döner ve
    oturum kaynaklı devre kesici kapanır, değilse `None` döner (neden `_SON_HATA`).
    """

    global _CLIENT, _SON_HATA, _SON_HATA_TIPI
    anahtar = _anahtar(SESSION_FILE)
    _CLIENTLER.pop(anahtar, None)
    _SON_DOGRULAMA_TS.pop(anahtar, None)
    _BASARISIZ_COOLDOWN_TS.pop(anahtar, None)
    _SON_HATA = ""
    _SON_HATA_TIPI = ""
    _CLIENT = None

    cl = session_yukle()
    if cl is None:
        return None

    try:
        from modules import ig_throttle

        durum = ig_throttle.durum()
        if durum.get("durduruldu") and ig_throttle.neden_oturum_mu(durum.get("neden")):
            ig_throttle.sifirla()
    except Exception:  # noqa: BLE001 - devre kesici temizliği asla ana hatayı maskeler
        pass
    return cl


def istemci_kopyasi() -> Any:
    """Aynı session ayarlarıyla bir client üretir ve yetki verisini doğrular."""

    if not SESSION_FILE.exists():
        raise RuntimeError("Session dosyası bulunamadı.")
    cl = _client_sinifi()()
    cl.load_settings(str(SESSION_FILE))
    if not (getattr(cl, "user_id", None) or getattr(cl, "authorization_data", None)):
        raise RuntimeError("Session yetkilendirme bilgisi boş veya geçersiz.")
    return cl


def oturum_durumu() -> dict[str, Any]:
    """`{bagli, username, son_kontrol, hata, hata_tipi, session_dosyasi}` durum özeti."""

    global _SON_KONTROL
    _SON_KONTROL = _zaman()
    anahtar = _anahtar(SESSION_FILE)
    cl = _CLIENTLER.get(anahtar) or _CLIENT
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
        "hata_tipi": _SON_HATA_TIPI,
        "session_dosyasi": str(SESSION_FILE),
    }


def session_durumu() -> dict[str, Any]:
    """`oturum_durumu` için Türkçe uyumlu kısa ad."""

    return oturum_durumu()


def session_sil() -> None:
    """Session cache ve session dosyasını siler."""

    global _CLIENT, _SON_HATA, _SON_HATA_TIPI
    anahtar = _anahtar(SESSION_FILE)
    _CLIENTLER.pop(anahtar, None)
    _SON_DOGRULAMA_TS.pop(anahtar, None)
    _BASARISIZ_COOLDOWN_TS.pop(anahtar, None)
    _CLIENT = None
    _SON_HATA = ""
    _SON_HATA_TIPI = ""
    if SESSION_FILE.exists():
        SESSION_FILE.unlink()
    db.log_yaz("INFO", "ig_client", "Instagram session dosyası silindi.")
