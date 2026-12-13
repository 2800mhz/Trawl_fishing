"""VLM ayarları: fal.ai key, model, bütçe ve prompt editörü."""

from __future__ import annotations

import json
from typing import Any

import streamlit as st

import db
from config import CONFIG_OVERRIDES_PATH, FAL_KEY_ENV, GUNLUK_TOKEN_LIMIT, KVKK_UYARISI, TAKIP_LISTE_GUVEN_ESIK
from modules import ui, vlm_analyzer

ui.tema_uygula()
st.title(ui.t("VLM Ayarları", "VLM Settings"))
st.warning(ui.t(KVKK_UYARISI, "This tool collects personal data (OSINT). Usage responsibility belongs to the user."))
db.kur()

def _overrides_al() -> dict[str, Any]:
    if not CONFIG_OVERRIDES_PATH.exists():
        return {}
    try:
        return json.loads(CONFIG_OVERRIDES_PATH.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


def _overrides_yaz(veri: dict[str, Any]) -> None:
    CONFIG_OVERRIDES_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_OVERRIDES_PATH.write_text(json.dumps(veri, ensure_ascii=False, indent=2), encoding="utf-8")


overrides = _overrides_al()
panel_key_kayitli = bool((overrides.get("fal_key") or "").strip())
env_key_yuklu = bool((FAL_KEY_ENV or "").strip())
key_oncelik = "Panel" if panel_key_kayitli else ".env" if env_key_yuklu else "Yok"

# ------------------------------ API key + model + bütçe ------------------------------
st.subheader("fal.ai API key ve model")

key_durum = "Panel API key kayıtlı" if panel_key_kayitli else ".env anahtarı yüklü" if env_key_yuklu else "API key girilmemiş"
st.info(f"API key durumu: **{key_durum}**. Öncelik: **{key_oncelik}**. Kayıtlı anahtar değeri gösterilmez.")

panel_api_key = st.text_input(
    "fal.ai API key (panelde girilirse .env geçersiz olur)",
    type="password",
    value="",
    placeholder="FAL_KEY",
    help="Boş bırakırsanız mevcut panel key korunur; panel key silinirse .env kullanılır.",
)

modeller = vlm_analyzer.modelleri_listele()
mevcut_model = overrides.get("model") or vlm_analyzer._model_al()
if mevcut_model not in modeller:
    modeller.insert(0, mevcut_model)
secili_model = st.selectbox(
    "Model",
    modeller,
    index=modeller.index(mevcut_model),
    format_func=vlm_analyzer.model_etiketi,
    help=(
        "Varsayılan Qwen2.5-VL; opsiyonel kalite; Fal.ai OpenRouter [Vision] üzerinden "
        "Gemma, Qwen, Pixtral, GPT, Gemini ve Claude modelleri."
    ),
)

custom_openrouter_model = st.text_input(
    "Özel OpenRouter model adı (opsiyonel)",
    placeholder="google/gemma-3-27b-it",
    help="Listede olmayan herhangi bir OpenRouter görüntü model adını `provider/model` biçiminde yazın.",
)
if custom_openrouter_model.strip():
    secili_model = vlm_analyzer.openrouter_model_degeri(custom_openrouter_model)

custom_fal_endpoint = st.text_input(
    "Özel Fal.ai endpoint (opsiyonel)",
    placeholder="fal-ai/... veya openrouter/router/vision::provider/model",
    help="Listede olmayan Fal.ai endpoint veya `openrouter/router/vision::model` seçimi.",
)
if custom_fal_endpoint.strip():
    secili_model = custom_fal_endpoint.strip()

if st.button("Fal endpoint test et"):
    with st.spinner("Fal.ai endpoint test ediliyor..."):
        test_sonucu = vlm_analyzer.fal_endpoint_test(secili_model)
    if test_sonucu.get("basarili"):
        st.success("Fal.ai endpoint erişilebilir.")
        if not test_sonucu.get("json_ok"):
            st.warning("Endpoint cevap verdi ancak JSON doğrulaması başarısız.")
    else:
        st.error(test_sonucu.get("hata", "Fal.ai testi başarısız."))
    st.json(test_sonucu)

kaydet_col, sil_col = st.columns(2)
if kaydet_col.button("Ayarları kaydet"):
    yeni = dict(overrides)
    if panel_api_key.strip():
        yeni["fal_key"] = panel_api_key.strip()
    yeni["model"] = secili_model
    _overrides_yaz(yeni)
    st.success("API key/model ayarları `data/config_overrides.json` içine kaydedildi.")
    st.rerun()

if sil_col.button("Panel API key'i sil"):
    yeni = dict(overrides)
    yeni.pop("fal_key", None)
    yeni["model"] = secili_model
    _overrides_yaz(yeni)
    st.success("Panel API key kaldırıldı; `.env` kullanılacak.")
    st.rerun()

st.divider()
st.subheader("Günlük bütçe")
bugun = db.bugun_token_toplam()
limit = GUNLUK_TOKEN_LIMIT
oran = min(1.0, bugun / limit) if limit else 0
kalan = max(0, limit - bugun)
tahmini = max(1, vlm_analyzer._token_tahmin("", 1))
kalan_tahmini = kalan // tahmini

st.progress(oran)
st.write(f"Bugün: **{bugun:,} / {limit:,} token**".replace(",", "."))
st.write(f"Kalan: **{kalan:,} token**".replace(",", "."))
st.write(f"Kalan tahmini sınıflandırma: **{kalan_tahmini}**")
st.caption(f"Varsayılan güven/gerçeklik eşiği: {TAKIP_LISTE_GUVEN_ESIK:.2f}. Günlük limit config.py üzerinden `GUNLUK_TOKEN_LIMIT` ile değişir.")
if bugun >= limit:
    st.warning("Bütçe doldu. Pipeline durur; panel bu uyarıyı gösterir.")
elif oran >= 0.8:
    st.warning("Bütçenin %80'i kullanıldı.")

# ------------------------------ Hedef Persona & Güven Skalası ------------------------------
st.divider()
st.subheader(ui.t("Hedef Persona & Güven Skalası Promptu", "Target Persona & Trust-Scale Prompt"))
st.caption(
    "Sistemin hangi hedef kitleyi (akademisyen, influencer, teknoloji/kurucu vb.) arayacağını "
    "ve güven/gerçeklik skorunu neye göre puanlayacağını buradan promptlayabilirsiniz."
)
persona_mevcut = vlm_analyzer.persona_ayari_al()
sablon_anahtarlari = list(vlm_analyzer.PERSONA_SABLONLARI.keys()) + ["ozel"]
sablon_index = sablon_anahtarlari.index(persona_mevcut["preset"]) if persona_mevcut["preset"] in sablon_anahtarlari else 0

secili_preset = st.selectbox(
    "Hedef Persona Şablonu",
    sablon_anahtarlari,
    index=sablon_index,
    format_func=lambda k: "Özel Prompt (Serbest)" if k == "ozel" else vlm_analyzer.PERSONA_SABLONLARI[k]["etiket"],
)
varsayilan_metin = (
    persona_mevcut["prompt"]
    if secili_preset == persona_mevcut["preset"] or secili_preset == "ozel"
    else vlm_analyzer.PERSONA_SABLONLARI[secili_preset]["prompt"]
)
guven_skalasi_prompt = st.text_area(
    "Güven Skalası & Değerlendirme Promptu",
    value=varsayilan_metin,
    height=120,
)
if st.button("Persona & Güven Promptunu Kaydet"):
    yeni = dict(overrides)
    yeni["persona_preset"] = secili_preset
    yeni["guven_skalasi_prompt"] = guven_skalasi_prompt.strip()
    _overrides_yaz(yeni)
    db.vlm_cache_temizle()
    st.success("Hedef persona ve güven skalası promptu kaydedildi; VLM cache yenilendi.")
    st.rerun()

# ------------------------------ Advanced prompt editörü ------------------------------
st.divider()
with st.expander("Advanced — Prompt editörü", expanded=False):
    st.warning("Prompt kaydetmek cache'i sıfırlar.")
    prompt_veri = vlm_analyzer.prompt_yukle()
    temel_tab, derin_tab = st.tabs(["Temel", "Derin"])

    with temel_tab:
        temel_system = st.text_area("Temel system prompt", value=prompt_veri["temel_system"], height=240, key="temel_system")
        temel_user = st.text_area("Temel user prompt", value=prompt_veri["temel_user"], height=140, key="temel_user")

    with derin_tab:
        derin_system = st.text_area("Derin system prompt", value=prompt_veri["derin_system"], height=240, key="derin_system")
        derin_user = st.text_area("Derin user prompt", value=prompt_veri["derin_user"], height=160, key="derin_user")

    kaydet_col, sifirla_col, test_col = st.columns(3)
    if kaydet_col.button("Kaydet"):
        vlm_analyzer.prompt_kaydet(temel_system, temel_user, derin_system, derin_user)
        st.success("Promptlar kaydedildi; cache sıfırlandı.")
        st.rerun()

    if sifirla_col.button("Varsayılana dön"):
        vlm_analyzer.prompt_sifirla()
        st.success("Varsayılan promptlara dönüldü; cache sıfırlandı.")
        st.rerun()

    test_username = st.text_input("Test kullanıcı adı", key="test_username", placeholder="kullanici_adi")
    if test_col.button("Test et"):
        if not test_username.strip():
            st.error("Test kullanıcı adı zorunludur.")
        else:
            try:
                import ig_client

                try:
                    client = ig_client.session_yukle()
                except Exception:
                    client = None
                sonuc = vlm_analyzer.temel_analiz(
                    client,
                    test_username.strip().lstrip("@").lower(),
                    model=secili_model,
                    force=True,
                )
                st.json(sonuc)
            except vlm_analyzer.BudgetExceededError as exc:
                st.warning(f"Bütçe doldu: {exc}")
            except Exception as exc:
                st.error(f"Test başarısız: {exc}")

    st.caption(f"Prompt versiyonu: `{prompt_veri.get('prompt_versiyon', '')}`")

st.warning(KVKK_UYARISI)
