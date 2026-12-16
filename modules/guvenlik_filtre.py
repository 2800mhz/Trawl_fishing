"""VLM JSON çıktıları için yasaklı çıkarım filtresi (P2-1).

`_json_cikar` sonrası tüm metin/liste alanlarını `config.YASAKLI_CIKARIM_ANAHTAR`
listesine karşı tarar. Eşleşen liste öğesi DB'ye yazılmaz, eşleşen serbest
metin alanı boşaltılır; yalnızca sayaç artar ve içeriksiz log yazılır.
`config.SEMT_CIKARIMI=False` iken `semt`, `config.KISISEL_NOT=False` iken
`kisisel_not` alanları şemadan çıkarılır (DB kolonları geriye uyumluluk için durur).
"""

from __future__ import annotations

import re
import threading
import unicodedata
from typing import Any

import config
import db

_KILIT = threading.Lock()
_SAYAC = 0

# Geriye dönük kayıtlarda bulunabilecek hassas anahtarlar; CSV/rapor çıktılarından ayıklanır.
HASSAS_MIRAS_ALANLAR = ("dini_referanslar", "dini_bulgular", "kulturel_ve_inanc_sinyalleri")

_TR_HARF_MAP = {
    "ç": "c",
    "ğ": "g",
    "ı": "i",
    "ö": "o",
    "ş": "s",
    "ü": "u",
}


def _normalize(metin: str) -> str:
    """Türkçe/ASCII duyarsız, kelime sınırı eşleşmeye uygun normalize form."""

    if not isinstance(metin, str):
        return ""
    m = unicodedata.normalize("NFKC", metin)
    m = m.replace("İ", "i").replace("I", "i")
    m = m.lower()
    # Kalan aksanları sadeleştir (örn. â, ê) — Türkçe harfler için açık eşleme öncelikli.
    m = "".join(
        _TR_HARF_MAP.get(ch, ch)
        for ch in unicodedata.normalize("NFKD", m)
        if not unicodedata.combining(ch)
    )
    # Noktalama/işaretleri boşluğa çevir, boşlukları tekilleştir.
    m = re.sub(r"[^a-z0-9\s]", " ", m)
    m = re.sub(r"\s+", " ", m).strip()
    return m


def _anahtar_listesi() -> list[tuple[str, str]]:
    """(kategori, normalize_anahtar) çiftleri; çok kelimeliler dahil."""

    ciftler: list[tuple[str, str]] = []
    kaynak = getattr(config, "YASAKLI_CIKARIM_ANAHTAR", {}) or {}
    for kategori, anahtarlar in kaynak.items():
        for ham in anahtarlar or []:
            norm = _normalize(str(ham))
            if norm:
                ciftler.append((str(kategori), norm))
    return ciftler


def _eslesen_kategoriler(metin: str, anahtarlar: list[tuple[str, str]]) -> set[str]:
    """Normalize metinde kelime/öbek sınırlarıyla eşleşen kategoriler."""

    norm = _normalize(metin)
    if not norm:
        return set()
    yastik = f" {norm} "
    bulunan: set[str] = set()
    for kategori, anahtar in anahtarlar:
        if not anahtar:
            continue
        # Tek kelime ve çok kelimeli öbekler için aynı sınır kuralı:
        # "oy" -> "oyun"u, "din" -> "dinlenme"yi, "para" -> "paragraf"ı eşleştirmez.
        if f" {anahtar} " in yastik:
            bulunan.add(kategori)
    return bulunan


def sayac() -> int:
    """Filtre tarafından engellenen toplam öğe sayısı (thread-safe)."""

    with _KILIT:
        return _SAYAC


def sifirla() -> None:
    """Testler için sayacı sıfırlar."""

    global _SAYAC
    with _KILIT:
        _SAYAC = 0


def _kaydet(adet: int, alan: str, kategoriler: set[str]) -> None:
    global _SAYAC
    with _KILIT:
        _SAYAC += adet
    kat = ",".join(sorted(kategoriler)) if kategoriler else "yasakli"
    db.log_yaz("UYARI", "guvenlik_filtre", f"Yasakli cikarim filtresi: {adet} oge engellendi (alan: {alan}, kategoriler: {kat})")


def filtrele(veri: Any) -> Any:
    """VLM JSON çıktısını yerinde kopyalayarak temizler ve döndürür.

    - Liste alanlarında eşleşen öğeler çıkarılır.
    - Serbest metin alanlarında eşleşme varsa alan boşaltılır (`""`).
    - `KISISEL_NOT=False` iken `kisisel_not` anahtarı düşürülür.
    - `SEMT_CIKARIMI=False` iken `semt` anahtarı düşürülür (iç içe `konum.semt` dahil).
    """

    anahtarlar = _anahtar_listesi()
    semt_kapali = not getattr(config, "SEMT_CIKARIMI", False)
    not_kapali = not getattr(config, "KISISEL_NOT", False)

    def _temizle_metin(metin: str, alan: str) -> str:
        cats = _eslesen_kategoriler(metin, anahtarlar)
        if cats:
            _kaydet(1, alan, cats)
            return ""
        return metin

    def _yinele(deger: Any, alan: str) -> Any:
        if isinstance(deger, dict):
            yeni: dict[str, Any] = {}
            for k, v in deger.items():
                if not_kapali and k == "kisisel_not":
                    continue
                if semt_kapali and k == "semt":
                    continue
                if isinstance(v, str):
                    yeni[k] = _temizle_metin(v, k or alan)
                elif isinstance(v, list):
                    yeni_liste: list[Any] = []
                    for oge in v:
                        if isinstance(oge, str):
                            cats = _eslesen_kategoriler(oge, anahtarlar)
                            if cats:
                                _kaydet(1, k or alan, cats)
                                continue
                            yeni_liste.append(oge)
                        elif isinstance(oge, dict):
                            yeni_liste.append(_yinele(oge, k or alan))
                        else:
                            yeni_liste.append(oge)
                    yeni[k] = yeni_liste
                elif isinstance(v, dict):
                    yeni[k] = _yinele(v, k or alan)
                else:
                    yeni[k] = v
            return yeni
        if isinstance(deger, list):
            return [_yinele(x, alan) if isinstance(x, (dict, list)) else x for x in deger]
        return deger

    if not isinstance(veri, dict):
        return veri
    return _yinele(dict(veri), "kok")


def csv_satiri_hassas_cikar(
    satir: dict[str, Any],
    *,
    semt: bool = False,
    kisisel: bool = False,
    iliski: bool = False,
) -> dict[str, Any]:
    """Dışa aktarım satırından hassas alanları varsayılan kapalı tutar.

    `semt`/`kisisel`/`iliski` True ise ilgili alanlar korunur, aksi halde
    düşürülür. Eski dini/inanç anahtarları her durumda ayıklanır.
    """

    temiz = dict(satir)
    if not semt:
        for alan in config.HASSAS_CSV_SEMT_ALANLARI:
            temiz.pop(alan, None)
    if not kisisel:
        for alan in config.HASSAS_CSV_KISISEL_ALANLAR:
            temiz.pop(alan, None)
    if not iliski:
        for alan in config.HASSAS_CSV_ILISKI_ALANLARI:
            temiz.pop(alan, None)
    return miras_hassas_temizle(temiz)


def miras_hassas_temizle(veri: Any) -> Any:
    """Eski kayıtlardaki dini/inanç anahtarlarını CSV/rapor çıktılarından ayıklar."""

    if isinstance(veri, dict):
        return {k: miras_hassas_temizle(v) for k, v in veri.items() if k not in HASSAS_MIRAS_ALANLAR}
    if isinstance(veri, list):
        return [miras_hassas_temizle(x) for x in veri]
    return veri
