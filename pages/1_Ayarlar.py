"""Ayarlar: Instagram login, session ve log."""

# ruff: noqa: N999

from __future__ import annotations

import pandas as pd
import streamlit as st

import db
import ig_client
from config import KVKK_UYARISI
from modules import ig_throttle, ui

ui.tema_uygula()
st.title(ui.t("Ayarlar", "Settings"))
st.warning(ui.t(KVKK_UYARISI, "This tool collects personal data (OSINT). Usage responsibility belongs to the user."))

db.kur()


def _hata_mesaji(hata_tipi: str, hata: str) -> str:
    """Session hata tipine göre kullanıcıya gösterilecek metni döner."""

    if hata_tipi == "RATE_LIMIT":
        return ui.t(
            "Instagram geçici olarak istekleri sınırladı. 15-30 dakika bekleyip tekrar deneyin.",
            "Instagram is temporarily rate limiting requests. Wait 15-30 minutes and try again.",
        )
    if hata_tipi == "SESSION_SURESI_DOLDU":
        return ui.t(
            "Session süresi doldu. Kullanıcı adı ve şifreyle yeniden giriş yapın.",
            "The session expired. Log in again with your username and password.",
        )
    if hata_tipi == "CHALLENGE":
        return ui.t(
            "Doğrulama kodu gerekli. 2FA / doğrulama kodunu girip tekrar deneyin.",
            "A verification code is required. Enter the 2FA / verification code and try again.",
        )
    if hata_tipi == "SESSION_YOK":
        return hata or ui.t(
            "Bağlı session yok. Instagram girişi yapın.",
            "No connected session. Log in to Instagram.",
        )
    return hata or ui.t("Bilinmeyen Instagram hatası.", "Unknown Instagram error.")


st.subheader(ui.t("Instagram girişi", "Instagram Login"))
giris_tab1, giris_tab2 = st.tabs([
    ui.t("Kullanıcı adı / Şifre", "Username / Password"),
    ui.t("Session ID (Cookie) ile Giriş", "Login with Session ID (Cookie)"),
])

with giris_tab1:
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
            st.rerun()
        else:
            durum = ig_client.oturum_durumu()
            err_msg = _hata_mesaji(str(durum.get("hata_tipi") or ""), str(durum.get("hata") or ""))
            st.error(ui.t("Giriş yapılamadı. ", "Login failed. ") + err_msg)
            if "out of date" in err_msg.lower():
                st.info(
                    ui.t(
                        "Instagram eski uygulama sürümü hatası verdiyse yan sekmeden **Session ID (Cookie) ile Giriş** yöntemini kullanabilirsiniz.",
                        "If Instagram rejects the app version as out of date, use the **Login with Session ID (Cookie)** tab.",
                    )
                )

with giris_tab2:
    st.caption(
        ui.t(
            "Tarayıcıda instagram.com'a giriş yaptıktan sonra F12 → Application → Cookies → `sessionid` değerini kopyalayıp yapıştırın.",
            "Log in to instagram.com in your browser, then copy the `sessionid` cookie from DevTools → Application → Cookies.",
        )
    )
    with st.form("ig_sessionid_formu", clear_on_submit=True):
        sessionid_girdi = st.text_input("Instagram sessionid", type="password", placeholder="1234567890%3A...")
        sid_butonu = st.form_submit_button(ui.t("Session ID ile Bağlan", "Connect with Session ID"))

    if sid_butonu:
        with st.spinner("Session ID doğrulanıyor..."):
            sonuc_sid = ig_client.sessionid_ile_giris(sessionid_girdi)
        if sonuc_sid:
            st.success("Session ID ile giriş başarılı. Session kaydedildi.")
            st.rerun()
        else:
            durum = ig_client.oturum_durumu()
            st.error(
                ui.t("Session ID doğrulanamadı. ", "Session ID validation failed. ")
                + _hata_mesaji(str(durum.get("hata_tipi") or ""), str(durum.get("hata") or ""))
            )

st.subheader(ui.t("Session durumu", "Session status"))
durum = ig_client.oturum_durumu()
hata_tipi = str(durum.get("hata_tipi") or "")
hata_metni = _hata_mesaji(hata_tipi, str(durum.get("hata") or ""))
if durum.get("bagli"):
    st.success(
        ui.t(
            f"Bağlı. Kullanıcı: {durum.get('username') or 'bilinmiyor'}",
            f"Connected. User: {durum.get('username') or 'unknown'}",
        )
    )
elif hata_tipi in {"RATE_LIMIT", "CHALLENGE"}:
    st.warning(hata_metni)
    if durum.get("hata") and durum["hata"] != hata_metni:
        st.caption(durum["hata"])
elif hata_tipi == "SESSION_YOK":
    st.info(hata_metni)
else:
    st.error(hata_metni)
    if durum.get("hata") and durum["hata"] != hata_metni:
        st.caption(durum["hata"])

st.caption(f"Session dosyası: `{durum.get('session_dosyasi', 'sessions/session.json')}`")
st.caption(f"Son kontrol (lokal): `{db.lokal_zaman(durum.get('son_kontrol', ''))}`")

throttle_durum = ig_throttle.durum()
if throttle_durum.get("durduruldu"):
    st.warning(
        ui.t(
            "Instagram devre kesicisi açık. Yeni istekler durduruldu. "
            f"Neden: `{throttle_durum.get('neden') or 'bilinmiyor'}`",
            "The Instagram circuit breaker is open. New requests are stopped. "
            f"Reason: `{throttle_durum.get('neden') or 'unknown'}`",
        )
    )
    if st.button(ui.t("Devre kesiciyi sıfırla", "Reset circuit breaker")):
        ig_throttle.sifirla()
        st.success(
            ui.t(
                "Devre kesici manuel olarak sıfırlandı. İstekler yeniden denenecek.",
                "Circuit breaker reset manually. Requests will be retried.",
            )
        )
        st.rerun()
else:
    st.caption(ui.t("Instagram devre kesicisi: kapalı (istekler açık).", "Instagram circuit breaker: closed (requests allowed)."))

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
