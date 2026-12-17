"""Sade, net, brutalist gri-mavi arayüz teması ve yardımcı bileşenler."""

from __future__ import annotations

import json
from typing import Any

import streamlit as st

from config import CONFIG_OVERRIDES_PATH, SURUM, SURUM_AD
from modules import profil

PALET = {
    "bg": "#0f1419",
    "panel": "#171f27",
    "panel_alt": "#1d2731",
    "fg": "#e2e8f0",
    "muted": "#8ca0b5",
    "line": "#2c3947",
    "line_strong": "#425569",
    "accent": "#5b9bd5",
    "accent_hover": "#74aee3",
    "danger": "#d9534f",
    "warn": "#d49b38",
    "ok": "#4fa87a",
}

BRUTALIST_CSS = f"""
<style>
:root {{
    --bg: {PALET["bg"]};
    --panel: {PALET["panel"]};
    --panel-alt: {PALET["panel_alt"]};
    --fg: {PALET["fg"]};
    --muted: {PALET["muted"]};
    --line: {PALET["line"]};
    --line-strong: {PALET["line_strong"]};
    --accent: {PALET["accent"]};
    --accent-hover: {PALET["accent_hover"]};
    --danger: {PALET["danger"]};
    --warn: {PALET["warn"]};
    --ok: {PALET["ok"]};
    --radius: 0px;
}}

html, body, [class*="css"], [data-testid="stAppViewContainer"], .stApp {{
    font-family: "Inter", "Segoe UI", system-ui, -apple-system, sans-serif !important;
    background: var(--bg) !important;
    color: var(--fg) !important;
}}

code, pre, [data-testid="stMetricValue"], .mono {{
    font-family: ui-monospace, "Cascadia Code", "SFMono-Regular", Consolas, monospace !important;
}}

.block-container {{
    max-width: 1280px !important;
    padding: 1.5rem 2rem 3rem !important;
}}

h1, h2, h3, h4, h5, h6,
[data-testid="stHeading"] {{
    font-family: "Inter", "Segoe UI", system-ui, sans-serif !important;
    font-weight: 700 !important;
    letter-spacing: -0.02em !important;
    color: var(--fg) !important;
    border-left: 3px solid var(--accent);
    padding-left: 0.65rem;
    border-radius: 0 !important;
}}

h1 {{ font-size: 1.65rem !important; line-height: 1.2 !important; margin-bottom: 0.75rem !important; }}
h2 {{ font-size: 1.2rem !important; margin-top: 0.75rem !important; }}
h3 {{ font-size: 1.02rem !important; border-left-width: 2px; }}

p, label, span, div, input, textarea, button, select {{
    border-radius: 0 !important;
}}

a {{ color: var(--accent) !important; text-decoration: none; }}
a:hover {{ color: var(--accent-hover) !important; text-decoration: underline; }}

hr {{
    border: none !important;
    border-top: 1px solid var(--line) !important;
    opacity: 1 !important;
    margin: 1.25rem 0 !important;
}}

[data-testid="stSidebar"] {{
    background: var(--panel) !important;
    border-right: 1px solid var(--line) !important;
}}

[data-testid="stSidebar"] * {{ color: var(--fg); }}

.stButton > button,
.stDownloadButton > button,
.stFormSubmitButton > button,
button[kind="primary"],
button[kind="secondary"] {{
    background: var(--panel-alt) !important;
    color: var(--fg) !important;
    border: 1px solid var(--line-strong) !important;
    border-radius: 0 !important;
    box-shadow: none !important;
    font-weight: 600 !important;
    font-size: 0.88rem !important;
    padding: 0.45rem 0.9rem !important;
    transition: border-color 0.12s ease, background 0.12s ease;
}}

button[kind="primary"] {{
    background: var(--accent) !important;
    color: #0b1015 !important;
    border-color: var(--accent) !important;
}}

.stButton > button:hover,
.stDownloadButton > button:hover,
.stFormSubmitButton > button:hover {{
    background: var(--accent) !important;
    color: #0b1015 !important;
    border-color: var(--accent) !important;
}}

.stButton > button:disabled,
.stDownloadButton > button:disabled,
.stFormSubmitButton > button:disabled {{
    color: var(--muted) !important;
    border-color: var(--line) !important;
    background: var(--bg) !important;
    opacity: 0.55 !important;
}}

input, textarea, select,
[data-baseweb="input"], [data-baseweb="textarea"], [data-baseweb="select"] > div {{
    background: var(--panel) !important;
    color: var(--fg) !important;
    border: 1px solid var(--line-strong) !important;
    border-radius: 0 !important;
    box-shadow: none !important;
}}

input:focus, textarea:focus {{
    outline: none !important;
    border-color: var(--accent) !important;
}}

[data-testid="stMetric"] {{
    background: var(--panel) !important;
    border: 1px solid var(--line) !important;
    border-top: 2px solid var(--accent) !important;
    border-radius: 0 !important;
    padding: 0.75rem 0.9rem !important;
    box-shadow: none !important;
}}

[data-testid="stMetricLabel"] {{
    color: var(--muted) !important;
    font-size: 0.78rem !important;
    text-transform: uppercase;
    letter-spacing: 0.04em;
}}

[data-testid="stMetricValue"] {{
    color: var(--fg) !important;
    font-size: 1.45rem !important;
}}

[data-testid="stDataFrame"], [data-testid="stTable"] {{
    border: 1px solid var(--line) !important;
    border-radius: 0 !important;
    background: var(--panel) !important;
}}

[data-testid="stExpander"], [data-testid="stStatus"], [data-testid="stAlert"] {{
    background: var(--panel) !important;
    border: 1px solid var(--line) !important;
    border-radius: 0 !important;
    box-shadow: none !important;
}}

[data-testid="stAlert"] {{ border-left: 3px solid var(--accent) !important; }}
[data-testid="stAlert"][kind="warning"], .stAlert[kind="warning"] {{ border-left-color: var(--warn) !important; }}
[data-testid="stAlert"][kind="error"], .stAlert[kind="error"] {{ border-left-color: var(--danger) !important; }}

.stTabs [data-baseweb="tab-list"] {{
    border-bottom: 1px solid var(--line) !important;
    gap: 0.25rem;
}}
.stTabs [data-baseweb="tab"] {{
    border-radius: 0 !important;
    color: var(--muted) !important;
    background: transparent !important;
    padding: 0.5rem 0.9rem !important;
    font-weight: 600 !important;
}}
.stTabs [aria-selected="true"] {{
    background: var(--panel-alt) !important;
    color: var(--fg) !important;
    border-bottom: 2px solid var(--accent) !important;
}}

.stProgress > div > div {{ background: var(--accent) !important; }}
.stProgress {{ border: 1px solid var(--line); padding: 2px; background: var(--panel); }}
.stCaption {{ color: var(--muted) !important; }}

[data-testid="stImage"] img {{
    border: 1px solid var(--line-strong);
    border-radius: 0 !important;
}}

.osint-card {{
    background: var(--panel);
    border: 1px solid var(--line);
    padding: 0.9rem 1rem;
    margin-bottom: 0.75rem;
}}
.osint-card-title {{
    font-size: 0.78rem;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--muted);
    margin-bottom: 0.35rem;
    font-weight: 700;
}}
.osint-badge {{
    display: inline-block;
    padding: 0.15rem 0.45rem;
    border: 1px solid var(--line-strong);
    background: var(--panel-alt);
    color: var(--fg);
    font-size: 0.78rem;
    font-family: ui-monospace, Consolas, monospace;
    margin-right: 0.35rem;
    margin-bottom: 0.25rem;
}}
.osint-badge-accent {{
    border-color: var(--accent);
    color: var(--accent);
}}
</style>
"""


def _dil_oku() -> str:
    if "ui_lang" in st.session_state and st.session_state["ui_lang"] in ("tr", "en"):
        return str(st.session_state["ui_lang"])
    if CONFIG_OVERRIDES_PATH.exists():
        try:
            veri = json.loads(CONFIG_OVERRIDES_PATH.read_text(encoding="utf-8"))
            if veri.get("ui_lang") in ("tr", "en"):
                st.session_state["ui_lang"] = veri["ui_lang"]
                return str(veri["ui_lang"])
        except (json.JSONDecodeError, OSError):
            pass
    return "tr"


def _dil_kaydet(lang: str) -> None:
    st.session_state["ui_lang"] = lang
    try:
        veri = json.loads(CONFIG_OVERRIDES_PATH.read_text(encoding="utf-8")) if CONFIG_OVERRIDES_PATH.exists() else {}
    except (json.JSONDecodeError, OSError):
        veri = {}
    veri["ui_lang"] = lang
    try:
        CONFIG_OVERRIDES_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_OVERRIDES_PATH.write_text(json.dumps(veri, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def dil_al() -> str:
    """Aktif arayüz dilini (`tr` veya `en`) döner."""

    return _dil_oku()


def t(tr_metin: str, en_metin: str) -> str:
    """Seçili arayüz diline göre Türkçe veya İngilizce metin döner."""

    return en_metin if dil_al() == "en" else tr_metin


_PROFIL_DISI_ANAHTARLAR = {"ui_lang", "profil_id", "_sidebar_ui_lang"}


def profil_degistir(profil_id: str) -> None:
    """Aktif çalışma alanını değiştirir, profile ait oturum verilerini temizler."""

    profil.aktif_yap(profil_id)
    st.session_state["profil_id"] = profil_id
    for anahtar in list(st.session_state.keys()):
        if anahtar not in _PROFIL_DISI_ANAHTARLAR:
            del st.session_state[anahtar]
    st.rerun()


def _profil_secici(aktif_pid: str) -> None:
    """Kenar çubuğunda izole çalışma alanı seçicisini ve kısayolları çizer."""

    kayitlar = profil.profiller()
    isimler = {str(k["id"]): str(k.get("ad") or k["id"]) for k in kayitlar}
    st.sidebar.markdown(f"**{t('Çalışma alanı', 'Workspace')}**")
    secim = st.sidebar.selectbox(
        t("Aktif çalışma alanı", "Active workspace"),
        list(isimler),
        index=list(isimler).index(aktif_pid),
        format_func=lambda pid: isimler.get(pid, pid),
        label_visibility="collapsed",
    )
    if secim != aktif_pid:
        profil_degistir(secim)
    st.sidebar.caption(
        t(
            f"Aktif: {isimler[aktif_pid]} · verileri izole",
            f"Active: {isimler[aktif_pid]} · data isolated",
        )
    )
    try:
        st.sidebar.page_link(
            "pages/0_Profiller.py",
            label=t("Çalışma alanlarını yönet", "Manage workspaces"),
        )
        st.sidebar.page_link(
            "pages/2_VLM_Ayarlari.py",
            label=t("Promptları düzenle", "Edit prompts"),
        )
    except Exception:
        # Eski Streamlit sürümlerinde page_link yoksa gezinme üst menüden yapılır.
        pass
    st.sidebar.divider()


def _dil_secici() -> None:
    mevcut = _dil_oku()
    secim = st.sidebar.radio(
        "Dil / Language",
        ["tr", "en"],
        index=0 if mevcut == "tr" else 1,
        format_func=lambda x: "Türkçe (TR)" if x == "tr" else "English (EN)",
        horizontal=True,
        key="_sidebar_ui_lang",
    )
    if secim != mevcut:
        _dil_kaydet(secim)
        st.rerun()


def yurt_disi_onay_kutusu() -> bool:
    """Yurt dışı aktarım (KVKK m.9) ilk-kullanım onayını `session_state` ile bir kez alır."""

    from config import YURT_DISI_AKTARIM_METNI, YURT_DISI_AKTARIM_METNI_EN

    if st.session_state.get("yurt_disi_onay"):
        return True
    st.warning(t(YURT_DISI_AKTARIM_METNI, YURT_DISI_AKTARIM_METNI_EN))
    onay = st.checkbox(
        t(
            "Onaylıyorum: profil fotoğrafı, post görselleri, caption ve bio fal.ai/OpenRouter'a gönderilebilir.",
            "I confirm: profile photos, post images, captions and bios may be sent to fal.ai/OpenRouter.",
        ),
        key="yurt_disi_onay_kutu",
    )
    if onay:
        st.session_state["yurt_disi_onay"] = True
        return True
    return False


def tema_uygula() -> None:
    """Temayı, aktif çalışma alanını ve dil seçicisini sayfaya uygular."""

    st.markdown(BRUTALIST_CSS, unsafe_allow_html=True)
    profil.kur()
    kayitlar = profil.profiller()
    gecerli = {str(k["id"]) for k in kayitlar}
    pid = st.session_state.get("profil_id") or profil.varsayilan_id()
    if pid not in gecerli:
        pid = profil.varsayilan_id()
    st.session_state["profil_id"] = pid
    profil.aktif_yap(pid)
    _profil_secici(pid)
    _dil_secici()
    st.sidebar.caption(f"Trawl Fishing · v{SURUM} — {SURUM_AD}")


def plotly_tema(fig: Any) -> Any:
    """Plotly grafiklerine gri-mavi brutalist tema uygular."""

    fig.update_layout(
        paper_bgcolor=PALET["panel"],
        plot_bgcolor=PALET["bg"],
        font=dict(color=PALET["fg"], family="Inter, Segoe UI, sans-serif", size=12),
        title_font=dict(color=PALET["fg"], size=14),
        colorway=[PALET["accent"], "#7ca9d6", "#4f7ca8", "#9bb8d3", "#64748b", "#3b6998"],
        xaxis=dict(gridcolor=PALET["line"], zerolinecolor=PALET["line"]),
        yaxis=dict(gridcolor=PALET["line"], zerolinecolor=PALET["line"]),
        margin=dict(l=16, r=16, t=40, b=16),
    )
    return fig


def kart(baslik: str, icerik_html: str) -> None:
    """Sade çerçeveli bilgi kartı çizer."""

    st.markdown(
        f'<div class="osint-card"><div class="osint-card-title">{baslik}</div>{icerik_html}</div>',
        unsafe_allow_html=True,
    )
