"""P2-3 testleri: toplu cinsiyet sorgusu, log tabanlı bütçe tahmini, PASS3_GORSELLI ve temizlik."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import config
import db
from modules import classifier_v2, location_engine, profil, vlm_analyzer


def _izole_kur(monkeypatch, tmp_path: Path):
    base = tmp_path / "p23"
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


def test_classifier_v2_unused_bio_intel_removed() -> None:
    assert not hasattr(classifier_v2, "bio_intel")


def test_sinyaller_topla_tek_toplu_cinsiyet_sorgusu(monkeypatch, tmp_path: Path) -> None:
    token = _izole_kur(monkeypatch, tmp_path)
    try:
        hedef = {"username": "merkez", "full_name": "Merkez", "bio": "merhaba", "vlm_cinsiyet": "kadin", "vlm_cinsiyet_guven": 0.8}
        profil.baglam_ile(profil.PROFIL1_ID, db.kullanici_upsert, hedef)
        takipler = []
        for i in range(6):
            uname = f"arkadas_{i}"
            profil.baglam_ile(profil.PROFIL1_ID, db.kullanici_upsert, {"username": uname, "vlm_cinsiyet": "kadin"})
            takipler.append(("merkez", uname, "following"))
        profil.baglam_ile(profil.PROFIL1_ID, db.network_ekle_toplu, takipler)

        def yasak_kullanici_al(*_a: Any, **_kw: Any) -> None:
            raise AssertionError("db.kullanici_al döngü içinde çağrılmamalı")

        monkeypatch.setattr(db, "kullanici_al", yasak_kullanici_al)
        sinyaller = profil.baglam_ile(profil.PROFIL1_ID, classifier_v2._sinyaller_topla, hedef)
        assert sinyaller["network"]["cinsiyet"] == "kadin"
        assert sinyaller["network"]["guven"] == 0.60
    finally:
        profil._AKTIF.reset(token)


def test_ortalama_token_ve_butce_tahmini(monkeypatch, tmp_path: Path) -> None:
    token = _izole_kur(monkeypatch, tmp_path)
    try:
        # Log yokken varsayılan sabitlere düşer
        varsayilan = profil.baglam_ile(profil.PROFIL1_ID, classifier_v2.butce_tahmini, 100, "dengeli")
        assert varsayilan["kaynak"] == "varsayilan"
        assert varsayilan["tahmini_token"] == 350000

        # Aktif alana log ve pass oranları ekle (10 pass1, 5 pass2 -> %50, 2 pass3 -> %20)
        for i in range(10):
            satir: dict[str, Any] = {"username": f"u{i}", "pass1_ts": "2026-12-16T00:00:00+00:00"}
            if i < 5:
                satir["pass2_ts"] = "2026-12-16T00:01:00+00:00"
            if i < 2:
                satir["pass3_ts"] = "2026-12-16T00:02:00+00:00"
            profil.baglam_ile(profil.PROFIL1_ID, db.kullanici_upsert, satir)
            profil.baglam_ile(profil.PROFIL1_ID, db.api_kullanim_ekle, "m", "temel", f"u{i}", 1000, 100)
        profil.baglam_ile(profil.PROFIL1_ID, db.api_kullanim_ekle, "m", "pass2", "u0", 4000, 200)
        profil.baglam_ile(profil.PROFIL1_ID, db.api_kullanim_ekle, "m", "pass3", "u0", 6000, 200)

        dengeli = profil.baglam_ile(profil.PROFIL1_ID, classifier_v2.butce_tahmini, 10, "dengeli")
        assert dengeli["kaynak"] == "log_ortalamasi"
        assert dengeli["birim_token"] == 3000  # 1000 + 0.5 * 4000
        assert dengeli["tahmini_token"] == 30000

        derin = profil.baglam_ile(profil.PROFIL1_ID, classifier_v2.butce_tahmini, 10, "derin")
        assert derin["birim_token"] == 4200  # 1000 + 0.5 * 4000 + 0.2 * 6000

        # İzole başka çalışma alanında log yoksa yine varsayılana düşmeli
        b = profil.olustur("BosAlan")
        b_res = profil.baglam_ile(str(b["id"]), classifier_v2.butce_tahmini, 10, "dengeli")
        assert b_res["kaynak"] == "varsayilan"
    finally:
        profil._AKTIF.reset(token)


def test_pass3_gorselli_bayragi(monkeypatch, tmp_path: Path) -> None:
    token = _izole_kur(monkeypatch, tmp_path)
    try:
        profil.baglam_ile(
            profil.PROFIL1_ID,
            db.kullanici_upsert,
            {"username": "p3user", "pp_url": "https://ex/pp.jpg", "pp_hash": "h1"},
        )
        profil.baglam_ile(
            profil.PROFIL1_ID,
            db.post_ekle_toplu,
            [{"username": "p3user", "image_url": "https://ex/p1.jpg", "caption": "selam"}],
        )
        sahte_img = tmp_path / "img.jpg"
        sahte_img.write_bytes(b"jpg")

        monkeypatch.setattr(location_engine, "analiz_et", lambda *_a, **_kw: {})
        monkeypatch.setattr(vlm_analyzer, "_pp_indir", lambda *_a, **_kw: (sahte_img, "h1"))
        monkeypatch.setattr(vlm_analyzer, "_post_indir", lambda *_a, **_kw: sahte_img)
        monkeypatch.setattr(vlm_analyzer, "_data_uri", lambda *_a, **_kw: "data:image/jpeg;base64,AAA")

        yakalanan_gorseller: list[list[str]] = []

        def sahte_cagri(_model, _sys, _usr, imgs, **_kw):
            yakalanan_gorseller.append(list(imgs))
            return {
                "output": json.dumps(
                    {
                        "hesap_tipi": "gercek_kisi",
                        "hesap_tipi_guven": 0.9,
                        "cinsiyet": "kadin",
                        "cinsiyet_guven": 0.85,
                        "yas_araligi": "25-30",
                        "yas_guven": 0.8,
                        "cozulen_celiski": "ok",
                        "gerekce": "test",
                    }
                )
            }

        monkeypatch.setattr(vlm_analyzer, "_fal_cagri_hesapli", sahte_cagri)

        monkeypatch.setattr(config, "PASS3_GORSELLI", False)
        profil.baglam_ile(profil.PROFIL1_ID, classifier_v2.pass3_uzman_analiz, None, "p3user")
        assert yakalanan_gorseller[-1] == []

        monkeypatch.setattr(config, "PASS3_GORSELLI", True)
        profil.baglam_ile(profil.PROFIL1_ID, classifier_v2.pass3_uzman_analiz, None, "p3user")
        assert len(yakalanan_gorseller[-1]) == 2
    finally:
        profil._AKTIF.reset(token)
