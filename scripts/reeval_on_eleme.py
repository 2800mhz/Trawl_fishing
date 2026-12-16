"""Ön eleme (bot/boş profil) kararlarını yeni kurallarla yeniden değerlendirir.

Kullanım:
    python scripts/reeval_on_eleme.py --profil profil_1 --dry-run
    python scripts/reeval_on_eleme.py --profil profil_1 --apply

`--profil` zorunludur; varsayılan davranış `--dry-run`'dır. `--apply` çalışma
alanının DB'sini güncellemeden önce yedek alır. Başka çalışma alanlarına
dokunulmaz.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

KOK = Path(__file__).resolve().parent.parent
if str(KOK) not in sys.path:
    sys.path.insert(0, str(KOK))

import db
from modules import profil, quality

ON_ELEME_PREFIX = "Ön eleme%"


def _db_yolu(profil_id: str) -> Path:
    profil.kur()
    if profil.profil_al(profil_id) is None:
        gecerli = ", ".join(str(p.get("id")) for p in profil.profiller() if p.get("id"))
        raise ValueError(f"Profil bulunamadı: {profil_id} (geçerli: {gecerli})")
    return profil.dizin(profil_id) / "app.db"


def adaylari_oku(db_yolu: Path) -> list[dict[str, Any]]:
    """Seçili DB'de on_eleme=1 veya eski ön eleme gerekçesi olan kullanıcıları okur."""

    if not db_yolu.exists():
        raise FileNotFoundError(f"Veritabanı bulunamadı: {db_yolu}")
    uri = f"file:{quote(db_yolu.resolve().as_posix(), safe='/:')}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        kolonlar = {
            row[1] for row in conn.execute("PRAGMA table_info(kullanicilar)").fetchall()
        }
        if not kolonlar:
            raise ValueError("kullanicilar tablosu bulunamadı.")
        if "on_eleme" in kolonlar:
            sql = (
                "SELECT * FROM kullanicilar "
                "WHERE on_eleme=1 OR siniflandirma_gerekcesi LIKE ? "
                "ORDER BY username"
            )
        else:
            sql = (
                "SELECT * FROM kullanicilar "
                "WHERE siniflandirma_gerekcesi LIKE ? "
                "ORDER BY username"
            )
        return [dict(row) for row in conn.execute(sql, (ON_ELEME_PREFIX,)).fetchall()]
    finally:
        conn.close()


def _guncelleme(row: dict[str, Any], bilgi: dict[str, Any], grup: str) -> dict[str, Any]:
    username = row["username"]
    if grup == "bos_profil":
        simdi = db.utc_simdi()
        return {
            "username": username,
            "hesap_tipi": "bos_profil",
            "hesap_tipi_guven": 0.0,
            "gerceklik_skoru": 0.0,
            "vlm_cinsiyet": "belirsiz",
            "vlm_cinsiyet_guven": 0.0,
            "bot_skoru": bilgi["bot_skoru"],
            "bot_alt_sinyaller": json.dumps(bilgi, ensure_ascii=False),
            "siniflandirma_gerekcesi": "Ön eleme boş profil: "
            + ("; ".join(bilgi.get("nedenler") or []) or "profil bilgisi yok"),
            "on_eleme": 1,
            "pass1_ts": row.get("pass1_ts") or simdi,
            "vlm_ts": row.get("vlm_ts") or simdi,
        }
    if grup == "kuyruk":
        return {
            "username": username,
            "pass1_ts": None,
            "vlm_ts": None,
            "hesap_tipi": None,
            "hesap_tipi_guven": None,
            "gerceklik_skoru": None,
            "siniflandirma_gerekcesi": None,
            "bot_skoru": bilgi["bot_skoru"],
            "bot_alt_sinyaller": json.dumps(bilgi, ensure_ascii=False),
            "on_eleme": 0,
        }
    return {"username": username, "on_eleme": 1}


def degerlendir(satirlar: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Kayıtları yeni kurallarla gruplar: bos_profil / kuyruk / bot."""

    kayitlar: list[dict[str, Any]] = []
    sayim = {"toplam": 0, "bos_profil": 0, "kuyruk": 0, "bot": 0}
    for row in satirlar:
        bilgi = quality.bot_skoru_hesapla(
            row,
            postlar=None,
            pp_tipi=row.get("pp_tipi"),
        )
        if bilgi.get("bot_etiket") == "bos_profil":
            grup = "bos_profil"
        elif bilgi.get("bot_etiket") == "bot_supheli":
            grup = "bot"
        else:
            grup = "kuyruk"
        kayitlar.append(
            {
                "username": row["username"],
                "grup": grup,
                "bilgi": bilgi,
                "guncelleme": _guncelleme(row, bilgi, grup),
            }
        )
        sayim["toplam"] += 1
        sayim[grup] += 1
    return kayitlar, sayim


def uygula(profil_id: str, kayitlar: list[dict[str, Any]], db_yolu: Path) -> Path | None:
    yedek = db.yedek_al(db_yolu)

    def _yaz() -> None:
        for kayit in kayitlar:
            db.kullanici_upsert(kayit["guncelleme"])

    profil.baglam_ile(profil_id, _yaz)
    return yedek


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Ön eleme kararlarını yeni kurallarla yeniden değerlendirir."
    )
    parser.add_argument("--profil", required=True, help="Çalışma alanı kimliği (örn. profil_1)")
    mod = parser.add_mutually_exclusive_group()
    mod.add_argument("--dry-run", action="store_true", help="Yalnızca sayıları yazdır (varsayılan)")
    mod.add_argument("--apply", action="store_true", help="Yedek alıp değişiklikleri uygula")
    args = parser.parse_args(argv)
    uygula_mi = bool(args.apply)

    try:
        db_yolu = _db_yolu(args.profil)
        if uygula_mi:
            profil.baglam_ile(args.profil, db.kur)
        satirlar = adaylari_oku(db_yolu)
    except (ValueError, FileNotFoundError, sqlite3.Error) as exc:
        print(f"Hata: {exc}", file=sys.stderr)
        return 1

    kayitlar, sayim = degerlendir(satirlar)
    print(f"Profil: {args.profil}")
    print(f"Veritabanı: {db_yolu}")
    print(f"Mod: {'apply' if uygula_mi else 'dry-run'}")
    print(f"Hedef kayıt: {sayim['toplam']}")
    print(f"  bos_profil: {sayim['bos_profil']}")
    print(f"  VLM kuyruğuna dönecek: {sayim['kuyruk']}")
    print(f"  Bot olarak kalacak: {sayim['bot']}")

    if uygula_mi:
        yedek = uygula(args.profil, kayitlar, db_yolu)
        print(f"Uygulandı: {sayim['toplam']} kayıt güncellendi.")
        if yedek is not None:
            print(f"Yedek: {yedek}")
    return 0


def _akis_utf8_yap() -> None:
    for akis in (sys.stdout, sys.stderr):
        reconfigure = getattr(akis, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8")
        except (OSError, ValueError):
            continue


if __name__ == "__main__":
    _akis_utf8_yap()
    raise SystemExit(main())
