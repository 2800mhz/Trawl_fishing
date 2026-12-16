"""Otomatik, durdurulabilir uçtan uca pipeline."""

from __future__ import annotations

import random
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any

import db
from config import GUNLUK_TOKEN_LIMIT, PIPELINE_SLEEP
from modules import analyzer, collector, discovery, profil, vlm_analyzer


def _simdi() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _tum_hedef_limitleri_doldu() -> bool:
    """Aktif tüm hedef sayfalar kendi günlük liker limitine ulaştıysa True döner."""

    hedefler = db.hedef_listele(aktif=True)
    if not hedefler:
        return False
    sayilar = db.liker_gunluk_sayilari()
    for hedef in hedefler:
        limit = discovery.etkin_gunluk_limit(hedef.get("gunluk_liker_limit"))
        if sayilar.get(hedef["username"], 0) < limit:
            return False
    return True


class OtomatikPipeline:
    """Tek IG thread + VLM worker pipeline; kullanıcı `Dur` diyene kadar sürdürür."""

    def __init__(self) -> None:
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.lock = threading.Lock()
        self.mesajlar: deque[dict[str, Any]] = deque(maxlen=300)
        self.hatalar: list[str] = []
        self.dongu = 0
        self.baslangic_ts = ""
        self.son_dongu_ts = ""
        self.son_hata = ""
        self.calisiyor = False
        self.profil_id = ""

    # ------------------------------ Durum ------------------------------
    def _emit(self, seviye: str, mesaj: str, modul: str = "pipeline") -> None:
        kayit = {"ts": _simdi(), "seviye": seviye, "mesaj": mesaj, "modul": modul}
        with self.lock:
            self.mesajlar.append(kayit)
            if seviye == "HATA":
                self.hatalar.append(mesaj)
                self.hatalar = self.hatalar[-100:]
                self.son_hata = mesaj
        try:
            db.log_yaz(seviye, modul, mesaj)
        except Exception:
            pass

    def _progress(self, mesaj: str) -> None:
        self._emit("INFO", mesaj)

    def durum_al(self) -> dict[str, Any]:
        with self.lock:
            mesajlar = list(self.mesajlar)
            hatalar = list(self.hatalar)
            pid = self.profil_id if self.calisiyor else ""

            def _sayilar() -> dict[str, int]:
                return {
                    "kuyruk": len(db.siniflandirilmamis_likerler()),
                    "liker": db.liker_sayisi(),
                    "profil_token": db.bugun_token_toplam(),
                    "hedef_sayisi": len(db.hedef_listele(aktif=True)),
                    "kabul_sayisi": len(db.kullanici_listele({"follow_status": "kabul"})),
                    "kullanici_sayisi": len(db.kullanici_listele()),
                }

            sayilar = profil.baglam_ile(pid, _sayilar) if pid else _sayilar()
            return {
                "calisiyor": self.calisiyor,
                "profil_id": self.profil_id,
                "dongu": self.dongu,
                "baslangic_ts": self.baslangic_ts,
                "son_dongu_ts": self.son_dongu_ts,
                "son_hata": self.son_hata,
                "hatalar": hatalar[-50:],
                "mesajlar": mesajlar[-100:],
                "bugun_token": db.bugun_token_toplam_global(),
                "token_limit": GUNLUK_TOKEN_LIMIT,
                **sayilar,
            }

    # ------------------------------ Başlat / durdur ------------------------------
    def baslat(self, client: Any, model: str | None = None, surekli: bool = True) -> None:
        if self.thread and self.thread.is_alive():
            self._emit("UYARI", "Otomatik pipeline zaten çalışıyor.")
            return
        self.stop_event.clear()
        self.baslangic_ts = _simdi()
        self.son_dongu_ts = ""
        self.son_hata = ""
        self.dongu = 0
        self.hatalar = []
        self.mesajlar.clear()
        self.calisiyor = True
        self.profil_id = profil.aktif_id()
        self.thread = threading.Thread(
            target=profil.baglam_ile,
            args=(self.profil_id, self._calistir, client, model, surekli),
            daemon=True,
            name="ig-osint-otomatik-pipeline",
        )
        self.thread.start()
        self._emit("INFO", "Otomatik pipeline başlatıldı. Dur için DUR butonuna basın.")

    def durdur(self) -> None:
        self.stop_event.set()
        self._emit("UYARI", "Dur isteği alındı. Mevcut çağrı tamamlanınca pipeline durur.")
        if self.thread and self.thread.is_alive():
            # Discovery / collector oran sınırı nedeniyle uzun olabilir; zorla kill yapılmaz.
            pass
        else:
            self.calisiyor = False

    def durdur_ve_bekle(self, timeout: float | None = None) -> None:
        self.durdur()
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout)

    # ------------------------------ Ana döngü ------------------------------
    def _calistir(self, client: Any, model: str | None, surekli: bool) -> None:
        try:
            while not self.stop_event.is_set():
                self.dongu += 1
                dongu_no = self.dongu
                self._emit("INFO", f"Otomatik döngü {dongu_no} başladı.")
                try:
                    self.tek_dongu(client, model=model)
                except vlm_analyzer.BudgetExceededError as exc:
                    self._emit("UYARI", f"Bütçe doldu; pipeline durduruluyor: {exc}")
                    break
                except RuntimeError as exc:
                    mesaj = str(exc)
                    if "Günlük liker limiti" in mesaj or "Günlük profil limiti" in mesaj or "Günlük post limiti" in mesaj:
                        self._emit("UYARI", mesaj)
                        break
                    self._emit("HATA", f"Döngü hatası: {mesaj}")
                except Exception as exc:
                    self._emit("HATA", f"Döngü hatası: {exc}")

                self.son_dongu_ts = _simdi()
                if self.stop_event.is_set() or not surekli:
                    break

                bugun_token = db.bugun_token_toplam_global()
                if bugun_token >= GUNLUK_TOKEN_LIMIT:
                    self._emit("UYARI", f"Bütçe doldu: {bugun_token}/{GUNLUK_TOKEN_LIMIT}.")
                    break
                if _tum_hedef_limitleri_doldu():
                    self._emit(
                        "UYARI",
                        "Tüm aktif hedef sayfaların günlük liker limiti doldu; pipeline durduruluyor.",
                    )
                    break
                aralik = random.uniform(*PIPELINE_SLEEP)
                self._emit("INFO", f"Sonraki döngü {aralik:.0f}sn sonra. DUR ile durdurulabilir.")
                self.stop_event.wait(aralik)
        finally:
            self.calisiyor = False
            if self.stop_event.is_set():
                self._emit("INFO", "Otomatik pipeline kullanıcı isteğiyle durduruldu.")
            else:
                self._emit("INFO", "Otomatik pipeline tamamlandı.")

    def tek_dongu(self, client: Any, model: str | None = None) -> dict[str, Any]:
        """Tek tam döngü: discovery → temel VLM → kabul derin toplama → derin VLM → segment."""

        ozet = {"discovery": [], "temel": 0, "derin": 0, "derin_vlm": 0, "hatalar": []}

        def hata(mesaj: str) -> None:
            ozet["hatalar"].append(mesaj)  # type: ignore[union-attr]
            self._emit("HATA", mesaj)

        # 1. Hedef sayfa discovery
        hedefler = db.hedef_listele(aktif=True)
        self._emit("INFO", f"{len(hedefler)} aktif hedef sayfa taranacak.")
        for i, hedef in enumerate(hedefler, start=1):
            if self.stop_event.is_set():
                return ozet
            sayfa = hedef["username"]
            limit = discovery.etkin_gunluk_limit(hedef.get("gunluk_liker_limit"))
            bugun_liker = db.liker_gunluk_sayisi(sayfa)
            if bugun_liker >= limit:
                self._emit(
                    "INFO",
                    f"{sayfa}: günlük liker limiti dolu ({bugun_liker}/{limit}); atlandı.",
                )
                continue
            self._emit("INFO", f"Discovery {i}/{len(hedefler)}: {sayfa} (günlük limit: {limit})")
            try:
                sonuc = discovery.sayfa_tara(
                    client,
                    sayfa,
                    int(hedef.get("post_sayisi") or 5),
                    ilerleme_callback=lambda i, total, mesaj, sayfa=sayfa: self._progress(f"{sayfa}: {mesaj}"),
                    gunluk_limit=limit,
                )
                ozet["discovery"].append({"username": sayfa, **sonuc})  # type: ignore[union-attr]
                self._emit(
                    "INFO",
                    f"{sayfa}: liker={sonuc.get('cekilen_liker', 0)}, post={sonuc.get('post_sayisi', 0)}, "
                    f"hata={len(sonuc.get('hatalar') or [])}",
                )
                for hata_mesaji in sonuc.get("hatalar") or []:
                    self._emit("UYARI", f"{sayfa}: {hata_mesaji}")
            except Exception as exc:
                hata(f"{sayfa} discovery hatası: {exc}")

        # 2. Temel VLM kuyruğu
        kuyruk = db.siniflandirilmamis_likerler()
        self._emit("INFO", f"Temel VLM kuyruğu: {len(kuyruk)} kullanıcı.")
        if kuyruk and db.bugun_token_toplam_global() < GUNLUK_TOKEN_LIMIT and not self.stop_event.is_set():
            try:
                def temel_ilerleme(tamamlanan: int, toplam: int, username: str, hata_mesaji: str | None = None) -> None:
                    if hata_mesaji:
                        self._emit("UYARI", f"{username}: {hata_mesaji}")
                    self._emit("INFO", f"Temel VLM {tamamlanan}/{toplam}: {username}")

                sonuclar = vlm_analyzer.toplu_siniflandir(kuyruk, ilerleme_cb=temel_ilerleme, model=model, client=client)
                ozet["temel"] = len(sonuclar)
            except vlm_analyzer.BudgetExceededError:
                raise
            except Exception as exc:
                hata(f"Temel VLM hatası: {exc}")

        # 3. Kabul edenler için derin toplama
        kabul = [k for k in db.kullanici_listele({"follow_status": "kabul"}) if k.get("username")]
        derin_bekleyenler = [k for k in kabul if not k.get("derin_vlm_ts")]
        self._emit("INFO", f"Kabul edenler: {len(kabul)}; derin işlemeye alınacak: {len(derin_bekleyenler)}.")

        for i, kullanici in enumerate(derin_bekleyenler, start=1):
            if self.stop_event.is_set():
                return ozet
            if db.bugun_token_toplam_global() >= GUNLUK_TOKEN_LIMIT:
                raise vlm_analyzer.BudgetExceededError("Günlük token limiti doldu.")
            username = kullanici["username"]
            self._emit("INFO", f"Derin toplama {i}/{len(derin_bekleyenler)}: {username}")
            try:
                sonuc = collector.derin_toplama(
                    client,
                    username,
                    ilerleme_cb=lambda mesaj, username=username: self._progress(f"{username}: {mesaj}"),
                )
                ozet["derin"] = int(ozet["derin"]) + 1  # type: ignore[assignment]
                self._emit(
                    "INFO",
                    f"{username} derin toplama: post={sonuc.get('post', 0)}, "
                    f"following={sonuc.get('following', 0)}, follower={sonuc.get('follower', 0)}, "
                    f"hata={len(sonuc.get('hatalar') or [])}",
                )
                for hata_mesaji in sonuc.get("hatalar") or []:
                    self._emit("UYARI", f"{username}: {hata_mesaji}")
            except Exception as exc:
                hata(f"{username} derin toplama hatası: {exc}")

        # 4. Derin VLM
        kabul = [k for k in db.kullanici_listele({"follow_status": "kabul"}) if k.get("username")]
        derin_vlm_bekleyenler = [k["username"] for k in kabul if not k.get("derin_vlm_ts")]
        if derin_vlm_bekleyenler and db.bugun_token_toplam_global() < GUNLUK_TOKEN_LIMIT and not self.stop_event.is_set():
            self._emit("INFO", f"Derin VLM kuyruğu: {len(derin_vlm_bekleyenler)} kullanıcı.")
            try:
                def derin_ilerleme(tamamlanan: int, toplam: int, username: str, hata_mesaji: str | None = None) -> None:
                    if hata_mesaji:
                        self._emit("UYARI", f"{username}: {hata_mesaji}")
                    self._emit("INFO", f"Derin VLM {tamamlanan}/{toplam}: {username}")

                sonuclar = vlm_analyzer.toplu_derin_analiz(
                    derin_vlm_bekleyenler,
                    ilerleme_cb=derin_ilerleme,
                    model=model,
                    client=client,
                )
                ozet["derin_vlm"] = len(sonuclar)
            except vlm_analyzer.BudgetExceededError:
                raise
            except Exception as exc:
                hata(f"Derin VLM hatası: {exc}")

        # 5. Segment analizi
        if not self.stop_event.is_set():
            try:
                segmentler = analyzer.segment_uret()
                self._emit("INFO", f"Segment analizi tamamlandı: {len(segmentler)} kayıt.")
            except Exception as exc:
                hata(f"Segment analizi hatası: {exc}")

        return ozet


OTOMATIK_PIPELINE = OtomatikPipeline()
