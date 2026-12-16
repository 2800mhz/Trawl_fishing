"""Profil detay: gerçekçi sınıflandırma, bio entity araştırması, kapsamlı OSINT raporu, postlar ve network."""

from __future__ import annotations

import json
from typing import Any

import pandas as pd
import plotly.express as px
import streamlit as st

import config
import db
import ig_client
from config import KVKK_UYARISI, TEMEL_POST_SAYISI
from modules import (
    bio_parser,
    classifier_v2,
    guvenlik_filtre,
    interpreter,
    location_engine,
    quality,
    ui,
    vlm_analyzer,
)

ui.tema_uygula()
st.title(ui.t("Profil Detay", "Profile Intelligence"))
st.warning(ui.t(KVKK_UYARISI, "This tool collects personal data (OSINT). Usage responsibility belongs to the user."))
db.kur()


def _json_liste(deger: Any) -> list[Any]:
    if not deger:
        return []
    if isinstance(deger, list):
        return deger
    try:
        okunan = json.loads(deger)
        return okunan if isinstance(okunan, list) else []
    except (json.JSONDecodeError, TypeError):
        return []


def _json_obje(deger: Any) -> dict[str, Any]:
    if not deger:
        return {}
    if isinstance(deger, dict):
        return deger
    try:
        okunan = json.loads(deger)
        return okunan if isinstance(okunan, dict) else {}
    except (json.JSONDecodeError, TypeError):
        return {}


def _bar_etiketler(deger: Any, etiket_alani: str, sayi_alani: str = "sayi") -> pd.DataFrame:
    liste = _json_liste(deger)
    satirlar = []
    for item in liste:
        if isinstance(item, dict):
            etiket = item.get(etiket_alani) or item.get("konum") or item.get("hashtag") or item.get("emoji") or item.get(0)
            sayi = item.get(sayi_alani) or item.get("count") or item.get(1) or 1
            satirlar.append({"etiket": etiket, "sayi": sayi})
        else:
            satirlar.append({"etiket": str(item), "sayi": 1})
    return pd.DataFrame(satirlar) if satirlar else pd.DataFrame(columns=["etiket", "sayi"])


def _chart_bar(df: pd.DataFrame, title: str) -> None:
    if df.empty:
        st.info("Veri yok.")
    else:
        fig = ui.plotly_tema(px.bar(df, x="sayi", y="etiket", orientation="h", title=title))
        st.plotly_chart(fig, width="stretch")


arama = st.text_input(ui.t("Username arama", "Search username"), placeholder="username").strip().lstrip("@").lower()
username = arama

if not username:
    st.info("Profil detayı için username girin.")
    st.warning(KVKK_UYARISI)
    st.stop()

kullanici = db.kullanici_al(username)
if not kullanici:
    st.warning("Kullanıcı bulunamadı.")
    st.warning(KVKK_UYARISI)
    st.stop()

postlar = db.son_postlar(username, TEMEL_POST_SAYISI)
following = db.network_listele(username, "following")
follower = db.network_listele(username, "follower")

# ------------------------------ 1. Meta ------------------------------
st.subheader("1. Meta")
col1, col2 = st.columns([1, 3])
with col1:
    pp_url = kullanici.get("pp_url") or ""
    if pp_url:
        try:
            st.image(pp_url, caption=kullanici.get("full_name") or username, width=180)
        except Exception:
            st.caption("Profil fotoğrafı gösterilemedi.")
    else:
        st.caption("Profil fotoğrafı yok.")
with col2:
    st.write(f"**Kullanıcı:** `{kullanici['username']}` · **İsim:** {kullanici.get('full_name') or '-'}")
    st.write(f"**Bio:** {kullanici.get('bio') or '-'}")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Takipçi", kullanici.get("follower_count") or 0)
    m2.metric("Takip", kullanici.get("following_count") or 0)
    m3.metric("Gizli", "Evet" if kullanici.get("is_private") else "Hayır")
    m4.metric("Hesap Yaşı", kullanici.get("hesap_yasi_tahmini") or "-")
    st.caption(
        f"Doğrulanmış: {'Evet' if kullanici.get('is_verified') else 'Hayır'} · "
        f"İşletme: {'Evet' if kullanici.get('is_business') else 'Hayır'} · "
        f"Kategori: {kullanici.get('business_category') or '-'}"
    )
    if kullanici.get("external_url"):
        st.link_button("External URL", kullanici["external_url"])
    st.caption(f"Toplanma: {db.lokal_zaman(kullanici.get('toplanma_ts'))} · Güncelleme: {db.lokal_zaman(kullanici.get('guncelleme_ts'))}")

st.divider()

# ------------------------------ 2. Gerçekçi İnsan Sınıflandırması ------------------------------
st.subheader("2. İnsan Sınıflandırması & Kalibrasyon")
k1, k2, k3, k4 = st.columns(4)
k1.metric("Hesap Tipi", kullanici.get("hesap_tipi") or "belirsiz")
k2.metric("Gerçeklik Skoru", f"{float(kullanici.get('gerceklik_skoru') or 0):.2f}")
k3.metric("Cinsiyet", f"{kullanici.get('vlm_cinsiyet') or 'belirsiz'} ({float(kullanici.get('vlm_cinsiyet_guven') or 0):.2f})")
k4.metric("Yaş Aralığı", f"{kullanici.get('vlm_yas_araligi') or 'belirsiz'} ({float(kullanici.get('vlm_yas_guven') or 0):.2f})")

st.caption(
    f"PP Tipi: `{kullanici.get('pp_tipi') or 'belirsiz'}` · "
    f"Model: `{kullanici.get('vlm_model') or '-'}` · "
    f"Tarih: {db.lokal_zaman(kullanici.get('vlm_ts')) or '-'}"
)

if kullanici.get("siniflandirma_gerekcesi"):
    st.info(f"**Sınıflandırma Gerekçesi:** {kullanici.get('siniflandirma_gerekcesi')}")

# v2 Sinyal Matrisi, Bot Skoru ve Pass Durumu
v2_m1, v2_m2, v2_m3, v2_m4 = st.columns(4)
v2_m1.metric("Bot Skoru", f"{float(kullanici.get('bot_skoru') or 0):.2f}")
v2_m2.metric("Çelişki Skoru", f"{float(kullanici.get('celiski_skoru') or 0):.2f}")
v2_m3.metric(
    "Pass Durumu",
    "P3 Uzman" if kullanici.get("pass3_ts") else ("P2" if kullanici.get("pass2_ts") else ("P1" if kullanici.get("pass1_ts") else "-")),
)
v2_m4.metric("Güven Etiketi", quality.guven_etiketi(float(kullanici.get("vlm_cinsiyet_guven") or 0)))

if kullanici.get("celiski_notu"):
    st.warning(f"**Sinyal Çelişkisi:** {kullanici['celiski_notu']}")

v2_btn1, v2_btn2, v2_btn3 = st.columns(3)
if v2_btn1.button("v2 Konum & Anlatı Üret"):
    location_engine.analiz_et(username, kaydet=True)
    interpreter.anlati_uret(username, kaydet=True)
    st.success("7 katmanlı konum ve 5 katmanlı anlatı güncellendi.")
    st.rerun()
if v2_btn2.button("Pass 2 (Post Görselleri)"):
    try:
        try:
            client = ig_client.session_yukle()
        except Exception:
            client = None
        classifier_v2.pass2_analiz(client, username)
        st.success("Pass 2 analizi tamamlandı.")
        st.rerun()
    except Exception as exc:
        st.error(f"Pass 2 hatası: {exc}")
if v2_btn3.button("Pass 3 Uzman Dedektif"):
    try:
        try:
            client = ig_client.session_yukle()
        except Exception:
            client = None
        classifier_v2.pass3_uzman_analiz(client, username)
        st.success("Pass 3 uzman analizi tamamlandı.")
        st.rerun()
    except Exception as exc:
        st.error(f"Pass 3 hatası: {exc}")

konum_v2 = _json_obje(kullanici.get("konum_v2_json"))
if konum_v2:
    s_b = konum_v2.get("sehir") or {}
    sem_b = konum_v2.get("semt") or {}
    u_b = konum_v2.get("ulke") or {}
    konum_ozet = (
        f"Ülke: <b>{u_b.get('deger', '-')}</b> · "
        f"Şehir: <b>{s_b.get('deger') or '-'}</b> (güven: {s_b.get('guven', 0):.2f})"
    )
    if getattr(config, "SEMT_CIKARIMI", False):
        konum_ozet += f" · Semt: <b>{sem_b.get('deger') or '-'}</b>"
    if konum_v2.get("yurt_disi_suphesi"):
        konum_ozet += " · <i>Yurt dışı şüphesi</i>"
    if konum_v2.get("celiski"):
        konum_ozet += f"<br>Uyarı: {konum_v2['celiski']}"
    ui.kart("7 Katmanlı Konum Füzyonu (v2)", konum_ozet)
    with st.expander("Konum Katman Detayı", expanded=False):
        st.json(konum_v2.get("katman_detay") or {})

anlati_v2 = _json_obje(kullanici.get("anlati_json"))
if anlati_v2:
    ui.kart(
        "5 Katmanlı Profil Anlatısı (Gözlem)",
        f"<div>{anlati_v2.get('kisisel_not', '')}</div>",
    )
    with st.expander("Anlatı Katmanları & Spekülasyonlar (Çıkarım)", expanded=False):
        st.json({k: v for k, v in anlati_v2.items() if k != "spekulasyonlar"})
        st.warning("Spekülasyonlar (Gözlem değil, düşük güvenli çıkarım):")
        for sp in anlati_v2.get("spekulasyonlar") or []:
            st.write(f"- {sp}")

v1, v2 = st.columns(2)
with v1:
    st.write("**İlgi alanları:**", ", ".join(str(x) for x in _json_liste(kullanici.get("vlm_ilgi_alanlari"))) or "yok")
    st.write("**Hayat tarzı:**", ", ".join(str(x) for x in _json_liste(kullanici.get("vlm_hayat_tarzi"))) or "yok")
    st.write("**Meslek ipuçları:**", ", ".join(str(x) for x in _json_liste(kullanici.get("vlm_meslek_ipuclari"))) or "yok")
with v2:
    st.write("**Bio analizi:**", kullanici.get("vlm_bio_analiz") or "-")
    if getattr(config, "KISISEL_NOT", False):
        st.write("**Kişisel not:**", kullanici.get("vlm_kisisel_not") or "-")

if st.button("Yeniden sınıflandır (kalibreli VLM)"):
    try:
        try:
            client = ig_client.session_yukle()
        except Exception:
            client = None
        sonuc = vlm_analyzer.temel_analiz(client, username, force=True)
        st.success("Kalibreli VLM analizi yenilendi.")
        st.rerun()
    except vlm_analyzer.BudgetExceededError as exc:
        st.warning(f"Bütçe doldu: {exc}")
    except Exception as exc:
        st.error(f"Analiz başarısız: {exc}")

st.divider()

# ------------------------------ 3. Bio Varlıkları & Araştırma ------------------------------
st.subheader("3. Bio İstihbarat & Entity Araştırması")
bio_varliklar = guvenlik_filtre.miras_hassas_temizle(_json_obje(kullanici.get("bio_varliklar")))
if not bio_varliklar:
    bio_varliklar = bio_parser.parse_detayli(kullanici.get("bio"), external_url=kullanici.get("external_url"))

b1, b2 = st.columns(2)
with b1:
    okullar = [f"{o.get('kisaltma', '').upper()} → {o.get('tam_ad', '')}" for o in bio_varliklar.get("okullar", [])]
    bolumler = [f"{b.get('kisaltma', '').upper()} → {b.get('tam_ad', '')}" for b in bio_varliklar.get("bolumler", [])]
    st.write("**Okul / Üniversite:**", ", ".join(okullar) or "-")
    st.write("**Bölüm:**", ", ".join(bolumler) or "-")
    st.write("**Mezuniyet / Dönem:**", ", ".join(bio_varliklar.get("mezuniyet_yillari", [])) or "-")
    sehir_cik = bio_varliklar.get("sehir_cikarim") or {}
    iliski_sig = bio_varliklar.get("iliski_sinyali") or {}
    st.write("**Şehir / Semt Çıkarımı:**", f"{sehir_cik.get('sehir') or kullanici.get('sehir') or '-'} ({', '.join(sehir_cik.get('kanitlar') or []) or 'kanıt yok'})")
    st.write("**İlişki / Partner Sinyali:**", f"{iliski_sig.get('durum') or kullanici.get('iliski_durumu') or 'belirsiz'} ({', '.join(iliski_sig.get('kanitlar') or []) or 'sinyal yok'})")
    st.write("**Burç:**", ", ".join(bio_varliklar.get("burclar", [])) or "-")
with b2:
    mentions = [f"@{m['username']} ({m['baglam']})" for m in bio_varliklar.get("mentions", [])]
    linkler = [f"{l['platform']}: {l['url']}" for l in bio_varliklar.get("linkler", [])]
    handlelar = [f"{h['platform']}: {h['handle']}" for h in bio_varliklar.get("platform_handlelari", [])]
    st.write("**Etiketli Profiller (@mention):**", ", ".join(mentions) or "-")
    st.write("**Alıntı / Replik Adayları:**", " | ".join(bio_varliklar.get("alinti_adaylari", [])) or "-")
    st.write("**Harici Link / Handle:**", ", ".join(linkler + handlelar) or "-")

bio_arastirma = guvenlik_filtre.miras_hassas_temizle(_json_obje(kullanici.get("bio_arastirma")))
if bio_arastirma and any(bio_arastirma.get(k) for k in ("alinti_bulgular", "bilinmeyen_kisaltmalar", "mention_profilleri", "link_ozetleri")):
    with st.expander("Web, @mention ve Link Araştırma Bulguları", expanded=False):
        st.json(bio_arastirma)

st.divider()

# ------------------------------ 4. Kapsamlı OSINT İstihbarat Raporu ------------------------------
st.subheader("4. Kapsamlı OSINT İstihbarat Raporu")
rapor_col1, rapor_col2 = st.columns([2, 1])
web_arastir_onay = rapor_col2.checkbox("Canlı web araması yap (DuckDuckGo + link)", value=True)
if rapor_col1.button("Bio Araştır & Kapsamlı Rapor Üret", type="primary"):
    with st.spinner("Bio varlıkları araştırılıyor ve kapsamlı OSINT raporu sentezleniyor..."):
        try:
            try:
                client = ig_client.session_yukle()
            except Exception:
                client = None
            vlm_analyzer.kapsamli_rapor_uret(client, username, force=True, web_arastirma=web_arastir_onay)
            st.success("Kapsamlı OSINT raporu üretildi.")
            st.rerun()
        except vlm_analyzer.BudgetExceededError as exc:
            st.warning(f"Bütçe doldu: {exc}")
        except Exception as exc:
            st.error(f"Rapor üretimi başarısız: {exc}")

osint_rapor = guvenlik_filtre.miras_hassas_temizle(_json_obje(kullanici.get("osint_rapor")))
if osint_rapor:
    st.caption(f"Rapor tarihi: {db.lokal_zaman(kullanici.get('osint_rapor_ts')) or '-'}")
    bolumler_rapor = [
        ("Özet Profil", "ozet_profil"),
        ("Kimlik & Gerçeklik Değerlendirmesi", "kimlik_ve_gerceklik"),
        ("Eğitim, Meslek & Konum", "egitim_meslek_konum"),
        ("Kültürel & Replik/Alıntı Sinyalleri", "kulturel_sinyaller"),
        ("Sosyal Ağ (@mention) & Harici Linkler", "sosyal_ag_ve_linkler"),
        ("Psikografik & Davranışsal Profil", "psikografik_profil"),
        ("Kanıt Zinciri & Güven Notu", "kanit_guven_notu"),
    ]
    for baslik, anahtar in bolumler_rapor:
        deger = osint_rapor.get(anahtar)
        if deger:
            ui.kart(baslik, f"<div>{deger}</div>")
else:
    st.info("Bu profil için henüz kapsamlı OSINT raporu üretilmemiş. Yukarıdaki butonla oluşturabilirsiniz.")

st.divider()

# ------------------------------ 5. Cross-signal ------------------------------
st.subheader("5. Cross-signal")
x1, x2 = st.columns(2)
with x1:
    _chart_bar(_bar_etiketler(kullanici.get("top_hashtagler"), "hashtag"), "Top hashtagler")
    _chart_bar(_bar_etiketler(kullanici.get("emoji_imzasi"), "emoji"), "Emoji imzası")
with x2:
    aktif_saatler = _json_liste(kullanici.get("aktif_saatler"))
    if aktif_saatler:
        fig_saat = ui.plotly_tema(
            px.bar(
                pd.DataFrame({"saat": list(range(24)), "sayi": aktif_saatler[:24] + [0] * max(0, 24 - len(aktif_saatler))}),
                x="saat",
                y="sayi",
                title="Aktif saatler",
            )
        )
        st.plotly_chart(fig_saat, width="stretch")
    else:
        st.info("Aktif saat verisi yok.")

gunler = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
aktif_gunler = _json_liste(kullanici.get("aktif_gunler"))
if aktif_gunler:
    fig_gun = ui.plotly_tema(
        px.bar(pd.DataFrame({"gün": gunler, "sayi": (aktif_gunler + [0] * 7)[:7]}), x="gün", y="sayi", title="Aktif günler")
    )
    st.plotly_chart(fig_gun, width="stretch")

st.write("**Dil oranı:**", _json_obje(kullanici.get("dil_orani")) or {})
_chart_bar(_bar_etiketler(kullanici.get("konum_ipuclari"), "konum"), "Konum ipuçları")

bio_link = _json_obje(kullanici.get("bio_link_icerik"))
if bio_link:
    with st.expander("Bio link içeriği", expanded=False):
        st.json(bio_link)

st.divider()

# ------------------------------ 6. Postlar ------------------------------
st.subheader("6. Postlar")
if not postlar:
    st.info("Post yok veya gizli hesap.")
else:
    for i in range(0, min(len(postlar), TEMEL_POST_SAYISI), 4):
        cols = st.columns(4)
        for col, post in zip(cols, postlar[i : i + 4]):
            with col:
                image_url = post.get("image_url") or ""
                caption = post.get("caption") or ""
                if image_url:
                    try:
                        st.image(image_url, caption=(caption[:80] + "...") if len(caption) > 80 else caption, width="stretch")
                    except Exception:
                        st.caption("Görsel gösterilemedi.")
                st.caption(f"Like {post.get('like_count') or 0} · Yorum {post.get('comment_count') or 0}")
                if caption:
                    st.caption((caption[:120] + "...") if len(caption) > 120 else caption)
                if post.get("taken_at"):
                    st.caption(db.lokal_zaman(str(post.get("taken_at"))))

st.divider()

# ------------------------------ 7. Network ------------------------------
st.subheader("7. Network")
n1, n2 = st.columns(2)
with n1:
    st.markdown(f"**Takip ettikleri ({len(following)})**")
    if following:
        st.dataframe(pd.DataFrame([{"username": x.get("follows_username")} for x in following]), width="stretch")
    else:
        st.info("Takip ettikleri verisi yok.")
with n2:
    st.markdown(f"**Takipçileri ({len(follower)})**")
    if follower:
        st.dataframe(pd.DataFrame([{"username": x.get("follows_username")} for x in follower]), width="stretch")
    else:
        st.info("Takipçi verisi yok.")

st.divider()

# ------------------------------ 8. Derin VLM ------------------------------
st.subheader("8. Derin VLM")
d1, d2 = st.columns(2)
with d1:
    st.write("**İlgi alanları:**", ", ".join(str(x) for x in _json_liste(kullanici.get("derin_vlm_ilgi"))) or "yok")
    st.write("**Mekan tipleri:**", ", ".join(str(x) for x in _json_liste(kullanici.get("derin_vlm_mekan_tipleri"))) or "yok")
with d2:
    st.write("**Marka ipuçları:**", ", ".join(str(x) for x in _json_liste(kullanici.get("derin_vlm_marka_ipuclari"))) or "yok")
    if getattr(config, "KISISEL_NOT", False):
        st.write("**Kişisel not:**", kullanici.get("derin_vlm_kisisel_not") or "")
    st.caption(f"Derin VLM tarihi: {db.lokal_zaman(kullanici.get('derin_vlm_ts'))}")

if st.button("Derin analizi yenile"):
    try:
        try:
            client = ig_client.session_yukle()
        except Exception:
            client = None
        sonuc = vlm_analyzer.derin_analiz(client, username, force=True)
        st.success("Derin VLM analizi yenilendi.")
        st.rerun()
    except vlm_analyzer.BudgetExceededError as exc:
        st.warning(f"Bütçe doldu: {exc}")
    except Exception as exc:
        st.error(f"Derin analiz başarısız: {exc}")

st.divider()

# ------------------------------ 9. Kişi sil / dışa aktar (KVKK) ------------------------------
st.subheader("9. Kişi Sil / Dışa Aktar (KVKK)")
st.caption(
    "Silme tüm çalışma alanları ve arşivlerde kalıcıdır (geri alınamaz). "
    "Önce dışa aktar ile JSON alın."
)
try:
    dis_aktarim = db.kisi_disa_aktar(username)
    st.download_button(
        "Kişi verisini JSON indir",
        data=json.dumps(dis_aktarim, ensure_ascii=False, indent=2).encode("utf-8"),
        file_name=f"kisi_{username}.json",
        mime="application/json",
    )
except ValueError as exc:
    st.error(f"Dışa aktarılamadı: {exc}")
sil_onay = st.checkbox(
    f"'{username}' kaydını TÜM alanlar + arşivlerden kalıcı silmeyi onaylıyorum.",
    key=f"kisi_sil_onay_{username}",
)
if st.button("Kişiyi kalıcı sil", type="primary", disabled=not sil_onay):
    try:
        sonuc_sil = db.kisi_sil(username, tum_alanlar=True)
        st.success(f"Silindi: {sonuc_sil['username']} ({sonuc_sil['db']} DB tarandı).")
        st.rerun()
    except ValueError as exc:
        st.error(f"Silinemedi: {exc}")

st.warning(KVKK_UYARISI)
