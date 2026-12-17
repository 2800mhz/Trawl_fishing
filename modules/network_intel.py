"""Tek hesabın takipçi/takip ağı: toplama, bio ayrıştırma ve özetleme."""

from __future__ import annotations

import json
import random
import threading
import time
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any, Callable

import db
from config import (
    AG_AG_LIMIT_MAX,
    AG_GUNLUK_PROFIL_LIMIT,
    AG_PAGE_SIZE,
    AG_PARTI_BOYUTU,
    AG_PARALEL_SAYISI,
    AG_PROFIL_SLEEP,
    IG_OTURUM_YENI_DENE,
    NETWORK_SLEEP,
)
from modules import bio_parser, ig_throttle, profil


def _username(deger: Any) -> str:
    return (str(deger or "")).strip().lstrip("@").lower()


def _simdi() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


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


def _emit(cb: Callable[..., None] | None, mesaj: str) -> None:
    if not cb:
        return
    try:
        cb(mesaj)
    except TypeError:
        cb(0, 1, mesaj)


def _sleep() -> None:
    time.sleep(random.uniform(*AG_PROFIL_SLEEP))


def _istemci_havuzu(
    ana: Any, adet: int, uret: Callable[[], Any] | None = None
) -> list[Any]:
    """Ana client ve aynı session'ı paylaşan bağımsız kopyalardan havuz üretir."""

    havuz: list[Any] = [ana]
    hedef = max(1, int(adet or 1))
    if uret is None:
        try:
            import ig_client

            uret = ig_client.istemci_kopyasi
        except Exception:
            uret = None
    while len(havuz) < hedef and uret is not None:
        try:
            yeni = uret()
        except Exception:
            break
        if yeni is None or any(yeni is eski for eski in havuz):
            break
        havuz.append(yeni)
    return havuz


def _oran_siniri_mi(exc: Exception) -> bool:
    """Instagram 429/Throttled/feedback_required hatalarını, sarmalayan HTTP hatalarında da yakalar."""

    metin = str(exc).lower()
    if (
        "429" in metin
        or "too many requests" in metin
        or "throttled" in metin
        or "feedback_required" in metin
        or ("400 client error" in metin and "graphql/query" in metin)
    ):
        return True
    yanit = getattr(exc, "response", None)
    return getattr(yanit, "status_code", None) in {400, 429}


class OturumGerekli(PermissionError):
    """`login_required` sonrası da düzeltilemeyen oturum hatası; sayfa çevirebilir."""


def _hata_metni(exc: BaseException) -> str:
    """Kullanıcıya gösterilecek, anlaşılır hata metnine çevirir."""

    if ig_throttle.oturum_hatasi_mi(exc):
        return (
            "Instagram oturumu bu istek için geçersiz görünüyor (login_required); "
            "otomatik yeniden deneme de başarısız oldu."
        )
    return str(exc)


def _oturum_mesaji_mi(mesaj: Any) -> bool:
    """Bir hata metninin oturum kaynaklı olup olmadığını söyler."""

    return "login_required" in str(mesaj or "").lower()


def _oturum_yenile() -> Any | None:
    """Session'ı diskten yeniden yükler; sağlıklıysa taze client, değilse None döner."""

    try:
        import ig_client

        return ig_client.oturum_yenile()
    except Exception:  # noqa: BLE001 - yenileme hatası orijinal hatayı ezmemeli
        return None


def _user_list(users: Any) -> list[Any]:
    if not users:
        return []
    if isinstance(users, dict):
        return list(users.values())
    return list(users)


def _json_yukle(deger: Any, varsayilan: Any) -> Any:
    if isinstance(deger, (dict, list)):
        return deger
    if not deger:
        return varsayilan
    try:
        okunan = json.loads(deger)
        return okunan
    except (json.JSONDecodeError, TypeError):
        return varsayilan


def _tam_profil_mi(info: Any) -> bool:
    """Profil bilgisinin bio alanını içerip içermediğini döner (UserShort yetersizdir)."""

    if info is None:
        return False
    if isinstance(info, dict):
        return "biography" in info or "bio" in info
    return hasattr(info, "biography") or hasattr(info, "bio")


def _iliski_ipucu(info: Any) -> bool | None:
    """Arama sonucundaki `friendship_status.following` ipucunu döner."""

    iliski = _get(info, "friendship_status")
    if iliski is None:
        return None
    deger = _get(iliski, "following")
    return None if deger is None else bool(deger)


def _uid_ile_profil(client: Any, uid: int) -> Any | None:
    """Bilinen bir Instagram pk'sı ile tam profil bilgisini getirir."""

    if not uid:
        return None
    son_hata: Exception | None = None
    for metot in ("user_info_v1", "user_info"):
        fn = getattr(client, metot, None)
        if not callable(fn):
            continue
        try:
            if metot == "user_info":
                try:
                    bilgi = fn(str(uid), use_cache=False)
                except TypeError:
                    bilgi = fn(str(uid))
            else:
                bilgi = fn(str(uid))
        except Exception as exc:
            son_hata = exc
            continue
        if bilgi is not None:
            return bilgi
    if son_hata is not None:
        raise son_hata
    return None


def _profil_coz(
    client: Any, username: str, *, tam_gerekli: bool = False
) -> tuple[int, Any, bool | None]:
    """Kullanıcı adını (uid, profil, takip ipucu) üçlüsüne çözer.

    `users/{username}/usernameinfo/` ve genel GraphQL zaman zaman 429/400
    (`feedback_required`) döndürebiliyor. Bu yüzden önce özel API kullanıcı
    araması ve `users/{uid}/info/` denenir; olmazsa instagrapi'nin klasik
    kullanıcı adı çözümleme metotlarına düşülür.
    """

    username = _username(username)
    hatalar: list[Exception] = []

    arama = getattr(client, "search_users_v1", None)
    if callable(arama):
        try:
            sonuclar = list(arama(username, 25) or [])
        except Exception as exc:
            hatalar.append(exc)
            sonuclar = []
        for aday in sonuclar:
            if _username(_get(aday, "username")) != username:
                continue
            uid = int(_get(aday, "pk") or _get(aday, "id") or 0)
            if not uid:
                continue
            ipucu = _iliski_ipucu(aday)
            bilgi = None
            try:
                bilgi = _uid_ile_profil(client, uid)
            except Exception as exc:
                hatalar.append(exc)
            if bilgi is not None:
                return uid, bilgi, ipucu
            if not tam_gerekli:
                return uid, aday, ipucu
            break

    for metot in ("user_info_by_username_v1", "user_info_by_username"):
        fn = getattr(client, metot, None)
        if not callable(fn):
            continue
        try:
            bilgi = ig_throttle.ig_cagri(fn, username)
        except ig_throttle.IGDurduruldu:
            raise
        except Exception as exc:
            hatalar.append(exc)
            continue
        uid = int(_get(bilgi, "pk") or _get(bilgi, "id") or 0)
        if bilgi is not None and uid:
            return uid, bilgi, _iliski_ipucu(bilgi)

    if hatalar:
        raise hatalar[-1]
    raise ValueError(f"Instagram hesabı bulunamadı: {username}")


def _takip_ediyor_mu(client: Any, uid: int, ipucu: bool | None = None) -> bool:
    """Gizli hesabı takip edip etmediğimizi kontrol eder."""

    if not uid:
        return bool(ipucu) if ipucu is not None else False
    try:
        iliski = ig_throttle.ig_cagri(client.user_friendship_v1, str(uid))
        if iliski is not None:
            return bool(_get(iliski, "following"))
    except ig_throttle.IGDurduruldu:
        raise
    except Exception:
        pass
    try:
        veri = ig_throttle.ig_cagri(client.private_request, f"friendships/show/{uid}/")
        if isinstance(veri, dict) and "following" in veri:
            return bool(veri.get("following"))
    except Exception:
        pass
    return bool(ipucu) if ipucu is not None else False


def erisim_durumu(client: Any, username: str) -> dict[str, Any]:
    """Hesabın herkese açık/gizli olmasını ve ağ erişimini kontrol eder."""

    username = _username(username)
    if not username:
        raise ValueError("Kullanıcı adı boş olamaz.")
    if client is None:
        raise RuntimeError("Instagram client yok. Önce giriş yapın.")

    uid, info, ipucu = _profil_coz(client, username)
    gizli = bool(_get(info, "is_private"))
    takip_ediyor: bool | None = None
    if gizli:
        takip_ediyor = _takip_ediyor_mu(client, uid, ipucu)

    erisilebilir = (not gizli) or bool(takip_ediyor)
    if not gizli:
        neden = "Herkese açık hesap; takipçi ve takip listeleri erişilebilir."
    elif takip_ediyor:
        neden = "Gizli hesap; takip ettiğimiz için listeler erişilebilir."
    else:
        neden = "Gizli hesap ve takip edilmiyor; takipçi/takip listesi görüntülenemez."

    return {
        "username": username,
        "user_id": uid,
        "full_name": _get(info, "full_name", "") or "",
        "bio": _get(info, "biography", _get(info, "bio", "")) or "",
        "is_private": gizli,
        "is_verified": bool(_get(info, "is_verified")),
        "follower_count": int(_get(info, "follower_count") or 0),
        "following_count": int(_get(info, "following_count") or 0),
        "media_count": int(_get(info, "media_count") or 0),
        "takip_ediyor": takip_ediyor,
        "erisilebilir": erisilebilir,
        "neden": neden,
    }


def _uye_kaydi(uye: Any) -> dict[str, Any]:
    return {
        "username": _username(_get(uye, "username")),
        "full_name": _get(uye, "full_name", "") or "",
        "pp_url": _get(uye, "profile_pic_url") or _get(uye, "profile_pic_url_hd") or "",
        "is_private": _bool_int(_get(uye, "is_private")),
        "is_verified": _bool_int(_get(uye, "is_verified")),
        "ig_pk": str(_get(uye, "pk") or _get(uye, "id") or ""),
    }


def _uyeleri_sayfala(
    client: Any,
    uid: int,
    tur: str,
    limit: int,
    username: str,
    ilerleme_cb: Callable[..., None] | None = None,
) -> tuple[list[dict[str, Any]], str | None, bool]:
    """Takipçi/takip listesini sayfa sayfa çeker; her sayfada bekleme uygular.

    Dönüş: (üyeler, hata mesajı, istek tamamlandı mı). Hata olsa bile o ana kadar
    toplanan üyeler döner; böylece yarıda kalan çekim kaybolmaz.
    """

    toplanan: dict[str, dict[str, Any]] = {}
    cursor = ""
    tamamlandi = False

    while len(toplanan) < limit:
        istek = min(AG_PAGE_SIZE, limit - len(toplanan))
        try:
            if tur == "follower":
                parca, cursor = ig_throttle.ig_cagri(
                    client.user_followers_v1_chunk, str(uid), max_amount=istek, max_id=cursor
                )
            else:
                parca, cursor = ig_throttle.ig_cagri(
                    client.user_following_v1_chunk, str(uid), max_amount=istek, max_id=cursor
                )
        except Exception as exc:
            if isinstance(exc, ig_throttle.IGDurduruldu) and not ig_throttle.oturum_hatasi_mi(exc):
                raise  # oran sınırı: devre kesici açık, çekim burada durur
            if not toplanan:
                # Bazı hesaplarda mobil endpoint kapalıdır; üst seviye metot GQL'e düşer.
                try:
                    if tur == "follower":
                        ham = ig_throttle.ig_cagri(client.user_followers, uid, amount=limit)
                    else:
                        ham = ig_throttle.ig_cagri(client.user_following, uid, amount=limit)
                    for uye in _user_list(ham):
                        kayit = _uye_kaydi(uye)
                        if kayit["username"]:
                            toplanan[kayit["username"]] = kayit
                    return list(toplanan.values())[:limit], None, True
                except Exception as yedek_exc:
                    if (
                        isinstance(yedek_exc, ig_throttle.IGDurduruldu)
                        and not ig_throttle.oturum_hatasi_mi(yedek_exc)
                    ):
                        raise
                    return [], _hata_metni(yedek_exc), False
            return list(toplanan.values())[:limit], _hata_metni(exc), False

        for uye in parca:
            kayit = _uye_kaydi(uye)
            if kayit["username"]:
                toplanan[kayit["username"]] = kayit

        _emit(
            ilerleme_cb,
            f"{username}: {tur} {len(toplanan)}/{limit} üye alındı.",
        )
        if not parca or not cursor:
            tamamlandi = True
            break
        if len(toplanan) >= limit:
            tamamlandi = True
            break
        time.sleep(random.uniform(*NETWORK_SLEEP))
    else:
        tamamlandi = True

    return list(toplanan.values())[:limit], None, tamamlandi


def ag_cek(
    client: Any,
    username: str,
    iliski: str = "both",
    limit: int = 250,
    ilerleme_cb: Callable[..., None] | None = None,
    durum: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Bir hesabın takipçi ve/veya takip ettiklerini çekip DB'ye yazar."""

    username = _username(username)
    if iliski not in {"both", "follower", "following"}:
        raise ValueError("Geçersiz ilişki türü.")
    if not durum or _username(durum.get("username")) != username:
        durum = erisim_durumu(client, username)
    if not durum["erisilebilir"]:
        raise PermissionError(durum["neden"])

    uid = durum["user_id"]
    etkin_limit = min(int(limit), AG_AG_LIMIT_MAX) if limit else AG_AG_LIMIT_MAX
    sonuc: dict[str, Any] = {
        **durum,
        "follower": 0,
        "following": 0,
        "istenen_limit": etkin_limit,
        "hatalar": [],
    }

    istekler: list[tuple[str, str, int]] = []
    if iliski in {"both", "follower"}:
        istekler.append(("follower", "takipçiler", durum["follower_count"]))
    if iliski in {"both", "following"}:
        istekler.append(("following", "takip edilenler", durum["following_count"]))

    for tur, etiket, beklenen in istekler:
        _emit(ilerleme_cb, f"{username}: {etiket} alınıyor (hesapta ~{beklenen}).")
        uyeler, hata, tamamlandi = _uyeleri_sayfala(
            client, uid, tur, etkin_limit, username, ilerleme_cb
        )
        if hata and _oturum_mesaji_mi(hata) and IG_OTURUM_YENI_DENE:
            # login_required çoğu zaman geçicidir: session tazelenir ve bir kez daha denenir.
            _emit(
                ilerleme_cb,
                "Oturum sorunu algılandı; oturum yenilenip bu yön için tekrar deneniyor...",
            )
            yeni_client = _oturum_yenile()
            if yeni_client is not None:
                client = yeni_client
                uyeler, hata, tamamlandi = _uyeleri_sayfala(
                    client, uid, tur, etkin_limit, username, ilerleme_cb
                )
            else:
                _emit(ilerleme_cb, "Oturum yenilenemedi.")
        if tamamlandi:
            db.network_degistir(username, tur, [u["username"] for u in uyeler])
        elif uyeler:
            # Yarıda kalan çekimde eski kayıtları silme; gelenleri ekle.
            db.network_ekle_toplu(
                [(username, u["username"], tur) for u in uyeler]
            )
        if uyeler:
            db.ag_uyeleri_kaydet(uyeler)
        sonuc[tur] = len(uyeler)

        if hata:
            mesaj = f"{username}: {etiket} alınamadı: {hata}"
            sonuc["hatalar"].append(mesaj)
            db.log_yaz("HATA", "ag_cek", mesaj)
            _emit(ilerleme_cb, mesaj)
            if _oturum_mesaji_mi(hata) and not (sonuc["follower"] or sonuc["following"]):
                # Tek net mesaj: sayfada üç ayrı uyarı yığmak yerine bir açıklama göster.
                raise OturumGerekli(str(hata))
        else:
            _emit(ilerleme_cb, f"{username}: {len(uyeler)} {etiket} kaydedildi.")
            db.log_yaz("INFO", "ag_cek", f"{username}: {tur}={len(uyeler)}")

    return sonuc


# ------------------------------ Yerel analiz ------------------------------


def _ad_listesi(degerler: Any) -> list[str]:
    """Okul/bölüm kayıtlarını (dict veya eski string) tekilleştirilmiş ad listesine çevirir."""

    sonuc: list[str] = []
    if isinstance(degerler, dict):
        degerler = [degerler]
    for oge in degerler or []:
        if isinstance(oge, dict):
            ad = str(oge.get("tam_ad") or oge.get("kisaltma") or "").strip()
        else:
            ad = str(oge or "").strip()
        if ad and ad not in sonuc:
            sonuc.append(ad)
    return sonuc


def uye_detay(kayit: dict[str, Any]) -> dict[str, Any]:
    """DB satırını şehir/okul/bölüm/ilgi alanları açısından zenginleştirir."""

    detay = _json_yukle(kayit.get("bio_varliklar"), {})
    if not isinstance(detay, dict):
        detay = {}
    sehir_bilgi = detay.get("sehir_cikarim")
    if isinstance(sehir_bilgi, str):
        sehir = _username(kayit.get("sehir") or sehir_bilgi)
    else:
        sehir = _username(kayit.get("sehir") or (sehir_bilgi or {}).get("sehir") or "")
    okullar = _ad_listesi(detay.get("okullar"))
    bolumler = _ad_listesi(detay.get("bolumler"))
    bio_ilgi = detay.get("ilgi_alanlari") or []
    if isinstance(bio_ilgi, str):
        bio_ilgi = [bio_ilgi]
    elif not isinstance(bio_ilgi, list):
        bio_ilgi = []
    if not bio_ilgi:
        bio_ilgi = bio_parser.ilgi_alanlari_cikar(kayit.get("bio"))
    vlm_ilgi = _json_yukle(kayit.get("vlm_ilgi_alanlari"), [])
    if not isinstance(vlm_ilgi, list):
        vlm_ilgi = []
    tum_ilgi: list[str] = []
    for ilgi in list(bio_ilgi) + [str(x) for x in vlm_ilgi if str(x).strip()]:
        temiz = str(ilgi).strip().lower()
        if temiz and temiz not in tum_ilgi:
            tum_ilgi.append(temiz)

    takipci = bool(kayit.get("takipci"))
    takip_edilen = bool(kayit.get("takip_edilen"))
    if takipci and takip_edilen:
        iliski = "karşılıklı"
    elif takipci:
        iliski = "takipçi"
    elif takip_edilen:
        iliski = "takip"
    else:
        iliski = "bilinmiyor"

    return {
        **kayit,
        "sehir_cikarim": sehir,
        "okullar": [o for o in okullar if o],
        "bolumler": [b for b in bolumler if b],
        "ilgi_alanlari": tum_ilgi,
        "iliski": iliski,
        "bio_var": bool(str(kayit.get("bio") or "").strip()),
    }


def _top(sayac: Counter, n: int = 20) -> list[dict[str, Any]]:
    return [{"kategori": anahtar, "sayi": sayi} for anahtar, sayi in sayac.most_common(n)]


def ag_analiz(username: str) -> dict[str, Any]:
    """DB'deki ağ üyelerini yerel olarak analiz eder; ek API çağrısı yapmaz."""

    username = _username(username)
    uyeler = [uye_detay(kayit) for kayit in db.ag_uyeler(username)]
    kesisim = {str(r["username"]): r for r in db.ag_liker_kesisimi(username)}
    for uye in uyeler:
        k = kesisim.get(uye["username"])
        uye["liker_kesisim"] = bool(k)
        uye["liker_sayfa"] = int(k["sayfa_sayisi"]) if k else 0
        uye["liker_kayit"] = int(k["kayit_sayisi"]) if k else 0

    sehir_sayaci = Counter(u["sehir_cikarim"] for u in uyeler if u.get("sehir_cikarim"))
    okul_sayaci = Counter(okul for u in uyeler for okul in u.get("okullar", []))
    bolum_sayaci = Counter(bolum for u in uyeler for bolum in u.get("bolumler", []))
    ilgi_sayaci = Counter(ilgi for u in uyeler for ilgi in u.get("ilgi_alanlari", []))
    iliski_sayaci = Counter(u["iliski"] for u in uyeler)

    return {
        "username": username,
        "uyeler": uyeler,
        "toplam": len(uyeler),
        "takipci": sum(1 for u in uyeler if u.get("takipci")),
        "takip_edilen": sum(1 for u in uyeler if u.get("takip_edilen")),
        "karsilikli": sum(1 for u in uyeler if u["iliski"] == "karşılıklı"),
        "bio_var": sum(1 for u in uyeler if u.get("bio_var")),
        "konum_var": sum(1 for u in uyeler if u.get("sehir_cikarim")),
        "okul_var": sum(1 for u in uyeler if u.get("okullar")),
        "ilgi_var": sum(1 for u in uyeler if u.get("ilgi_alanlari")),
        "liker_kesisim": sum(1 for u in uyeler if u.get("liker_kesisim")),
        "sehirler": _top(sehir_sayaci),
        "okullar": _top(okul_sayaci),
        "bolumler": _top(bolum_sayaci),
        "ilgi_alanlari": _top(ilgi_sayaci),
        "iliskiler": _top(iliski_sayaci),
        "verified": sum(1 for u in uyeler if u.get("is_verified")),
        "ozel": sum(1 for u in uyeler if u.get("is_private")),
        "kesisim_detay": list(kesisim.values()),
    }


def yerel_parse(username: str) -> int:
    """Mevcut bioları API çağrısı yapmadan yeniden ayrıştırır."""

    sayi = 0
    for kayit in db.ag_uyeler(username):
        bio = str(kayit.get("bio") or "").strip()
        if not bio:
            continue
        temel = bio_parser.parse(bio)
        detay = bio_parser.parse_detayli(bio, external_url=kayit.get("external_url"))
        veri = {"username": kayit["username"], **{k: v for k, v in temel.items() if v is not None}}
        veri["bio_varliklar"] = json.dumps(detay, ensure_ascii=False)
        db.kullanici_upsert(veri)
        sayi += 1
    if sayi:
        db.log_yaz("INFO", "ag_parse", f"{_username(username)}: {sayi} bio yeniden ayrıştırıldı.")
    return sayi


# ------------------------------ Bio zenginleştirme ------------------------------


def _meta_kaydi(info: Any, username: str, mevcut: dict[str, Any]) -> dict[str, Any]:
    pp_url = (
        _get(info, "profile_pic_url")
        or _get(info, "profile_pic_url_hd")
        or mevcut.get("pp_url")
        or ""
    )
    external_url = _get(info, "external_url") or ""
    if isinstance(external_url, list):
        if external_url:
            ilk = external_url[0]
            external_url = _get(ilk, "url") or str(ilk)
        else:
            external_url = mevcut.get("external_url") or ""

    bio = _get(info, "biography", _get(info, "bio", "")) or ""
    full_name = _get(info, "full_name", "") or ""
    if not bio:
        bio = mevcut.get("bio") or ""
    if not full_name:
        full_name = mevcut.get("full_name") or ""

    return {
        "username": username,
        "full_name": full_name,
        "bio": bio,
        "pp_url": str(pp_url or ""),
        "is_private": _bool_int(_get(info, "is_private", mevcut.get("is_private", 0))),
        "is_verified": _bool_int(_get(info, "is_verified", mevcut.get("is_verified", 0))),
        "ig_pk": str(_get(info, "pk") or _get(info, "id") or mevcut.get("ig_pk") or ""),
        "is_business": _bool_int(_get(info, "is_business", mevcut.get("is_business", 0))),
        "business_category": _get(
            info, "category_name", _get(info, "category", mevcut.get("business_category"))
        )
        or "",
        "follower_count": _int(_get(info, "follower_count", mevcut.get("follower_count") or 0)),
        "following_count": _int(_get(info, "following_count", mevcut.get("following_count") or 0)),
        "external_url": str(external_url or ""),
        "public_email": _get(info, "public_email", mevcut.get("public_email")) or "",
        "public_phone": _get(info, "public_phone", mevcut.get("public_phone")) or "",
    }


def profil_zenginlestir(client: Any, username: str) -> dict[str, Any]:
    """Tek bir ağ üyesinin profilini, biosunu ve türetilmiş alanlarını kaydeder."""

    username = _username(username)
    mevcut = db.kullanici_al(username) or {}
    uid = int(mevcut.get("ig_pk") or 0)
    info = None
    if uid:
        try:
            info = _uid_ile_profil(client, uid)
        except Exception as exc:
            if _oran_siniri_mi(exc):
                raise
            info = None
    if not _tam_profil_mi(info):
        uid_yeni, bilgi, _ipucu = _profil_coz(client, username, tam_gerekli=True)
        uid = uid or uid_yeni
        info = bilgi
    if not _tam_profil_mi(info):
        raise RuntimeError(
            f"{username}: tam profil bilgisi alınamadı (bio alanı yok); sonra tekrar denenecek."
        )
    meta = _meta_kaydi(info, username, mevcut)
    if uid and not meta.get("ig_pk"):
        meta["ig_pk"] = str(uid)
    bio = str(meta.get("bio") or "")
    temel = bio_parser.parse(bio)
    detay = bio_parser.parse_detayli(bio, external_url=meta.get("external_url"))
    veri = {**meta, **{k: v for k, v in temel.items() if v is not None}}
    veri["bio_varliklar"] = json.dumps(detay, ensure_ascii=False)
    db.kullanici_upsert(veri)
    db.log_yaz("INFO", "ag_profil", username)
    return {
        "username": username,
        "bio": bio,
        "sehir": temel.get("sehir"),
        "okul": temel.get("okul"),
        "ilgi_alanlari": detay.get("ilgi_alanlari") or [],
    }


class AgZenginlestirici:
    """Ağ üyelerinin biolarını oran sınırına uyarak arka planda zenginleştirir."""

    def __init__(self) -> None:
        self.thread: threading.Thread | None = None
        self.stop_event = threading.Event()
        self.lock = threading.Lock()
        self.mesajlar: deque[dict[str, Any]] = deque(maxlen=300)
        self.calisiyor = False
        self.hedef = ""
        self.islenen = 0
        self.toplam = 0
        self.paralel = AG_PARALEL_SAYISI
        self.istemci_uret: Callable[[], Any] | None = None
        self.son_hata = ""
        self.baslangic_ts = ""
        self.profil_id = ""

    def _emit(self, seviye: str, mesaj: str) -> None:
        kayit = {"ts": _simdi(), "seviye": seviye, "mesaj": mesaj}
        with self.lock:
            self.mesajlar.append(kayit)
            if seviye in {"HATA", "UYARI"}:
                self.son_hata = mesaj
        try:
            db.log_yaz(seviye, "ag_zenginlestirme", mesaj)
        except Exception:
            pass

    def baslat(
        self,
        client: Any,
        username: str,
        *,
        istemci_uret: Callable[[], Any] | None = None,
    ) -> None:
        username = _username(username)
        if self.thread and self.thread.is_alive():
            self._emit("UYARI", "Ağ zenginleştirme zaten çalışıyor.")
            return
        bekleyen = db.ag_bekleyen_profiller(username)
        if not bekleyen:
            self._emit("INFO", "Zenginleştirilecek profil yok; tüm biolar hazır.")
            return
        self.stop_event.clear()
        self.hedef = username
        self.islenen = 0
        self.toplam = len(bekleyen)
        self.paralel = AG_PARALEL_SAYISI
        self.istemci_uret = istemci_uret
        self.son_hata = ""
        self.baslangic_ts = _simdi()
        self.mesajlar.clear()
        self.calisiyor = True
        self.profil_id = profil.aktif_id()
        self.thread = threading.Thread(
            target=profil.baglam_ile,
            args=(self.profil_id, self._calistir, client, username, bekleyen),
            daemon=True,
            name="ig-osint-ag-zenginlestirme",
        )
        self._emit(
            "INFO",
            f"{username}: {len(bekleyen)} profil için bio zenginleştirme başladı. "
            f"{AG_PARALEL_SAYISI} paralel istek, {AG_PARTI_BOYUTU}'luk parti. DUR ile durdurulabilir.",
        )
        self.thread.start()

    def durdur(self) -> None:
        self.stop_event.set()
        self._emit("UYARI", "Dur isteği alındı; mevcut parti bitince duracak.")

    def durum_al(self) -> dict[str, Any]:
        with self.lock:
            mesajlar = list(self.mesajlar)
            islenen = self.islenen
            baslangic_ts = self.baslangic_ts
        hiz = 0.0
        if islenen and baslangic_ts:
            try:
                gecen = (
                    datetime.now(timezone.utc) - datetime.fromisoformat(baslangic_ts)
                ).total_seconds()
                if gecen > 0:
                    hiz = round(islenen / gecen * 60, 1)
            except (TypeError, ValueError):
                hiz = 0.0
        db_pid = self.profil_id if self.calisiyor else ""
        if db_pid:
            bugun = profil.baglam_ile(db_pid, db.ag_bugun_zenginlestirilen)
            bekleyen = (
                len(profil.baglam_ile(db_pid, db.ag_bekleyen_profiller, self.hedef))
                if self.hedef
                else 0
            )
        else:
            bugun = db.ag_bugun_zenginlestirilen()
            bekleyen = len(db.ag_bekleyen_profiller(self.hedef)) if self.hedef else 0
        return {
            "calisiyor": self.calisiyor,
            "profil_id": self.profil_id,
            "hedef": self.hedef,
            "islenen": islenen,
            "toplam": self.toplam,
            "paralel": self.paralel,
            "parti": AG_PARTI_BOYUTU,
            "hiz": hiz,
            "son_hata": self.son_hata,
            "mesajlar": mesajlar[-80:],
            "baslangic_ts": baslangic_ts,
            "bugun": bugun,
            "gunluk_limit": AG_GUNLUK_PROFIL_LIMIT,
            "bekleyen": bekleyen,
        }

    def _parti_isle(
        self, havuz: list[Any], parti: list[str], denenen: set[str]
    ) -> bool:
        """Bir partiyi paralel işçilerle zenginleştirir; oran sınırı görülürse True döner."""

        sinir = threading.Event()
        kilit = threading.Lock()
        denenmis: list[str] = []

        def isci(indeks: int, uye: str) -> None:
            if self.stop_event.is_set() or sinir.is_set():
                return
            istemci = havuz[indeks % len(havuz)]
            with kilit:
                denenmis.append(uye)
            try:
                profil_zenginlestir(istemci, uye)
            except Exception as exc:
                self._emit("UYARI", f"{uye}: bio alınamadı: {str(exc)}")
                if _oran_siniri_mi(exc):
                    sinir.set()
            else:
                with self.lock:
                    self.islenen += 1
                    islenen = self.islenen
                self._emit("INFO", f"{uye}: bio alındı ({islenen}/{self.toplam}).")
            finally:
                if not sinir.is_set():
                    _sleep()

        is_sayisi = min(len(havuz), len(parti))
        gorev = profil.gorev_sarmala(isci)
        with ThreadPoolExecutor(
            max_workers=is_sayisi, thread_name_prefix="ag-profil"
        ) as executor:
            gelecekler = [
                executor.submit(gorev, indeks, uye) for indeks, uye in enumerate(parti)
            ]
            for gelecek in as_completed(gelecekler):
                gelecek.result()

        with kilit:
            denenen.update(denenmis)
        return sinir.is_set()

    def _calistir(self, client: Any, username: str, bekleyen: list[str]) -> None:
        denenen: set[str] = set()
        if AG_PARALEL_SAYISI > 1:
            db.log_yaz(
                "UYARI",
                "network_intel",
                f"AG_PARALEL_SAYISI={AG_PARALEL_SAYISI}; aynı cihaz kimliği kullanılıyor, toplam hız global throttle ile sınırlıdır.",
            )
        havuz = _istemci_havuzu(client, AG_PARALEL_SAYISI, self.istemci_uret)
        self.paralel = len(havuz)
        try:
            while not self.stop_event.is_set():
                kalan_limit = AG_GUNLUK_PROFIL_LIMIT - db.ag_bugun_zenginlestirilen()
                if kalan_limit <= 0:
                    self._emit(
                        "UYARI",
                        f"Günlük bio limiti doldu ({AG_GUNLUK_PROFIL_LIMIT}). Yarın kaldığı yerden devam eder.",
                    )
                    break
                sira = [u for u in bekleyen if u not in denenen]
                if not sira:
                    self._emit("INFO", "Tüm biolar zenginleştirildi.")
                    break
                parti = sira[: min(AG_PARTI_BOYUTU, kalan_limit)]
                self._emit(
                    "INFO",
                    f"Parti başladı: {len(parti)} profil, {len(havuz)} paralel istek.",
                )
                if self._parti_isle(havuz, parti, denenen):
                    self._emit("HATA", "Instagram oran sınırı; zenginleştirme durduruldu.")
                    return
                if self.stop_event.is_set():
                    return
                if all(u in denenen for u in bekleyen):
                    break
        finally:
            self.calisiyor = False
            if self.stop_event.is_set():
                self._emit("INFO", "Ağ zenginleştirme kullanıcı isteğiyle durduruldu.")
            else:
                self._emit("INFO", "Ağ zenginleştirme tamamlandı.")


ZENGINLESTIRICI = AgZenginlestirici()
