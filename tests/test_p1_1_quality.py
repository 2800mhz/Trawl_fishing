"""P1-1 testleri: spam regex ayrımı, NFKC, sembol/emoji kuralı ve isimde rakam."""

from __future__ import annotations

import pytest

from modules import bio_parser, quality


def _bio_skoru(bio: str) -> dict:
    return quality.bot_skoru_hesapla(
        {"username": "test", "full_name": "Ayşe", "bio": bio},
        postlar=None,
        meta_cekildi=False,
    )


@pytest.mark.parametrize(
    "ifade",
    ["onlyfans", "usdt", "airdrop", "giveaway", "dm for promo", "btc", "forex", "kripto", "18+"],
)
def test_guclu_spam_kelimeleri_040_puan_verir(ifade):
    sonuc = _bio_skoru(ifade)
    assert sonuc["kategori_puanlari"]["dilsel"] == pytest.approx(0.40)
    assert any("Güçlü" in neden for neden in sonuc["nedenler"])
    assert not any("Belirsiz" in neden for neden in sonuc["nedenler"])


@pytest.mark.parametrize(
    "ifade",
    ["trading", "yatırım", "kazanç", "promo", "crypto", "eth"],
)
def test_belirsiz_spam_kelimeleri_010_puan_verir(ifade):
    sonuc = _bio_skoru(ifade)
    assert sonuc["kategori_puanlari"]["dilsel"] == pytest.approx(0.10)
    assert any("Belirsiz" in neden for neden in sonuc["nedenler"])
    assert not any("Güçlü" in neden for neden in sonuc["nedenler"])


def test_18_arti_kelime_siniri_ve_promo_cift_sayimi():
    assert _bio_skoru("yaş 18+ ve parti")["kategori_puanlari"]["dilsel"] == pytest.approx(0.40)
    assert _bio_skoru("18+onlyfans")["kategori_puanlari"]["dilsel"] == pytest.approx(0.40)
    assert _bio_skoru("dm for promo")["kategori_puanlari"]["dilsel"] == pytest.approx(0.40)
    assert _bio_skoru("onlyfans + crypto")["kategori_puanlari"]["dilsel"] == pytest.approx(0.50)
    assert _bio_skoru("promo crypto")["kategori_puanlari"]["dilsel"] == pytest.approx(0.10)


def test_kelime_ortasi_eslesme_ve_turkce_buyuk_harf():
    assert _bio_skoru("ethereum merkezi")["kategori_puanlari"]["dilsel"] == 0.0
    assert _bio_skoru("bitcoin madenciliği")["kategori_puanlari"]["dilsel"] == 0.0
    assert _bio_skoru("YATIRIM DANIŞMANI")["kategori_puanlari"]["dilsel"] == pytest.approx(0.10)
    assert _bio_skoru("ONLYFANS")["kategori_puanlari"]["dilsel"] == pytest.approx(0.40)


def test_nfkc_stilize_unicode_spam_yakalanir():
    assert _bio_skoru("𝐤𝐫𝐢𝐩𝐭𝐨")["kategori_puanlari"]["dilsel"] == pytest.approx(0.40)
    assert _bio_skoru("𝐨𝐧𝐥𝐲𝐟𝐚𝐧𝐬")["kategori_puanlari"]["dilsel"] == pytest.approx(0.40)
    assert _bio_skoru("ｃｒｙｐｔｏ")["kategori_puanlari"]["dilsel"] == pytest.approx(0.10)
    assert bio_parser.metin_normalize("𝐤𝐫𝐢𝐩𝐭𝐨") == "kripto"
    assert bio_parser.metin_normalize(None) == ""


@pytest.mark.parametrize(
    "bio",
    [
        "🖤🖤🖤🖤🖤🖤🖤🖤",
        "✨🌸💫🌙⭐💫🌸✨",
        "!!!!!!!!!!!!",
        "kahve ☕ | • ~ / – — ☕☕☕☕",
        "yazılım • tasarım | müzik ~ fotoğraf – film — kitap / kahve",
    ],
)
def test_emoji_sembol_ve_ayiricilar_puan_vermez(bio):
    sonuc = _bio_skoru(bio)
    assert sonuc["kategori_puanlari"]["dilsel"] == 0.0
    assert not any("anlamsız" in neden.lower() for neden in sonuc["nedenler"])


def test_gercek_anlamsiz_sembol_dizisi_dusuk_puan_verir():
    sonuc = _bio_skoru("▓▒░▓▒░▓▒░▓▒░")
    assert sonuc["kategori_puanlari"]["dilsel"] == pytest.approx(0.05)
    assert any("anlamsız" in neden.lower() for neden in sonuc["nedenler"])


@pytest.mark.parametrize("isim", ["Ahmet 1905", "Mehmet 35", "Ayşe 1923", "Ali 01", "Veli 81"])
def test_isimde_yil_ve_plaka_kodu_puan_vermez(isim):
    sonuc = quality.bot_skoru_hesapla(
        {"username": "test", "full_name": isim},
        postlar=None,
        meta_cekildi=False,
    )
    assert sonuc["kategori_puanlari"]["isim"] == 0.0


def test_isimde_yil_ve_plaka_siniri_disi_rastgele_rakam_sayilir():
    assert quality._rastgele_rakam_sayisi("Ahmet 1880") == 4
    assert quality._rastgele_rakam_sayisi("Ahmet 2031") == 4
    assert quality._rastgele_rakam_sayisi("Ahmet 1881") == 0
    assert quality._rastgele_rakam_sayisi("Ahmet 2030") == 0
    assert quality._rastgele_rakam_sayisi("Mehmet 82") == 2
    sonuc = quality.bot_skoru_hesapla(
        {"username": "test", "full_name": "Ahmet 1880"},
        postlar=None,
        meta_cekildi=False,
    )
    assert sonuc["kategori_puanlari"]["isim"] == pytest.approx(0.30)


def test_username_rakamlari_isim_skoruna_girmez():
    sonuc = quality.bot_skoru_hesapla(
        {"username": "ahmet1234567890", "full_name": "Ahmet"},
        postlar=None,
        meta_cekildi=False,
    )
    assert sonuc["kategori_puanlari"]["isim"] == 0.0
    assert sonuc["bot_skoru"] == 0.0
