"""Profil (çalışma alanı) kayıt defteri, aktif profil bağlamı ve izole veri yolları.

Her profil kendi SQLite veritabanını, promptlarını, kişisel ayarlarını ve
önbelleklerini ayrı bir klasörde tutar. Mevcut veriler `Profil 1` olarak
korunur; yeni profiller `data/profiller/` altında oluşturulur.
"""

from __future__ import annotations

import contextvars
import json
import os
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, TypeVar

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
PROFILER_DIR = DATA_DIR / "profiller"
REGISTRY_PATH = PROFILER_DIR / "registry.json"
ACTIVE_PATH = PROFILER_DIR / "aktif.json"
ARSIV_DIR = PROFILER_DIR / "_arsiv"
PROFIL1_ID = "profil_1"

_T = TypeVar("_T")
_AKTIF: contextvars.ContextVar[str | None] = contextvars.ContextVar("aktif_profil", default=None)
_KILIT = threading.RLock()
_CACHE: dict[str, Any] | None = None


def _simdi() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _yaz_atomik(yol: Path, veri: dict[str, Any]) -> None:
    yol.parent.mkdir(parents=True, exist_ok=True)
    gecici = yol.with_suffix(yol.suffix + ".tmp")
    gecici.write_text(json.dumps(veri, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(gecici, yol)


def _bos_kayit() -> dict[str, Any]:
    return {
        "version": 1,
        "profiles": [
            {
                "id": PROFIL1_ID,
                "ad": "Profil 1",
                "data_dir": "data",
                "olusturma": _simdi(),
            }
        ],
    }


def _kayitlar() -> dict[str, Any]:
    global _CACHE
    with _KILIT:
        if _CACHE is not None:
            return _CACHE
        if not REGISTRY_PATH.exists():
            veri = _bos_kayit()
            _yaz_atomik(REGISTRY_PATH, veri)
            _CACHE = veri
            return veri
        try:
            veri = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            veri = _bos_kayit()
            _yaz_atomik(REGISTRY_PATH, veri)
        if not isinstance(veri.get("profiles"), list) or not veri["profiles"]:
            veri = _bos_kayit()
            _yaz_atomik(REGISTRY_PATH, veri)
        _CACHE = veri
        return veri


def _kayitlari_yaz(veri: dict[str, Any]) -> None:
    global _CACHE
    with _KILIT:
        _yaz_atomik(REGISTRY_PATH, veri)
        _CACHE = veri


def _profil1_ayar_gocu() -> None:
    """Eski global config içindeki persona ayarını Profil 1'e taşır."""

    hedef = DATA_DIR / "profil.json"
    if hedef.exists():
        return
    kaynak = DATA_DIR / "config_overrides.json"
    if not kaynak.exists():
        return
    try:
        veri = json.loads(kaynak.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return
    tasinacak = {
        anahtar: veri[anahtar]
        for anahtar in ("persona_preset", "guven_skalasi_prompt")
        if anahtar in veri
    }
    if tasinacak:
        _yaz_atomik(hedef, tasinacak)


def kur() -> None:
    """Kayıt defterini, Profil 1'i ve aktif profil dosyasını hazırlar."""

    with _KILIT:
        PROFILER_DIR.mkdir(parents=True, exist_ok=True)
        kayitlar = _kayitlar()
        if not any(p.get("id") == PROFIL1_ID for p in kayitlar["profiles"]):
            kayitlar["profiles"].insert(0, _bos_kayit()["profiles"][0])
            _kayitlari_yaz(kayitlar)
        _profil1_ayar_gocu()
        if not ACTIVE_PATH.exists():
            _yaz_atomik(ACTIVE_PATH, {"id": kayitlar["profiles"][0]["id"]})


def profiller() -> list[dict[str, Any]]:
    """Kayıtlı profilleri oluşturma sırasına göre döner."""

    kur()
    return [dict(p) for p in _kayitlar()["profiles"]]


def profil_al(profil_id: str) -> dict[str, Any] | None:
    for kayit in _kayitlar()["profiles"]:
        if kayit.get("id") == profil_id:
            return dict(kayit)
    return None


def _aktif_dosya_oku() -> str | None:
    if not ACTIVE_PATH.exists():
        return None
    try:
        veri = json.loads(ACTIVE_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    pid = str(veri.get("id") or "")
    return pid if profil_al(pid) else None


def varsayilan_id() -> str:
    """Son kullanılan profili, yoksa ilk profili döner."""

    kur()
    pid = _aktif_dosya_oku()
    if pid:
        return pid
    return str(_kayitlar()["profiles"][0]["id"])


def aktif_id() -> str:
    pid = _AKTIF.get()
    if pid and profil_al(pid):
        return pid
    return varsayilan_id()


def aktif_profil() -> dict[str, Any]:
    kayit = profil_al(aktif_id())
    if kayit is None:
        kayit = _kayitlar()["profiles"][0]
    return dict(kayit)


def aktif_yap(profil_id: str) -> dict[str, Any]:
    kayit = profil_al(profil_id)
    if kayit is None:
        raise ValueError(f"Profil bulunamadı: {profil_id}")
    _AKTIF.set(profil_id)
    if _aktif_dosya_oku() != profil_id:
        _yaz_atomik(ACTIVE_PATH, {"id": profil_id})
    return kayit


def _dizin_coz(kayit: dict[str, Any]) -> Path:
    ham = str(kayit.get("data_dir") or "")
    if not ham:
        raise ValueError("Profil veri dizini tanımlı değil.")
    yol = (BASE_DIR / ham).resolve()
    kok = BASE_DIR.resolve()
    try:
        ortak = os.path.commonpath([str(yol), str(kok)])
    except ValueError:
        ortak = ""
    if ortak != str(kok):
        raise ValueError("Profil veri dizini proje dışında olamaz.")
    return yol


def dizin(profil_id: str) -> Path:
    kayit = profil_al(profil_id)
    if kayit is None:
        raise ValueError(f"Profil bulunamadı: {profil_id}")
    return _dizin_coz(kayit)


def aktif_dizin() -> Path:
    return dizin(aktif_id())


def db_yolu() -> Path:
    return aktif_dizin() / "app.db"


def veritabani_yollari() -> list[Path]:
    """Profil 1, kayıtlı çalışma alanları ve arşivlerdeki mevcut DB yollarını döner."""

    yollar: list[Path] = []
    gorulen: set[Path] = set()

    def _ekle(yol: Path) -> None:
        if not yol.exists():
            return
        cozum = yol.resolve()
        if cozum in gorulen:
            return
        gorulen.add(cozum)
        yollar.append(yol)

    _ekle(DATA_DIR / "app.db")
    for kayit in _kayitlar().get("profiles", []):
        if kayit.get("id") == PROFIL1_ID:
            continue
        try:
            _ekle(_dizin_coz(kayit) / "app.db")
        except ValueError:
            continue
    if ARSIV_DIR.exists():
        for klasor in sorted(ARSIV_DIR.iterdir()):
            if klasor.is_dir():
                _ekle(klasor / "app.db")
    return yollar


def prompts_yolu() -> Path:
    return aktif_dizin() / "prompts.yaml"


def ayar_yolu() -> Path:
    return aktif_dizin() / "profil.json"


def _alt_klasor(ad: str) -> Path:
    yol = aktif_dizin() / ad
    yol.mkdir(parents=True, exist_ok=True)
    return yol


def pp_cache() -> Path:
    return _alt_klasor("pp_cache")


def post_cache() -> Path:
    return _alt_klasor("post_cache")


def link_cache() -> Path:
    return _alt_klasor("link_cache")


def intel_cache() -> Path:
    return _alt_klasor("intel_cache")


def _yeni_id(kayitlar: dict[str, Any]) -> str:
    mevcut = {str(p.get("id") or "") for p in kayitlar["profiles"]}
    sira = 1
    while f"profil_{sira}" in mevcut:
        sira += 1
    return f"profil_{sira}"


def _ad_temizle(ad: str, yedek: str) -> str:
    temiz = " ".join((ad or "").split())[:60]
    return temiz or yedek


def olustur(ad: str, *, kopyala_profil_id: str | None = None) -> dict[str, Any]:
    """Yeni, tamamen izole bir profil oluşturur ve veritabanını hazırlar."""

    with _KILIT:
        kur()
        kayitlar = _kayitlar()
        pid = _yeni_id(kayitlar)
        kayit = {
            "id": pid,
            "ad": _ad_temizle(ad, f"Profil {pid.split('_')[-1]}"),
            "data_dir": f"data/profiller/{pid}",
            "olusturma": _simdi(),
        }
        hedef = _dizin_coz(kayit)
        hedef.mkdir(parents=True, exist_ok=False)
        kayitlar["profiles"].append(kayit)
        _kayitlari_yaz(kayitlar)

    try:
        _yaz_atomik(hedef / "profil.json", {})
        if kopyala_profil_id:
            kaynak = dizin(kopyala_profil_id)
            for dosya in ("prompts.yaml", "profil.json"):
                kaynak_dosya = kaynak / dosya
                if kaynak_dosya.exists():
                    shutil.copy2(kaynak_dosya, hedef / dosya)
        baglam_ile(pid, _db_kur)
    except Exception:
        with _KILIT:
            kayitlar = _kayitlar()
            kayitlar["profiles"] = [p for p in kayitlar["profiles"] if p.get("id") != pid]
            _kayitlari_yaz(kayitlar)
        shutil.rmtree(hedef, ignore_errors=True)
        raise
    return kayit


def _db_kur() -> None:
    import db

    db.kur()


def yeniden_adlandir(profil_id: str, ad: str) -> dict[str, Any]:
    with _KILIT:
        kayitlar = _kayitlar()
        for kayit in kayitlar["profiles"]:
            if kayit.get("id") == profil_id:
                kayit["ad"] = _ad_temizle(ad, str(kayit.get("ad") or profil_id))
                _kayitlari_yaz(kayitlar)
                return dict(kayit)
    raise ValueError(f"Profil bulunamadı: {profil_id}")


def arsivle(profil_id: str) -> Path:
    """Profili silmez; verisini `_arsiv` altına taşır."""

    if profil_id == PROFIL1_ID:
        raise ValueError("Profil 1 mevcut verileri taşıdığı için arşivlenemez.")
    with _KILIT:
        kayit = profil_al(profil_id)
        if kayit is None:
            raise ValueError(f"Profil bulunamadı: {profil_id}")
        kaynak = _dizin_coz(kayit)
        ARSIV_DIR.mkdir(parents=True, exist_ok=True)
        damga = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        hedef = ARSIV_DIR / f"{profil_id}_{damga}"
        if kaynak.exists():
            shutil.move(str(kaynak), str(hedef))
        kayitlar = _kayitlar()
        kayitlar["profiles"] = [p for p in kayitlar["profiles"] if p.get("id") != profil_id]
        _kayitlari_yaz(kayitlar)
        if _AKTIF.get() == profil_id:
            _AKTIF.set(None)
        if _aktif_dosya_oku() == profil_id or not _aktif_dosya_oku():
            _yaz_atomik(ACTIVE_PATH, {"id": kayitlar["profiles"][0]["id"]})
        return hedef


def arsiv_kalici_sil(arsiv_adi: str) -> Path:
    """`_arsiv` altındaki bir klasörü kalıcı olarak siler (geri alınamaz)."""

    temiz = (arsiv_adi or "").strip().strip("/\\")
    if not temiz or temiz in {".", ".."} or "/" in temiz or "\\" in temiz:
        raise ValueError(f"Geçersiz arşiv adı: {arsiv_adi!r}")
    with _KILIT:
        hedef = (ARSIV_DIR.resolve() / temiz).resolve()
        kok = ARSIV_DIR.resolve()
        if hedef != kok / temiz or kok not in hedef.parents:
            raise ValueError(f"Arşiv dizini dışında silme engellendi: {arsiv_adi!r}")
        if not hedef.exists() or not hedef.is_dir():
            raise ValueError(f"Arşiv bulunamadı: {arsiv_adi}")
        shutil.rmtree(hedef, ignore_errors=False)
        return hedef


def baglam_ile(profil_id: str, fonksiyon: Callable[..., _T], *args: Any, **kwargs: Any) -> _T:
    """Fonksiyonu belirtilen profil bağlamında çalıştırır (thread-safe)."""

    ctx = contextvars.copy_context()

    def _calistir() -> _T:
        _AKTIF.set(profil_id)
        return fonksiyon(*args, **kwargs)

    return ctx.run(_calistir)


def gorev_sarmala(fonksiyon: Callable[..., _T]) -> Callable[..., _T]:
    """ThreadPoolExecutor görevlerine aktif profil bağlamını taşır."""

    pid = aktif_id()

    def _sarmal(*args: Any, **kwargs: Any) -> _T:
        return baglam_ile(pid, fonksiyon, *args, **kwargs)

    return _sarmal
