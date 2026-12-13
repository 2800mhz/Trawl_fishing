"""Analiz: dağılım grafikleri, segmentler, API kullanımı, CSV."""

from __future__ import annotations

import json
import itertools
from collections import Counter
from typing import Any

import pandas as pd
import plotly.express as px
import streamlit as st

import db
from config import KVKK_UYARISI
from modules import analyzer, quality, ui

ui.tema_uygula()
st.title(ui.t("Analiz", "Analytics & Signal Health"))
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


_BAR_SAYACI = itertools.count()
_PIE_SAYACI = itertools.count()


def _bar(df: pd.DataFrame, x: str, y: str, title: str, top_n: int | None = None) -> None:
    if df.empty:
        st.info("Veri yok.")
        return
    chart_df = df.copy()
    if top_n:
        chart_df = chart_df.head(top_n)
    st.plotly_chart(
        ui.plotly_tema(px.bar(chart_df, x=x, y=y, title=title)),
        width="stretch",
        key=f"analiz_bar_{next(_BAR_SAYACI)}",
    )


def _pie(df: pd.DataFrame, names: str, values: str, title: str) -> None:
    if df.empty or df[values].sum() == 0:
        st.info("Veri yok.")
        return
    st.plotly_chart(
        ui.plotly_tema(px.pie(df, names=names, values=values, title=title)),
        width="stretch",
        key=f"analiz_pie_{next(_PIE_SAYACI)}",
    )


kullanicilar = db.kullanici_listele()
siniflandirilanlar = [k for k in kullanicilar if k.get("vlm_ts")]

st.subheader("Dağılımlar")

c0a, c0b = st.columns(2)
with c0a:
    tip_sayaci = Counter((k.get("hesap_tipi") or "belirsiz") for k in siniflandirilanlar)
    tip_df = pd.DataFrame({"hesap_tipi": list(tip_sayaci.keys()), "sayi": list(tip_sayaci.values())})
    _pie(tip_df, "hesap_tipi", "sayi", "Hesap tipi dağılımı")
with c0b:
    cinsiyet_sayaci = Counter((k.get("vlm_cinsiyet") or "belirsiz") for k in siniflandirilanlar)
    cinsiyet_df = pd.DataFrame({"cinsiyet": list(cinsiyet_sayaci.keys()), "sayi": list(cinsiyet_sayaci.values())})
    _pie(cinsiyet_df, "cinsiyet", "sayi", "Cinsiyet dağılımı")

c1, c2 = st.columns(2)
with c1:
    yas_sayaci = Counter((k.get("vlm_yas_araligi") or "belirsiz") for k in siniflandirilanlar)
    yas_sira = ["18-24", "25-30", "31-40", "40+", "belirsiz"]
    yas_df = pd.DataFrame({"yas_araligi": yas_sira, "sayi": [yas_sayaci.get(y, 0) for y in yas_sira]})
    _bar(yas_df, "yas_araligi", "sayi", "Yaş aralığı dağılımı")
with c2:
    gizli_sayaci = Counter("Gizli" if k.get("is_private") else "Açık" for k in kullanicilar)
    gizli_df = pd.DataFrame({"durum": list(gizli_sayaci.keys()), "sayi": list(gizli_sayaci.values())})
    _pie(gizli_df, "durum", "sayi", "Gizli/açık oranı")

ilgi_sayaci = Counter(
    str(ilgi).strip().lower()
    for k in siniflandirilanlar
    for ilgi in _json_liste(k.get("vlm_ilgi_alanlari"))
    if str(ilgi).strip()
)
ilgi_df = pd.DataFrame({"ilgi": list(ilgi_sayaci.keys()), "sayi": list(ilgi_sayaci.values())}).sort_values("sayi", ascending=False) if ilgi_sayaci else pd.DataFrame(columns=["ilgi", "sayi"])
_bar(ilgi_df, "ilgi", "sayi", "Top 20 ilgi alanı", top_n=20)

c3, c4 = st.columns(2)
with c3:
    okul_sayaci = Counter((k.get("okul") or "belirsiz") for k in kullanicilar if k.get("okul"))
    okul_df = pd.DataFrame({"okul": list(okul_sayaci.keys()), "sayi": list(okul_sayaci.values())}).sort_values("sayi", ascending=False) if okul_sayaci else pd.DataFrame(columns=["okul", "sayi"])
    _bar(okul_df, "okul", "sayi", "Okul kırılımı")
with c4:
    sehir_sayaci = Counter((k.get("sehir") or "belirsiz") for k in kullanicilar if k.get("sehir"))
    sehir_df = pd.DataFrame({"sehir": list(sehir_sayaci.keys()), "sayi": list(sehir_sayaci.values())}).sort_values("sayi", ascending=False) if sehir_sayaci else pd.DataFrame(columns=["sehir", "sayi"])
    _bar(sehir_df, "sehir", "sayi", "Şehir kırılımı")

c5, c6 = st.columns(2)
with c5:
    gizli_sayaci = Counter("Gizli" if k.get("is_private") else "Açık" for k in kullanicilar)
    gizli_df = pd.DataFrame({"durum": list(gizli_sayaci.keys()), "sayi": list(gizli_sayaci.values())})
    _pie(gizli_df, "durum", "sayi", "Gizli/açık oranı")
with c6:
    segmentler = db.segmentler_listele()
    if not segmentler:
        st.info("Segment verisi yok.")
        if st.button("Segmentleri üret"):
            analyzer.segment_uret()
            st.rerun()
    else:
        segment_sayaci = Counter(s.get("segment") or "belirsiz" for s in segmentler)
        segment_df = pd.DataFrame({"segment": list(segment_sayaci.keys()), "sayi": list(segment_sayaci.values())}).sort_values("sayi", ascending=False)
        _bar(segment_df, "segment", "sayi", "Segment dağılımı")

st.divider()
st.subheader("API kullanımı")
son_7_gun = db.son_7_gun_kullanim()
if son_7_gun:
    usage_df = pd.DataFrame(son_7_gun)
    st.plotly_chart(ui.plotly_tema(px.bar(usage_df, x="gun", y="input_tokens", title="Son 7 gün input token")), width="stretch", key="api_input_tokens")
    st.plotly_chart(ui.plotly_tema(px.bar(usage_df, x="gun", y="output_tokens", title="Son 7 gün output token")), width="stretch", key="api_output_tokens")
    st.dataframe(usage_df, width="stretch")
else:
    st.info("Son 7 gün API kullanımı yok.")

st.divider()
st.subheader("CSV indir")
if kullanicilar:
    csv_veri = pd.DataFrame(kullanicilar).to_csv(index=False).encode("utf-8-sig")
    st.download_button("Tümünü CSV indir", data=csv_veri, file_name="ig_osint_tumu.csv", mime="text/csv")
else:
    st.info("İndirilecek kullanıcı yok.")

st.caption(f"Toplam kullanıcı: {len(kullanicilar)} · Sınıflandırılan: {len(siniflandirilanlar)} · Bugün token: {db.bugun_token_toplam()}")

st.divider()
st.subheader(ui.t("v2 Sinyal Sağlığı & Kalite Paneli", "v2 Signal Health & Quality Dashboard"))
saglik = quality.sinyal_saglik_ozeti()
s1, s2, s3, s4, s5 = st.columns(5)
s1.metric("Pass 1", saglik["pass1"])
s2.metric("Pass 2", saglik["pass2"])
s3.metric("Pass 3 Uzman", saglik["pass3"])
s4.metric("Çelişkili", f"{saglik['celiskili_sayisi']} (%{saglik['celiski_orani']*100:.1f})")
s5.metric("Ground Truth", saglik["ground_truth_sayisi"])
st.caption(f"Bot Şüphesi: {saglik['bot_sayisi']} · İnceleme Kuyruğu: {saglik['inceleme_kuyrugu']}")

st.warning(KVKK_UYARISI)
