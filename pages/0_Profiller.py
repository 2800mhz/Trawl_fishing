"""Çalışma alanları: izole profil oluşturma, yeniden adlandırma ve arşivleme."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import db
import config
from config import KVKK_UYARISI
from modules import network_intel, pipeline, profil, ui, vlm_analyzer

ui.tema_uygula()
st.title(ui.t("Çalışma Alanları", "Workspaces"))
st.warning(
    ui.t(
        KVKK_UYARISI,
        "This tool collects personal data (OSINT). Usage responsibility belongs to the user.",
    )
)

db.kur()
aktif = profil.aktif_profil()
aktif_id = str(aktif["id"])
aktif_dizin = profil.dizin(aktif_id)
aktif_stats = db.profil_istatistik(aktif_id)
prompt_veri = vlm_analyzer.prompt_yukle()

st.markdown(
    ui.t(
        "Her çalışma alanı kendi SQLite veritabanını, hedef sayfalarını, "
        "promptlarını ve önbelleklerini ayrı bir klasörde tutar. Bir alanda "
        "yapılan toplama ve analiz diğerlerine karışmaz.",
        "Each workspace keeps its own SQLite database, target pages, prompts and "
        "caches in a separate folder. Collection and analysis in one workspace "
        "never leak into another.",
    )
)

c1, c2, c3, c4 = st.columns(4)
c1.metric(ui.t("Aktif çalışma alanı", "Active workspace"), str(aktif.get("ad") or aktif_id))
c2.metric(ui.t("Kullanıcı", "Users"), aktif_stats["kullanici"])
c3.metric(ui.t("Hedef sayfa", "Target pages"), aktif_stats["hedef"])
c4.metric(ui.t("Bugün token", "Tokens today"), aktif_stats["bugun_token"])

st.caption(
    ui.t(
        f"Veri dizini: `{aktif_dizin.relative_to(profil.BASE_DIR)}` · "
        f"Prompt versiyonu: `{prompt_veri.get('prompt_versiyon', '')}`",
        f"Data directory: `{aktif_dizin.relative_to(profil.BASE_DIR)}` · "
        f"Prompt version: `{prompt_veri.get('prompt_versiyon', '')}`",
    )
)

st.divider()

# ------------------------------ Yeni çalışma alanı ------------------------------
st.subheader(ui.t("Yeni çalışma alanı", "New workspace"))
st.caption(
    ui.t(
        "Yeni alan boş bir veritabanıyla açılır. İsterseniz aktif alanın "
        "promptlarını ve persona ayarını başlangıç olarak kopyalayabilirsiniz; "
        "kopya sonrası iki alan birbirinden bağımsızdır.",
        "A new workspace starts with an empty database. You may copy the active "
        "workspace's prompts and persona settings as a starting point; after "
        "copying, both workspaces are independent.",
    )
)
with st.form("yeni_profil_formu", clear_on_submit=True):
    yeni_ad = st.text_input(
        ui.t("Çalışma alanı adı", "Workspace name"),
        placeholder=ui.t("Örn. Yemek sayfaları", "e.g. Food pages"),
        max_chars=60,
    )
    kopyala = st.checkbox(
        ui.t(
            "Aktif alanın prompt ve persona ayarlarını kopyala",
            "Copy active workspace's prompts and persona settings",
        ),
        value=True,
    )
    olustur = st.form_submit_button(
        ui.t("Çalışma alanı oluştur", "Create workspace"), type="primary"
    )

if olustur:
    ad = " ".join((yeni_ad or "").split())
    if not ad:
        st.error(ui.t("Çalışma alanı adı zorunludur.", "Workspace name is required."))
    else:
        try:
            yeni = profil.olustur(ad, kopyala_profil_id=aktif_id if kopyala else None)
        except Exception as exc:
            st.error(ui.t(f"Çalışma alanı oluşturulamadı: {exc}", f"Could not create workspace: {exc}"))
        else:
            st.success(ui.t(f"'{yeni['ad']}' oluşturuldu.", f"'{yeni['ad']}' created."))
            ui.profil_degistir(str(yeni["id"]))

st.divider()

# ------------------------------ Mevcut alanlar ------------------------------
st.subheader(ui.t("Mevcut çalışma alanları", "Existing workspaces"))
kayitlar = profil.profiller()
satirlar = []
for kayit in kayitlar:
    pid = str(kayit["id"])
    istatistik = db.profil_istatistik(pid)
    satirlar.append(
        {
            ui.t("Ad", "Name"): kayit.get("ad") or pid,
            ui.t("Kimlik", "ID"): pid,
            ui.t("Kullanıcı", "Users"): istatistik["kullanici"],
            ui.t("Hedef", "Targets"): istatistik["hedef"],
            ui.t("Liker", "Likers"): istatistik["liker"],
            ui.t("Bugün token", "Tokens today"): istatistik["bugun_token"],
            ui.t("Aktif", "Active"): ui.t("Evet", "Yes") if pid == aktif_id else ui.t("Hayır", "No"),
        }
    )
st.dataframe(pd.DataFrame(satirlar), width="stretch", hide_index=True)

etiketler = {f"{k.get('ad') or k['id']} · {k['id']}": str(k["id"]) for k in kayitlar}
secim_etiket = st.selectbox(
    ui.t("Yönetilecek çalışma alanı", "Workspace to manage"),
    list(etiketler),
)
secim_id = etiketler[secim_etiket]
secim = profil.profil_al(secim_id) or {}

b1, b2 = st.columns(2)
if b1.button(
    ui.t("Bu çalışma alanına geç", "Switch to this workspace"),
    disabled=secim_id == aktif_id,
    type="primary",
):
    ui.profil_degistir(secim_id)

with b2.form("profil_yeniden_adlandir"):
    yeni_isim = st.text_input(
        ui.t("Yeni ad", "New name"),
        value=str(secim.get("ad") or ""),
        max_chars=60,
    )
    yeniden_adlandir = st.form_submit_button(ui.t("Yeniden adlandır", "Rename"))
if yeniden_adlandir:
    try:
        profil.yeniden_adlandir(secim_id, yeni_isim)
    except Exception as exc:
        st.error(ui.t(f"Yeniden adlandırılamadı: {exc}", f"Could not rename: {exc}"))
    else:
        st.success(ui.t("Çalışma alanı yeniden adlandırıldı.", "Workspace renamed."))
        st.rerun()

st.divider()
st.subheader(ui.t("Arşivle", "Archive"))
st.caption(
    ui.t(
        "Arşivleme veriyi silmez; klasörü `data/profiller/_arsiv/` altına taşır "
        "ve alanı listeden kaldırır. Profil 1 mevcut verileri taşıdığı için "
        "arşivlenemez. Arşivlemeden önce başka bir çalışma alanına geçin.",
        "Archiving does not delete data; it moves the folder under "
        "`data/profiller/_arsiv/` and removes the workspace from the list. "
        "Profil 1 holds the existing data and cannot be archived. Switch to "
        "another workspace before archiving.",
    )
)
arsiv_onay = st.checkbox(
    ui.t(
        f"'{secim.get('ad') or secim_id}' alanını arşivlemeyi onaylıyorum.",
        f"I confirm archiving '{secim.get('ad') or secim_id}'.",
    ),
    key=f"profil_arsiv_onay_{secim_id}",
)

pipeline_durum = pipeline.OTOMATIK_PIPELINE.durum_al()
zengin_durum = network_intel.ZENGINLESTIRICI.durum_al()
secimde_calisan = [
    ad
    for ad, durum in (
        (ui.t("Otomatik pipeline", "Automatic pipeline"), pipeline_durum),
        (ui.t("Bio zenginleştirme", "Bio enrichment"), zengin_durum),
    )
    if durum.get("calisiyor") and str(durum.get("profil_id") or "") == secim_id
]
if secimde_calisan:
    st.warning(
        ui.t(
            f"Bu çalışma alanında çalışan iş var: {', '.join(secimde_calisan)}. "
            "Arşivlemeden önce ilgili işi DUR ile durdurun.",
            f"Work is running in this workspace: {', '.join(secimde_calisan)}. "
            "Stop it with STOP before archiving.",
        )
    )

if st.button(
    ui.t("Seçili çalışma alanını arşivle", "Archive selected workspace"),
    disabled=(
        secim_id == profil.PROFIL1_ID
        or secim_id == aktif_id
        or not arsiv_onay
        or bool(secimde_calisan)
    ),
):
    try:
        hedef = profil.arsivle(secim_id)
    except Exception as exc:
        st.error(ui.t(f"Arşivlenemedi: {exc}", f"Could not archive: {exc}"))
    else:
        st.success(
            ui.t(
                f"Arşivlendi: `{hedef.relative_to(profil.BASE_DIR)}`",
                f"Archived: `{hedef.relative_to(profil.BASE_DIR)}`",
            )
        )
        st.rerun()

with st.expander(ui.t("Arşivdeki klasörler", "Archived folders"), expanded=False):
    arsivler = sorted(profil.ARSIV_DIR.glob("*")) if profil.ARSIV_DIR.exists() else []
    if arsivler:
        for yol in arsivler:
            st.caption(f"`{yol.name}`")
    else:
        st.caption(ui.t("Henüz arşivlenmiş çalışma alanı yok.", "No archived workspaces yet."))
    if arsivler:
        arsiv_secim = st.selectbox(
            ui.t("Kalıcı silinecek arşiv", "Archive to permanently delete"),
            [y.name for y in arsivler],
            key="arsiv_kalici_secim",
        )
        arsiv_sil_onay = st.checkbox(
            ui.t(
                f"'{arsiv_secim}' arşivini KALICI silmeyi onaylıyorum (geri alınamaz).",
                f"I confirm PERMANENTLY deleting archive '{arsiv_secim}' (irreversible).",
            ),
            key="arsiv_kalici_onay",
        )
        if st.button(
            ui.t("Arşivi kalıcı sil", "Permanently delete archive"),
            disabled=not arsiv_sil_onay,
            key="arsiv_kalici_sil",
        ):
            try:
                profil.arsiv_kalici_sil(arsiv_secim)
            except ValueError as exc:
                st.error(ui.t(f"Silinemedi: {exc}", f"Could not delete: {exc}"))
            else:
                st.success(ui.t("Arşiv kalıcı silindi.", "Archive permanently deleted."))
                st.rerun()

st.divider()
st.subheader(ui.t("Veri saklama & temizlik", "Retention & cleanup"))
st.caption(
    ui.t(
        f"Varsayılan saklama: {int(config.SAKLAMA_GUN)} gün (0 = sınırsız). "
        "Arşivler dahildir; arşivleme veriyi silmez.",
        "Old records in all workspaces including archives are removed. Archiving does not delete data.",
    )
)
saklama_gun = st.number_input(
    ui.t("Saklama süresi (gün, 0 = sınırsız)", "Retention (days, 0 = unlimited)"),
    min_value=0,
    max_value=3650,
    value=int(config.SAKLAMA_GUN),
    key="saklama_gun",
)
if st.button(ui.t("Eski kayıtları temizle", "Clean old records"), key="saklama_temizle"):
    try:
        sonuc_temiz = db.eski_kayitlari_sil(int(saklama_gun))
    except ValueError as exc:
        st.error(ui.t(f"Temizlenemedi: {exc}", f"Could not clean: {exc}"))
    else:
        st.success(
            ui.t(
                f"Temizlendi: {sonuc_temiz['kullanici']} kullanıcı, {sonuc_temiz['dosya']} dosya ({sonuc_temiz['db']} DB).",
                f"Cleaned: {sonuc_temiz['kullanici']} users, {sonuc_temiz['dosya']} files ({sonuc_temiz['db']} DBs).",
            )
        )
        st.rerun()

st.divider()
st.info(
    ui.t(
        "Günlük fal.ai token bütçesi (2.000.000 input token) tüm çalışma "
        "alanlarında ortaktır; böylece yeni alan açmak toplam harcamayı artırmaz.",
        "The daily fal.ai token budget (2,000,000 input tokens) is shared across "
        "all workspaces, so creating new workspaces does not increase total spend.",
    )
)
st.warning(KVKK_UYARISI)
