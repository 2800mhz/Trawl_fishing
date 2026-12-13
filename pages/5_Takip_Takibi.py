"""Takip takibi: elle takip işaretleme + followed_by kontrolü."""

from __future__ import annotations

import random
import time
from typing import Any

import pandas as pd
import streamlit as st

import db
import ig_client
from config import KVKK_UYARISI, PROFIL_SLEEP
from modules import ui

ui.tema_uygula()
st.title(ui.t("Takip Takibi", "Outreach & Network Tracking"))
st.warning(ui.t(KVKK_UYARISI, "This tool collects personal data (OSINT). Usage responsibility belongs to the user."))
db.kur()

DURUM_SIRASI = ["yok", "beklemede", "kabul", "ret"]


def _followed_by(info: Any) -> bool:
    """Instagrapi sürüm farklarını gözeterek `followed_by` bayrağını okur."""

    if info is None:
        return False
    for alan in ("followed_by", "followed_by_viewer", "is_followed_by"):
        deger = info.get(alan) if isinstance(info, dict) else getattr(info, alan, None)
        if deger is not None:
            return bool(deger)
    friendship = info.get("friendship_status") if isinstance(info, dict) else getattr(info, "friendship_status", None)
    if friendship:
        if isinstance(friendship, dict):
            return bool(friendship.get("followed_by") or friendship.get("followed_by_viewer"))
        return bool(getattr(friendship, "followed_by", False) or getattr(friendship, "followed_by_viewer", False))
    return False


def _sleep(aralik: tuple[int, int]) -> None:
    time.sleep(random.uniform(*aralik))


def _kullanici_info(client: Any, username: str) -> Any:
    """Mümkünse `user_info`, desteklenmiyorsa `user_info_by_username` kullanır."""

    if hasattr(client, "user_info_by_username"):
        return client.user_info_by_username(username)
    uid = client.user_id_from_username(username)
    return client.user_info(uid)


def _durumu_guncelle(client: Any, username: str) -> str:
    """`followed_by` kontrolüyle kabul/ret durumunu işaretler."""

    info = _kullanici_info(client, username)
    durum = "kabul" if _followed_by(info) else "ret"
    db.follow_durum_guncelle(username, durum)
    db.log_yaz("INFO", "takip", f"{username}: durum={durum}")
    return durum


def _takip_atti(username: str) -> None:
    db.follow_durum_guncelle(username, "beklemede", takip_atilma_ts=db.utc_simdi())
    db.log_yaz("INFO", "takip", f"{username}: kullanıcı tarafından takip atıldı olarak işaretlendi.")


def _tablo(kullanicilar: list[dict[str, Any]]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "kullanici": k.get("username"),
                "isim": k.get("full_name"),
                "hesap_tipi": k.get("hesap_tipi") or "belirsiz",
                "gerceklik": round(float(k.get("gerceklik_skoru") or 0), 2),
                "cinsiyet": k.get("vlm_cinsiyet"),
                "güven": round(float(k.get("vlm_cinsiyet_guven") or 0), 2),
                "durum": k.get("follow_status") or "yok",
                "takip_atilma": db.lokal_zaman(k.get("takip_atilma_ts")),
                "durum_guncelleme": db.lokal_zaman(k.get("durum_guncelleme_ts")),
            }
            for k in kullanicilar
        ]
    )


kullanicilar = db.kullanici_listele()
sayac = {durum: 0 for durum in DURUM_SIRASI}
for k in kullanicilar:
    durum = k.get("follow_status") or "yok"
    sayac[durum] = sayac.get(durum, 0) + 1

c1, c2, c3, c4 = st.columns(4)
c1.metric("yok", sayac.get("yok", 0))
c2.metric("beklemede", sayac.get("beklemede", 0))
c3.metric("kabul", sayac.get("kabul", 0))
c4.metric("ret", sayac.get("ret", 0))

st.divider()
st.subheader("Aday Profiller — Uygun / Gerçek Kişi · durum=yok")
bekleyenler = [
    k
    for k in kullanicilar
    if (k.get("follow_status") or "yok") == "yok"
    and (
        k.get("kriter_karar") == "UYGUN"
        or (k.get("hesap_tipi") == "gercek_kisi" and float(k.get("gerceklik_skoru") or 0) >= 0.65)
    )
]
if not bekleyenler:
    st.info("Bekleyen uygun/gerçek kişi + durum=yok kaydı yok. Önce Sınıflandırma veya Kriterle Ayıkla çalıştırın.")
else:
    st.dataframe(_tablo(bekleyenler), width="stretch")
    st.caption("Sistem takip atmaz; yalnızca durum işaretler. Takip istekleri elle gönderilir.")
    for k in bekleyenler[:200]:
        username = k["username"]
        with st.container(border=True):
            col1, col2, col3 = st.columns([3, 2, 1])
            col1.write(f"**{username}**")
            col1.caption((k.get("full_name") or "") + (" · gizli" if k.get("is_private") else ""))
            col2.caption(
                f"Tip: {k.get('hesap_tipi') or 'belirsiz'} · "
                f"Gerçeklik: {float(k.get('gerceklik_skoru') or 0):.2f} · "
                f"Güven: {float(k.get('vlm_cinsiyet_guven') or 0):.2f}"
            )
            if col3.button("Takip attım", key=f"takip_atti_{username}"):
                _takip_atti(username)
                st.rerun()

st.divider()
st.subheader("Beklemede")
beklemede = [k for k in kullanicilar if (k.get("follow_status") or "yok") == "beklemede"]
if not beklemede:
    st.info("Beklemede kayıt yok.")
else:
    st.dataframe(_tablo(beklemede), width="stretch")

    if st.button("Toplu durumu güncelle", type="primary"):
        try:
            client = ig_client.client_al()
        except Exception as exc:
            st.error(f"Instagram session yok: {exc}")
            st.stop()

        log_box = st.empty()
        sonuclar: list[str] = []
        for i, k in enumerate(beklemede, start=1):
            username = k["username"]
            log_box.markdown(f"**{i}/{len(beklemede)}** `{username}` kontrol ediliyor...")
            try:
                durum = _durumu_guncelle(client, username)
                sonuclar.append(f"{username}: {durum}")
            except Exception as exc:
                db.log_yaz("HATA", "takip", f"{username}: durum kontrol hatası: {exc}")
                sonuclar.append(f"{username}: hata - {exc}")
            _sleep(PROFIL_SLEEP)
        log_box.markdown("\n".join(f"- {s}" for s in sonuclar[-50:]))
        st.success("Toplu durum kontrolü tamamlandı.")
        st.rerun()

    st.subheader("Tekli durum kontrolü")
    secili = st.selectbox("Beklemedeki kullanıcı", [k["username"] for k in beklemede])
    if st.button("Durumu güncelle", key="tekli_durum_guncelle"):
        try:
            client = ig_client.client_al()
            durum = _durumu_guncelle(client, secili)
            st.success(f"{secili}: {durum}")
            st.rerun()
        except Exception as exc:
            st.error(f"Durum kontrolü başarısız: {exc}")
            db.log_yaz("HATA", "takip", f"{secili}: {exc}")

st.divider()
st.subheader("Kabul edenler")
kabul = [k for k in kullanicilar if (k.get("follow_status") or "yok") == "kabul"]
if kabul:
    st.dataframe(_tablo(kabul), width="stretch")
else:
    st.info("Henüz kabul eden kullanıcı yok.")

st.divider()
st.subheader("Ret")
ret = [k for k in kullanicilar if (k.get("follow_status") or "yok") == "ret"]
if ret:
    st.dataframe(_tablo(ret), width="stretch")
else:
    st.info("Ret kaydı yok.")

st.warning(KVKK_UYARISI)
