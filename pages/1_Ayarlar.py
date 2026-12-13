"""Ayarlar: Instagram login, session ve log."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import db
import ig_client
from config import KVKK_UYARISI
from modules import ui

ui.tema_uygula()
st.title(ui.t("Ayarlar", "Settings"))
st.warning(ui.t(KVKK_UYARISI, "This tool collects personal data (OSINT). Usage responsibility belongs to the user."))

db.kur()

st.subheader(ui.t("Instagram girişi", "Instagram Login"))
with st.form("ig_giris_formu", clear_on_submit=False):
    kullanici_adi = st.text_input("Instagram kullanıcı adı", placeholder="ornek_kullanici")
    sifre = st.text_input("Şifre", type="password")
    dogrulama_kodu = st.text_input("2FA / doğrulama kodu (varsa)", placeholder="123456")
    giris_butonu = st.form_submit_button("Giriş yap")

if giris_butonu:
    with st.spinner("Giriş yapılıyor..."):
        sonuc = ig_client.giris_yap(kullanici_adi, sifre, dogrulama_kodu or None)
    if sonuc:
        st.success("Instagram girişi başarılı. Session kaydedildi.")
    else:
        durum = ig_client.oturum_durumu()
        st.error(f"Giriş yapılamadı. {durum.get('hata') or 'Kullanıcı adı, şifre ve 2FA kodunu kontrol edin.'}")

st.subheader("Session durumu")
durum = ig_client.oturum_durumu()
if durum.get("bagli"):
    st.success(f"Bağlı. Kullanıcı: {durum.get('username') or 'bilinmiyor'}")
else:
    st.error("Bağlı session yok.")
    if durum.get("hata"):
        st.caption(durum["hata"])

st.caption(f"Session dosyası: `{durum.get('session_dosyasi', 'sessions/session.json')}`")
st.caption(f"Son kontrol (lokal): `{db.lokal_zaman(durum.get('son_kontrol', ''))}`")

if st.button("Session'ı sil"):
    ig_client.session_sil()
    st.success("Session silindi.")
    st.rerun()

st.divider()
st.subheader("Son 50 log kaydı")
loglar = db.log_son(50)
if loglar:
    log_df = pd.DataFrame(loglar)
    if "ts" in log_df.columns:
        log_df["ts"] = log_df["ts"].apply(db.lokal_zaman)
    st.dataframe(log_df, width="stretch")
else:
    st.info("Henüz log kaydı yok.")

st.warning(KVKK_UYARISI)
