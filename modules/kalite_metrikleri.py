"""Ground truth tabanlı kalite metrikleri: bot ön eleme, doğruluk ve kalibrasyon."""

from __future__ import annotations

import json
from typing import Any

import db

PROMPT_HASH_YOK = "prompt_hash_yok"
YETERSIZ_ORNEK_ESIGI = 30
GUVEN_KOVALARI: tuple[tuple[float, float, str], ...] = (
    (0.0, 0.5, "0.00-0.50"),
    (0.5, 0.7, "0.50-0.70"),
    (0.7, 0.85, "0.70-0.85"),
    (0.85, 1.0, "0.85-1.00"),
)


def _oran(pay: int, payda: int) -> float:
    return round(pay / payda, 3) if payda else 0.0


def _guven_degeri(deger: Any) -> float:
    try:
        return max(0.0, min(1.0, float(deger or 0.0)))
    except (TypeError, ValueError):
        return 0.0


def _bot_etiketi(row: dict[str, Any]) -> str:
    """Ön eleme kararını `bot_alt_sinyaller` içinden, yoksa `hesap_tipi`nden okur."""

    ham = row.get("bot_alt_sinyaller")
    veri: dict[str, Any] = {}
    if isinstance(ham, dict):
        veri = ham
    elif ham:
        try:
            okunan = json.loads(ham)
            if isinstance(okunan, dict):
                veri = okunan
        except (json.JSONDecodeError, TypeError):
            veri = {}
    etiket = str(veri.get("bot_etiket") or "").strip()
    if etiket:
        return etiket
    return str(row.get("hesap_tipi") or "belirsiz").strip() or "belirsiz"


def kalibrasyon_hesapla(
    satirlar: list[dict[str, Any]],
    guven_alani: str = "vlm_cinsiyet_guven",
    tahmin_alani: str = "vlm_cinsiyet",
    gt_alani: str = "manuel_etiket",
) -> dict[str, Any]:
    """Güven kovaları için gözlenen doğruluk ve ECE (Expected Calibration Error) hesaplar.

    Kovalar: [0.0, 0.5), [0.5, 0.7), [0.7, 0.85), [0.85, 1.0]. Bir kovada
    `n < 30` ise `yetersiz_ornek=True` ve `uyari` metni doldurulur.
    """

    sayaclar = [
        {"alt": alt, "ust": ust, "etiket": etiket, "n": 0, "dogru": 0, "guven_toplam": 0.0}
        for alt, ust, etiket in GUVEN_KOVALARI
    ]
    for row in satirlar:
        gt = str(row.get(gt_alani) or "").strip()
        if not gt:
            continue
        guven = _guven_degeri(row.get(guven_alani))
        tahmin = str(row.get(tahmin_alani) or "belirsiz").strip() or "belirsiz"
        dogru = tahmin == gt
        for indeks, (alt, ust, _) in enumerate(GUVEN_KOVALARI):
            son_kova = indeks == len(GUVEN_KOVALARI) - 1
            if guven >= alt and (guven <= ust if son_kova else guven < ust):
                sayaclar[indeks]["n"] += 1
                sayaclar[indeks]["dogru"] += int(dogru)
                sayaclar[indeks]["guven_toplam"] += guven
                break

    toplam = sum(s["n"] for s in sayaclar)
    ece = 0.0
    kovalar: list[dict[str, Any]] = []
    for s in sayaclar:
        n = s["n"]
        ortalama_guven = s["guven_toplam"] / n if n else 0.0
        gozlenen = s["dogru"] / n if n else 0.0
        if n:
            ece += (n / toplam) * abs(gozlenen - ortalama_guven)
        yetersiz = 0 < n < YETERSIZ_ORNEK_ESIGI
        kovalar.append(
            {
                "etiket": s["etiket"],
                "alt": s["alt"],
                "ust": s["ust"],
                "n": n,
                "ortalama_guven": round(ortalama_guven, 3),
                "gozlenen_dogruluk": round(gozlenen, 3),
                "yetersiz_ornek": yetersiz,
                "uyari": f"Yetersiz örnek (n < {YETERSIZ_ORNEK_ESIGI})" if yetersiz else "",
            }
        )
    return {"ece": round(ece, 3), "toplam": toplam, "kovalar": kovalar}


def _karmasiklik_matrisi(
    satirlar: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, int]], dict[str, int]]:
    karmasiklik: dict[str, dict[str, int]] = {}
    tp = fp = fn = tn = 0
    for row in satirlar:
        gt = str(row.get("manuel_hesap_tipi") or "").strip()
        if not gt:
            continue
        tahmin = _bot_etiketi(row)
        karmasiklik.setdefault(gt, {})
        karmasiklik[gt][tahmin] = karmasiklik[gt].get(tahmin, 0) + 1
        tahmin_bot = tahmin == "bot_supheli"
        gt_bot = gt == "bot_supheli"
        if tahmin_bot and gt_bot:
            tp += 1
        elif tahmin_bot and not gt_bot:
            fp += 1
        elif not tahmin_bot and gt_bot:
            fn += 1
        else:
            tn += 1
    return karmasiklik, {"tp": tp, "fp": fp, "fn": fn, "tn": tn}


def _gt_satirlari_sec(satirlar: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    return [
        s
        for s in (satirlar or [])
        if str(s.get("manuel_hesap_tipi") or "").strip()
        or str(s.get("manuel_etiket") or "").strip()
    ]


def _tek_grup_hesapla(gt_satirlar: list[dict[str, Any]]) -> dict[str, Any]:
    karmasiklik, sayim = _karmasiklik_matrisi(gt_satirlar)
    tp, fp, fn, tn = sayim["tp"], sayim["fp"], sayim["fn"], sayim["tn"]
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0

    cinsiyet_toplam = 0
    cinsiyet_dogru = 0
    tip_toplam = 0
    tip_dogru = 0
    for row in gt_satirlar:
        gt_etiket = str(row.get("manuel_etiket") or "").strip()
        if gt_etiket:
            cinsiyet_toplam += 1
            tahmin_etiket = str(row.get("vlm_cinsiyet") or "belirsiz").strip() or "belirsiz"
            cinsiyet_dogru += int(tahmin_etiket == gt_etiket)
        gt_tip = str(row.get("manuel_hesap_tipi") or "").strip()
        if gt_tip:
            tip_toplam += 1
            tahmin_tip = str(row.get("hesap_tipi") or "belirsiz").strip() or "belirsiz"
            tip_dogru += int(tahmin_tip == gt_tip)

    return {
        "toplam_gt": len(gt_satirlar),
        "bot_on_eleme": {
            **sayim,
            "precision": round(precision, 3),
            "recall": round(recall, 3),
            "f1": round(f1, 3),
            "destek": {"bot": tp + fn, "bot_olmayan": fp + tn},
            "karmasiklik": karmasiklik,
        },
        "cinsiyet": {
            "dogruluk": _oran(cinsiyet_dogru, cinsiyet_toplam),
            "toplam": cinsiyet_toplam,
        },
        "hesap_tipi": {
            "dogruluk": _oran(tip_dogru, tip_toplam),
            "toplam": tip_toplam,
        },
        "kalibrasyon": kalibrasyon_hesapla(gt_satirlar),
        "hesap_tipi_kalibrasyon": kalibrasyon_hesapla(
            gt_satirlar,
            guven_alani="hesap_tipi_guven",
            tahmin_alani="hesap_tipi",
            gt_alani="manuel_hesap_tipi",
        ),
    }


def hesapla(satirlar: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Ground truth kayıtlarından bot ön eleme, doğruluk ve kalibrasyon metrikleri üretir.

    `satirlar` verilmezse aktif çalışma alanının ground truth kayıtları okunur.
    Tahminler `hesap_tipi`, `vlm_cinsiyet` ve `bot_alt_sinyaller` alanlarından;
    gerçek etiketler `manuel_hesap_tipi` ve `manuel_etiket` alanlarından alınır.
    Kayıtlar `prompt_hash`e göre ayrı gruplarda hesaplanır; farklı prompt veya
    persona ile üretilmiş tahminlerin ground truth'u tek metrikte birleştirilmez.
    """

    if satirlar is None:
        satirlar = db.ground_truth_listele()
    gt_satirlar = _gt_satirlari_sec(satirlar)

    gruplar: dict[str, list[dict[str, Any]]] = {}
    for row in gt_satirlar:
        anahtar = str(row.get("prompt_hash") or "").strip() or PROMPT_HASH_YOK
        gruplar.setdefault(anahtar, []).append(row)

    prompt_gruplari: dict[str, dict[str, Any]] = {}
    for anahtar in sorted(gruplar):
        metrik = _tek_grup_hesapla(gruplar[anahtar])
        metrik["prompt_hash"] = "" if anahtar == PROMPT_HASH_YOK else anahtar
        prompt_gruplari[anahtar] = metrik

    sonuc: dict[str, Any] = {
        "toplam_gt": len(gt_satirlar),
        "prompt_gruplari": prompt_gruplari,
    }
    if len(prompt_gruplari) == 1:
        tek_grup = next(iter(prompt_gruplari.values()))
        sonuc.update({k: v for k, v in tek_grup.items() if k != "prompt_hash"})
    return sonuc
