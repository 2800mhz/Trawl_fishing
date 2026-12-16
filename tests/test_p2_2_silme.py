"""P2-2 testleri: kisi sil/disa aktar, saklama temizligi, arsiv kalici silme."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

import config
import db
from modules import guvenlik_filtre, profil


def _izole_kur(monkeypatch, tmp_path):
    base = tmp_path / "p22"
    data = base / "data"
    profiler_dir = data / "profiller"
    profiler_dir.mkdir(parents=True)
    monkeypatch.setattr(profil, "BASE_DIR", base)
    monkeypatch.setattr(profil, "DATA_DIR", data)
    monkeypatch.setattr(profil, "PROFILER_DIR", profiler_dir)
    monkeypatch.setattr(profil, "REGISTRY_PATH", profiler_dir / "registry.json")
    monkeypatch.setattr(profil, "ACTIVE_PATH", profiler_dir / "aktif.json")
    monkeypatch.setattr(profil, "ARSIV_DIR", profiler_dir / "_arsiv")
    monkeypatch.setattr(profil, "_CACHE", None)
    monkeypatch.setattr(db, "bugun_token_toplam_global", lambda *a, **kw: 0)
    token = profil._AKTIF.set(None)
    profil.kur()
    profil.baglam_ile(profil.PROFIL1_ID, db.kur)
    return token


def _ekle(pid: str, username: str, **alanlar: Any) -> None:
    profil.baglam_ile(pid, db.kullanici_upsert, {"username": username, **alanlar})


def _db_satir(db_yolu, sql: str, params: tuple = ()):
    conn = sqlite3.connect(db_yolu)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def test_saklama_varsayilan_ve_kvkk_metni() -> None:
    assert int(config.SAKLAMA_GUN) == 90
    assert "fal.ai/OpenRouter" in config.YURT_DISI_AKTARIM_METNI
    assert "KVKK m.9" in config.YURT_DISI_AKTARIM_METNI
    assert "fal.ai/OpenRouter" in config.YURT_DISI_AKTARIM_METNI_EN


def test_kisi_disa_aktar_json_uyumlu(monkeypatch, tmp_path) -> None:
    token = _izole_kur(monkeypatch, tmp_path)
    try:
        _ekle(profil.PROFIL1_ID, "aktar_hedef", full_name="Hedef", bio="merhaba")
        profil.baglam_ile(
            profil.PROFIL1_ID,
            db.post_ekle_toplu,
            [{"username": "aktar_hedef", "caption": "selam", "image_hash": "h1"}],
        )
        profil.baglam_ile(
            profil.PROFIL1_ID, db.network_ekle_toplu, [("aktar_hedef", "komsu", "following")]
        )
        veri = profil.baglam_ile(profil.PROFIL1_ID, db.kisi_disa_aktar, "aktar_hedef")
        assert veri["bulundu"] is True
        assert veri["kullanici"]["username"] == "aktar_hedef"
        assert len(veri["postlar"]) == 1
        assert len(veri["network"]) == 1
        json.dumps(veri, ensure_ascii=False)
        bos = profil.baglam_ile(profil.PROFIL1_ID, db.kisi_disa_aktar, "yok_kisi")
        assert bos["bulundu"] is False
    finally:
        profil._AKTIF.reset(token)


def test_kisi_sil_yalnizca_aktif_alan(monkeypatch, tmp_path) -> None:
    token = _izole_kur(monkeypatch, tmp_path)
    try:
        b = profil.olustur("B")
        b_id = str(b["id"])
        _ekle(profil.PROFIL1_ID, "ortak_kisi", full_name="A", bio="a")
        _ekle(profil.PROFIL1_ID, "kontrol_kisi", full_name="K", bio="k")
        _ekle(b_id, "ortak_kisi", full_name="B", bio="b")
        profil.baglam_ile(b_id, db.kisi_sil, "ortak_kisi", False)
        assert profil.baglam_ile(b_id, db.kullanici_al, "ortak_kisi") is None
        kalan_a = profil.baglam_ile(profil.PROFIL1_ID, db.kullanici_al, "ortak_kisi")
        assert kalan_a is not None and kalan_a["full_name"] == "A"
        kontrol = profil.baglam_ile(profil.PROFIL1_ID, db.kullanici_al, "kontrol_kisi")
        assert kontrol is not None and kontrol["bio"] == "k"
    finally:
        profil._AKTIF.reset(token)


def test_kisi_sil_tum_alanlar_ve_arsiv(monkeypatch, tmp_path) -> None:
    token = _izole_kur(monkeypatch, tmp_path)
    try:
        b = profil.olustur("Barsiv")
        b_id = str(b["id"])
        _ekle(profil.PROFIL1_ID, "sil_hedef", full_name="A")
        _ekle(b_id, "sil_hedef", full_name="B")
        profil.baglam_ile(b_id, db.post_ekle_toplu, [{"username": "sil_hedef", "caption": "x"}])
        arsiv_dizin = profil.arsivle(b_id)
        arsiv_db = arsiv_dizin / "app.db"
        assert _db_satir(arsiv_db, "SELECT username FROM kullanicilar WHERE username=?", ("sil_hedef",))
        sonuc = profil.baglam_ile(profil.PROFIL1_ID, db.kisi_sil, "sil_hedef", True)
        assert sonuc["db"] >= 2
        assert profil.baglam_ile(profil.PROFIL1_ID, db.kullanici_al, "sil_hedef") is None
        assert not _db_satir(arsiv_db, "SELECT username FROM kullanicilar WHERE username=?", ("sil_hedef",))
        assert not _db_satir(arsiv_db, "SELECT * FROM postlar WHERE username=?", ("sil_hedef",))
    finally:
        profil._AKTIF.reset(token)


def test_kisi_sil_cache_ve_log_siniri(monkeypatch, tmp_path) -> None:
    token = _izole_kur(monkeypatch, tmp_path)
    try:
        _ekle(profil.PROFIL1_ID, "hedefx", full_name="X", pp_hash="ppx123")
        _ekle(profil.PROFIL1_ID, "hedefxy", full_name="XY", pp_hash="ppy456")
        pp_dir = profil.dizin(profil.PROFIL1_ID) / "pp_cache"
        pp_dir.mkdir(parents=True, exist_ok=True)
        (pp_dir / "ppx123.jpg").write_bytes(b"x")
        (pp_dir / "ppy456.jpg").write_bytes(b"y")
        profil.baglam_ile(profil.PROFIL1_ID, db.log_yaz, "INFO", "vlm", "Temel analiz tamamlandı: hedefx (x).")
        profil.baglam_ile(profil.PROFIL1_ID, db.log_yaz, "INFO", "vlm", "Temel analiz tamamlandı: hedefxy (y).")
        profil.baglam_ile(profil.PROFIL1_ID, db.kisi_sil, "hedefx", False)
        assert not (pp_dir / "ppx123.jpg").exists()
        assert (pp_dir / "ppy456.jpg").exists()
        kalan_log = profil.baglam_ile(profil.PROFIL1_ID, db.log_son, 50)
        vlm_mesajlar = [r["mesaj"] for r in kalan_log if r["modul"] == "vlm"]
        assert not any("hedefx (" in m for m in vlm_mesajlar)
        assert any("hedefxy (" in m for m in vlm_mesajlar)
    finally:
        profil._AKTIF.reset(token)


def test_eski_kayitlari_sil_ve_sinirsiz(monkeypatch, tmp_path) -> None:
    token = _izole_kur(monkeypatch, tmp_path)
    try:
        _ekle(profil.PROFIL1_ID, "eski_kisi", full_name="Eski")
        _ekle(profil.PROFIL1_ID, "yeni_kisi", full_name="Yeni")
        db_yolu = profil.dizin(profil.PROFIL1_ID) / "app.db"
        eski_iso = (datetime.now(UTC) - timedelta(days=120)).isoformat()
        conn = sqlite3.connect(db_yolu)
        try:
            with conn:
                conn.execute(
                    "UPDATE kullanicilar SET guncelleme_ts=?, toplanma_ts=? WHERE username=?",
                    (eski_iso, eski_iso, "eski_kisi"),
                )
        finally:
            conn.close()
        post_dir = profil.dizin(profil.PROFIL1_ID) / "post_cache"
        post_dir.mkdir(parents=True, exist_ok=True)
        eski_dosya = post_dir / "eski.jpg"
        eski_dosya.write_bytes(b"e")
        eski_mtime = (datetime.now(UTC) - timedelta(days=120)).timestamp()
        os.utime(eski_dosya, (eski_mtime, eski_mtime))
        sonuc = profil.baglam_ile(profil.PROFIL1_ID, db.eski_kayitlari_sil, 90)
        assert sonuc["kullanici"] >= 1
        assert profil.baglam_ile(profil.PROFIL1_ID, db.kullanici_al, "eski_kisi") is None
        assert profil.baglam_ile(profil.PROFIL1_ID, db.kullanici_al, "yeni_kisi") is not None
        assert not eski_dosya.exists()
        bos = profil.baglam_ile(profil.PROFIL1_ID, db.eski_kayitlari_sil, 0)
        assert bos["kullanici"] == 0 and bos["db"] == 0
    finally:
        profil._AKTIF.reset(token)


def test_arsiv_kalici_sil(monkeypatch, tmp_path) -> None:
    token = _izole_kur(monkeypatch, tmp_path)
    try:
        b = profil.olustur("Silinecek")
        b_id = str(b["id"])
        arsiv_dizin = profil.arsivle(b_id)
        ad = arsiv_dizin.name
        cikti = profil.arsiv_kalici_sil(ad)
        assert not cikti.exists()
        try:
            profil.arsiv_kalici_sil(ad)
            assert False, "ikinci silme hata vermeli"
        except ValueError:
            pass
        try:
            profil.arsiv_kalici_sil("../kacis")
            assert False, "yol kacisi engellenmeli"
        except ValueError:
            pass
    finally:
        profil._AKTIF.reset(token)


def test_csv_hassas_alan_varsayilan_kapali() -> None:
    satir = {
        "username": "u",
        "semt": "Kadikoy",
        "vlm_kisisel_not": "not",
        "derin_vlm_kisisel_not": "derin",
        "iliski_durumu": "belirsiz",
        "iliski_kaniti": "kanit",
        "sehir": "istanbul",
        "dini_referanslar": ["a"],
    }
    kapal = guvenlik_filtre.csv_satiri_hassas_cikar(dict(satir))
    assert "semt" not in kapal
    assert "vlm_kisisel_not" not in kapal
    assert "derin_vlm_kisisel_not" not in kapal
    assert "iliski_durumu" not in kapal
    assert "dini_referanslar" not in kapal
    assert kapal["sehir"] == "istanbul"
    acik = guvenlik_filtre.csv_satiri_hassas_cikar(dict(satir), semt=True, kisisel=True, iliski=True)
    assert acik["semt"] == "Kadikoy"
    assert acik["vlm_kisisel_not"] == "not"
    assert acik["iliski_durumu"] == "belirsiz"
    assert "dini_referanslar" not in acik
