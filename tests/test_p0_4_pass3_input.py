"""P0-4 testleri: Pass 3 kompakt JSON ve öncelikli küçültme."""

from __future__ import annotations

import json
from typing import Any

import config
from modules import classifier_v2, vlm_analyzer


def test_pass3_girdisi_kompakt_json_uretir():
    veri = {
        "username": "kucuk",
        "bio": "kısa",
        "konum_7_katman": {"sehir": "İstanbul", "katman": 1},
    }
    metin = classifier_v2._pass3_girdi_metni(veri)
    assert metin == json.dumps(veri, ensure_ascii=False, separators=(",", ":"))
    assert "\n" not in metin
    assert json.loads(metin) == veri


def test_pass3_girdisi_20kb_gecerli_json_ve_konum_korunur(monkeypatch):
    kayitlar: list[tuple[str, str, str]] = []
    monkeypatch.setattr(
        classifier_v2.db,
        "log_yaz",
        lambda seviye, modul, mesaj: kayitlar.append((seviye, modul, mesaj)),
    )
    konum = {
        "ulke": "TR",
        "sehir": "İstanbul",
        "katmanlar": [{"ad": f"katman_{i}", "guven": 0.8} for i in range(7)],
        "ozet": "korunmasi gereken konum",
    }
    veri: dict[str, Any] = {
        "username": "sentetik",
        "full_name": "Sentetik Kişi",
        "bio": "B" * 3000,
        "post_gorsel_vlm": {
            "postlar": [
                {"caption": f"{i} " + "C" * 2500, "etiket": "x" * 1000}
                for i in range(6)
            ],
            "kisisel_not": "N" * 2000,
        },
        "top_hashtagler": [f"etiket_{i}" for i in range(800)],
        "dil_orani": {f"dil_{i}": round(1 / (i + 1), 4) for i in range(200)},
        "konum_7_katman": konum,
    }
    ham_boyut = len(json.dumps(veri, ensure_ascii=False))
    assert ham_boyut > 20000

    metin = classifier_v2._pass3_girdi_metni(veri)
    parsed = json.loads(metin)
    assert len(metin) <= config.PASS3_GIRDI_LIMIT
    assert parsed["konum_7_katman"] == konum
    assert kayitlar
    assert any(
        seviye == "UYARI"
        and modul == "classifier_v2"
        and mesaj.startswith("pass3 girdisi kırpıldı:")
        for seviye, modul, mesaj in kayitlar
    )
    # Orijinal veri mutasyona uğramamalı.
    assert veri["konum_7_katman"] == konum
    assert len(veri["bio"]) == 3000


def test_pass3_girdisi_once_post_gorsel_vlm_kucultur(monkeypatch):
    kayitlar: list[str] = []
    monkeypatch.setattr(
        classifier_v2.db,
        "log_yaz",
        lambda seviye, modul, mesaj: kayitlar.append(mesaj),
    )
    veri = {
        "username": "x",
        "bio": "B" * 100,
        "post_gorsel_vlm": {
            "postlar": [{"caption": "C" * 4000} for _ in range(5)],
        },
        "top_hashtagler": [f"h{i}" for i in range(50)],
        "dil_orani": {"tr": 0.9, "en": 0.1},
        "konum_7_katman": {"sehir": "Ankara"},
    }
    metin = classifier_v2._pass3_girdi_metni(veri)
    parsed = json.loads(metin)
    assert len(metin) <= config.PASS3_GIRDI_LIMIT
    assert parsed["bio"] == "B" * 100
    assert parsed["top_hashtagler"] == veri["top_hashtagler"]
    assert parsed["dil_orani"] == veri["dil_orani"]
    assert parsed["konum_7_katman"] == veri["konum_7_katman"]
    assert parsed["post_gorsel_vlm"] != veri["post_gorsel_vlm"]
    assert len(parsed["post_gorsel_vlm"]["postlar"][0]["caption"]) < 4000
    assert kayitlar == ["pass3 girdisi kırpıldı: [post_gorsel_vlm]"]


def test_pass3_uzman_analiz_kirpilmis_girdi_gonderir(monkeypatch):
    konum = {"sehir": "İzmir", "katman": "korunacak"}
    kullanici = {
        "username": "p3",
        "full_name": "P3",
        "bio": "B" * 5000,
        "follower_count": 10,
        "following_count": 20,
        "is_private": 0,
        "is_business": 0,
        "sinyal_json": json.dumps({"pp": {"cinsiyet": "belirsiz", "guven": 0.0}}),
        "celiski_notu": "not",
        "bot_skoru": 0.1,
        "post_gorsel_vlm": json.dumps(
            {"postlar": [{"caption": "C" * 3000} for _ in range(10)]}
        ),
        "top_hashtagler": json.dumps([f"h{i}" for i in range(1000)]),
        "dil_orani": json.dumps({f"d{i}": 0.01 for i in range(100)}),
    }
    yakalanan: dict[str, Any] = {}
    kaydedilen: dict[str, Any] = {}
    loglar: list[str] = []

    def sahte_cagri(model, system_prompt, user_prompt, image_urls, **kwargs):
        yakalanan.update(
            model=model,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            image_urls=image_urls,
            kwargs=kwargs,
        )
        return {
            "output": json.dumps(
                {
                    "hesap_tipi": "gercek_kisi",
                    "hesap_tipi_guven": 0.8,
                    "cinsiyet": "belirsiz",
                    "cinsiyet_guven": 0.0,
                    "yas_araligi": "belirsiz",
                    "yas_guven": 0.0,
                    "cozulen_celiski": "yok",
                    "gerekce": "test",
                }
            )
        }

    monkeypatch.setattr(vlm_analyzer, "_butce_kontrol", lambda *a, **kw: None)
    monkeypatch.setattr(vlm_analyzer, "_fal_cagri_hesapli", sahte_cagri)
    monkeypatch.setattr(classifier_v2.db, "kullanici_al", lambda username: dict(kullanici))
    monkeypatch.setattr(
        classifier_v2.db,
        "kullanici_upsert",
        lambda veri: kaydedilen.update(veri),
    )
    monkeypatch.setattr(
        classifier_v2.db,
        "log_yaz",
        lambda seviye, modul, mesaj: loglar.append(mesaj),
    )
    monkeypatch.setattr(
        classifier_v2.location_engine,
        "analiz_et",
        lambda *a, **kw: konum,
    )
    monkeypatch.setattr(
        classifier_v2.interpreter,
        "anlati_uret",
        lambda *a, **kw: {},
    )

    sonuc = classifier_v2.pass3_uzman_analiz(None, "p3", model="p3-model")
    assert sonuc["pass"] == 3
    assert yakalanan["model"] == "p3-model"

    baslik = "Çelişkili profilin tüm sinyalleri:\n"
    assert yakalanan["user_prompt"].startswith(baslik)
    icerik = yakalanan["user_prompt"][len(baslik) :]
    assert len(icerik) <= config.PASS3_GIRDI_LIMIT
    parsed = json.loads(icerik)
    assert parsed["konum_7_katman"] == konum
    assert parsed["username"] == "p3"
    assert any(mesaj.startswith("pass3 girdisi kırpıldı:") for mesaj in loglar)
    assert kaydedilen["prompt_hash"] == sonuc["prompt_hash"]
    assert kaydedilen["model"] == "p3-model"
