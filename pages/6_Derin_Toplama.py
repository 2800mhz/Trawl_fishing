"""Derin toplama + derin VLM analiz."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

import db
import ig_client
from config import GUNLUK_TOKEN_LIMIT, KVKK_UYARISI
from modules import collector, ui, vlm_analyzer

ui.tema_uygula()
st.title(ui.t("Derin Toplama", "Deep Collection"))
st.warning(ui.t(KVKK_UYARISI, "This tool collects personal data (OSINT). Usage responsibility belongs to the user."))
db.kur()


def _toplanmis(username: str) -> bool:
    return bool(db.son_postlar(username, limit=1) or (db.kullanici_al(username) or {}).get("derin_vlm_ts"))


kabul = db.kullanici_listele({"follow_status": "kabul"})
model = vlm_analyzer._model_al()
bugun = db.bugun_token_toplam_global()
profil_token = db.bugun_token_toplam()
kalan = max(0, GUNLUK_TOKEN_LIMIT - bugun)

c1, c2, c3 = st.columns(3)
c1.metric("Kabul edenler", len(kabul))
c2.metric("Bugün token (tüm alanlar)", bugun)
c3.metric("Kalan token", kalan)

st.progress(min(1.0, bugun / GUNLUK_TOKEN_LIMIT) if GUNLUK_TOKEN_LIMIT else 0)
st.caption(
    f"Model: `{model}`. Derin VLM paralel worker: `{vlm_analyzer.FAL_PARALEL_WORKER}`. "
    f"Bu çalışma alanı: {profil_token:,} token.".replace(",", ".")
)

if kabul:
    tablo = []
    for k in kabul:
        username = k["username"]
        post_sayisi = len(db.tum_postlar(username, limit=1000))
        tablo.append(
            {
                "kullanici": username,
                "toplanmış_mı": _toplanmis(username),
                "post_sayisi": post_sayisi,
                "postlar": bool(db.son_postlar(username, limit=1)),
                "derin_vlm": bool(k.get("derin_vlm_ts")),
                "gizli": bool(k.get("is_private")),
                "derin_vlm_ts": db.lokal_zaman(k.get("derin_vlm_ts")),
            }
        )
    st.dataframe(pd.DataFrame(tablo), width="stretch")
else:
    st.info("Follow_status='kabul' olan kullanıcı yok.")

st.divider()

# ------------------------------ Derin toplama ------------------------------
if st.button("Derin toplama başlat", type="primary", disabled=not kabul):
    try:
        client = ig_client.client_al()
    except Exception as exc:
        st.error(f"Instagram session yok: {exc}")
        st.stop()

    durum = st.status("Derin toplama çalışıyor...", expanded=True)
    log_box = st.empty()
    progress = st.progress(0)
    mesajlar: list[str] = []
    hatalar: list[str] = []
    toplam = len(kabul)

    for i, k in enumerate(kabul, start=1):
        username = k["username"]
        progress.progress((i - 1) / toplam if toplam else 0)
        mesajlar.append(f"**{username}** derin toplama başladı.")
        log_box.markdown("\n\n".join(mesajlar[-30:]))
        durum.update(label=f"Derin toplama {i}/{toplam}: {username}")

        def ilerleme(mesaj: str) -> None:
            mesajlar.append(mesaj)
            log_box.markdown("\n\n".join(mesajlar[-30:]))

        try:
            sonuc = collector.derin_toplama(client, username, ilerleme)
            for hata in sonuc.get("hatalar") or []:
                hatalar.append(f"{username}: {hata}")
            mesajlar.append(
                f"**{username}** tamamlandı. Post={sonuc.get('post', 0)}, "
                f"following={sonuc.get('following', 0)}, follower={sonuc.get('follower', 0)}, "
                f"hata={len(sonuc.get('hatalar') or [])}"
            )
        except Exception as exc:
            hata = f"{username}: {exc}"
            hatalar.append(hata)
            mesajlar.append(f"**{username}** hata: `{exc}`")
            db.log_yaz("HATA", "collector", hata)
        log_box.markdown("\n\n".join(mesajlar[-30:]))
        progress.progress(i / toplam if toplam else 1)

    durum.update(label="Derin toplama tamamlandı.", state="complete")
    if hatalar:
        st.warning("Bazı işlemlerde hata oluştu:\n\n" + "\n".join(f"- {h}" for h in hatalar[:50]))
    else:
        st.success("Derin toplama tamamlandı.")
    st.rerun()

st.divider()

# ------------------------------ Derin VLM ------------------------------
if st.button("Derin VLM analiz başlat", disabled=not kabul or db.bugun_token_toplam_global() >= GUNLUK_TOKEN_LIMIT):
    try:
        client = ig_client.session_yukle()
    except Exception:
        client = None

    durum = st.status("Derin VLM analizi çalışıyor...", expanded=True)
    log_box = st.empty()
    progress = st.progress(0)
    hatalar: list[str] = []
    usernames = [k["username"] for k in kabul]

    def ilerleme(tamamlanan: int, tum: int, username: str, hata: str | None = None) -> None:
        if hata:
            hatalar.append(f"{username}: {hata}")
        anlik_kalan = max(0, GUNLUK_TOKEN_LIMIT - db.bugun_token_toplam_global())
        log_box.markdown(
            f"**{tamamlanan}/{tum}** tamamlandı. Son: `{username}`. "
            f"Hata: {len(hatalar)}. Kalan token: **{anlik_kalan}**."
        )
        progress.progress(tamamlanan / tum if tum else 1)
        durum.update(label=f"Derin VLM {tamamlanan}/{tum}")

    try:
        vlm_analyzer.toplu_derin_analiz(usernames, ilerleme_cb=ilerleme, model=model, client=client)
    except vlm_analyzer.BudgetExceededError as exc:
        st.warning(f"Bütçe doldu: {exc}")
    except Exception as exc:
        st.error(f"Derin VLM hatası: {exc}")
        db.log_yaz("HATA", "vlm_derin", str(exc))

    if db.bugun_token_toplam_global() >= GUNLUK_TOKEN_LIMIT:
        st.warning("Bütçe doldu. Pipeline durdu.")
    if hatalar:
        st.warning("Bazı profiller atlandı:\n\n" + "\n".join(f"- {h}" for h in hatalar[:50]))
    durum.update(label="Derin VLM analizi tamamlandı.", state="complete")
    st.rerun()

st.divider()
st.subheader("Tamamlananlar")
tamamlananlar = [k for k in kabul if _toplanmis(k["username"])]
if tamamlananlar:
    st.dataframe(pd.DataFrame([{"kullanici": k["username"]} for k in tamamlananlar]), width="stretch")
else:
    st.info("Henüz tamamlanan kayıt yok.")

st.warning(KVKK_UYARISI)
