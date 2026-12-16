"""SQLite bağlantısı, şema ve CRUD işlemleri."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from config import CELISKI_ESIK, SAKLAMA_GUN, VLM_CACHE_SAAT
from modules import profil

KULLANICI_KOLONLARI = {
    "username",
    "full_name",
    "bio",
    "pp_url",
    "pp_hash",
    "is_private",
    "is_verified",
    "ig_pk",
    "is_business",
    "business_category",
    "follower_count",
    "following_count",
    "external_url",
    "public_email",
    "public_phone",
    "hesap_yasi_tahmini",
    "vlm_cinsiyet",
    "vlm_cinsiyet_guven",
    "vlm_cinsiyet_ham",
    "vlm_yas_araligi",
    "vlm_yas_guven",
    "vlm_ilgi_alanlari",
    "vlm_hayat_tarzi",
    "vlm_meslek_ipuclari",
    "vlm_bio_analiz",
    "vlm_kisisel_not",
    "vlm_model",
    "vlm_input_tokens",
    "vlm_output_tokens",
    "vlm_ham_json",
    "vlm_ts",
    "hesap_tipi",
    "hesap_tipi_guven",
    "gerceklik_skoru",
    "pp_tipi",
    "prompt_hash",
    "model",
    "siniflandirma_gerekcesi",
    "bio_varliklar",
    "bio_arastirma",
    "osint_rapor",
    "osint_rapor_ts",
    "iliski_durumu",
    "iliski_kaniti",
    "sehir_kaniti",
    "kriter_karar",
    "kriter_skor",
    "kriter_neden",
    "kriter_sorgu",
    "pass1_ts",
    "pass2_ts",
    "pass3_ts",
    "on_eleme",
    "sinyal_json",
    "celiski_skoru",
    "celiski_notu",
    "bot_skoru",
    "bot_alt_sinyaller",
    "uzman_onay",
    "post_gorsel_vlm",
    "konum_v2_json",
    "ulke",
    "semt",
    "konum_guven",
    "anlati_json",
    "manuel_etiket",
    "manuel_hesap_tipi",
    "manuel_not",
    "manuel_ts",
    "derin_vlm_ilgi",
    "derin_vlm_mekan_tipleri",
    "derin_vlm_marka_ipuclari",
    "derin_vlm_kisisel_not",
    "derin_vlm_ts",
    "top_hashtagler",
    "aktif_saatler",
    "aktif_gunler",
    "emoji_imzasi",
    "dil_orani",
    "bio_link_icerik",
    "konum_ipuclari",
    "okul",
    "sehir",
    "is_",
    "yas",
    "kaynak_sayfa",
    "toplanma_ts",
    "guncelleme_ts",
    "follow_status",
    "takip_atilma_ts",
    "durum_guncelleme_ts",
}

POST_KOLONLARI = {
    "username",
    "image_url",
    "image_hash",
    "caption",
    "hashtags",
    "location",
    "like_count",
    "comment_count",
    "taken_at",
    "cekilme_ts",
}

SEMA = """
CREATE TABLE IF NOT EXISTS hedef_sayfalar(
    username TEXT PRIMARY KEY,
    post_sayisi INTEGER DEFAULT 5,
    gunluk_liker_limit INTEGER DEFAULT 0,
    eklenme_ts TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    son_tarama_ts TIMESTAMP,
    aktif INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS likerler(
    username TEXT,
    kaynak_sayfa TEXT,
    kaynak_post TEXT,
    cekilme_ts TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (username, kaynak_post)
);
CREATE INDEX IF NOT EXISTS idx_likerler_user ON likerler(username);

CREATE TABLE IF NOT EXISTS kullanicilar(
    username TEXT PRIMARY KEY,
    full_name TEXT,
    bio TEXT,
    pp_url TEXT,
    pp_hash TEXT,
    is_private INTEGER,
    is_verified INTEGER,
    ig_pk TEXT,
    is_business INTEGER,
    business_category TEXT,
    follower_count INTEGER,
    following_count INTEGER,
    external_url TEXT,
    public_email TEXT,
    public_phone TEXT,
    hesap_yasi_tahmini INTEGER,

    vlm_cinsiyet TEXT,
    vlm_cinsiyet_guven REAL,
    vlm_cinsiyet_ham TEXT,
    vlm_yas_araligi TEXT,
    vlm_yas_guven REAL,
    vlm_ilgi_alanlari TEXT,
    vlm_hayat_tarzi TEXT,
    vlm_meslek_ipuclari TEXT,
    vlm_bio_analiz TEXT,
    vlm_kisisel_not TEXT,
    vlm_model TEXT,
    vlm_input_tokens INTEGER,
    vlm_output_tokens INTEGER,
    vlm_ham_json TEXT,
    vlm_ts TIMESTAMP,

    hesap_tipi TEXT,
    hesap_tipi_guven REAL,
    gerceklik_skoru REAL,
    pp_tipi TEXT,
    prompt_hash TEXT,
    model TEXT,
    siniflandirma_gerekcesi TEXT,
    bio_varliklar TEXT,
    bio_arastirma TEXT,
    osint_rapor TEXT,
    osint_rapor_ts TIMESTAMP,
    iliski_durumu TEXT,
    iliski_kaniti TEXT,
    sehir_kaniti TEXT,
    kriter_karar TEXT,
    kriter_skor REAL,
    kriter_neden TEXT,
    kriter_sorgu TEXT,

    pass1_ts TIMESTAMP,
    pass2_ts TIMESTAMP,
    pass3_ts TIMESTAMP,
    on_eleme INTEGER DEFAULT 0,
    sinyal_json TEXT,
    celiski_skoru REAL,
    celiski_notu TEXT,
    bot_skoru REAL,
    bot_alt_sinyaller TEXT,
    uzman_onay INTEGER DEFAULT 0,
    post_gorsel_vlm TEXT,
    konum_v2_json TEXT,
    ulke TEXT,
    semt TEXT,
    konum_guven REAL,
    anlati_json TEXT,
    manuel_etiket TEXT,
    manuel_hesap_tipi TEXT,
    manuel_not TEXT,
    manuel_ts TIMESTAMP,

    derin_vlm_ilgi TEXT,
    derin_vlm_mekan_tipleri TEXT,
    derin_vlm_marka_ipuclari TEXT,
    derin_vlm_kisisel_not TEXT,
    derin_vlm_ts TIMESTAMP,

    top_hashtagler TEXT,
    aktif_saatler TEXT,
    aktif_gunler TEXT,
    emoji_imzasi TEXT,
    dil_orani TEXT,
    bio_link_icerik TEXT,
    konum_ipuclari TEXT,

    okul TEXT,
    sehir TEXT,
    is_ TEXT,
    yas INTEGER,

    kaynak_sayfa TEXT,
    toplanma_ts TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    guncelleme_ts TIMESTAMP,

    follow_status TEXT DEFAULT 'yok',
    takip_atilma_ts TIMESTAMP,
    durum_guncelleme_ts TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_kullanicilar_status ON kullanicilar(follow_status);
CREATE INDEX IF NOT EXISTS idx_kullanicilar_cinsiyet ON kullanicilar(vlm_cinsiyet);

CREATE TABLE IF NOT EXISTS postlar(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT,
    image_url TEXT,
    image_hash TEXT,
    caption TEXT,
    hashtags TEXT,
    location TEXT,
    like_count INTEGER,
    comment_count INTEGER,
    taken_at TIMESTAMP,
    cekilme_ts TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_postlar_user ON postlar(username);

CREATE TABLE IF NOT EXISTS tagged_postlar(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT,
    tagger_username TEXT,
    image_url TEXT,
    caption TEXT,
    taken_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS network(
    username TEXT,
    follows_username TEXT,
    tur TEXT,
    cekilme_ts TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (username, follows_username, tur)
);
CREATE INDEX IF NOT EXISTS idx_network_username ON network(username);
CREATE INDEX IF NOT EXISTS idx_network_follows ON network(follows_username);

CREATE TABLE IF NOT EXISTS segmentler(
    username TEXT,
    segment TEXT,
    skor REAL,
    PRIMARY KEY (username, segment)
);

CREATE TABLE IF NOT EXISTS api_kullanim(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    model TEXT,
    islem_tipi TEXT,
    username TEXT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    tahmini INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS vlm_cache(
    cache_key TEXT PRIMARY KEY,
    username TEXT,
    sonuc_json TEXT,
    ts TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS log(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    seviye TEXT,
    modul TEXT,
    mesaj TEXT
);

CREATE TABLE IF NOT EXISTS yorumcular(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT,
    post_id TEXT,
    kaynak_sayfa TEXT,
    yorum_metni TEXT,
    ts TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(username, post_id)
);
CREATE INDEX IF NOT EXISTS idx_yorumcular_user ON yorumcular(username);
"""


def utc_simdi() -> str:
    """UTC zaman damgası döner."""

    return datetime.now(timezone.utc).isoformat()


def lokal_zaman(deger: str | datetime | None) -> str:
    """UTC kayıtlı zamanı panel için lokal saatte gösterir; DB'de her şey UTC kalır."""

    if not deger:
        return ""
    if isinstance(deger, datetime):
        dt = deger
    else:
        try:
            dt = datetime.fromisoformat(str(deger).replace("Z", "+00:00").replace(" ", "T"))
        except ValueError:
            return str(deger)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone().isoformat(timespec="seconds")


def baglan() -> sqlite3.Connection:
    """Aktif profilin WAL modunda SQLite bağlantısını döner."""

    db_yolu = profil.db_yolu()
    db_yolu.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_yolu, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def _islem():
    """Transaction uygular ve bağlantıyı her zaman kapatır."""

    conn = baglan()
    try:
        with conn:
            yield conn
    finally:
        conn.close()


YENI_KULLANICI_KOLONLARI: dict[str, str] = {
    "ig_pk": "TEXT",
    "vlm_cinsiyet_ham": "TEXT",
    "hesap_tipi": "TEXT",
    "hesap_tipi_guven": "REAL",
    "gerceklik_skoru": "REAL",
    "pp_tipi": "TEXT",
    "prompt_hash": "TEXT",
    "model": "TEXT",
    "siniflandirma_gerekcesi": "TEXT",
    "bio_varliklar": "TEXT",
    "bio_arastirma": "TEXT",
    "osint_rapor": "TEXT",
    "osint_rapor_ts": "TIMESTAMP",
    "iliski_durumu": "TEXT",
    "iliski_kaniti": "TEXT",
    "sehir_kaniti": "TEXT",
    "kriter_karar": "TEXT",
    "kriter_skor": "REAL",
    "kriter_neden": "TEXT",
    "kriter_sorgu": "TEXT",
    "pass1_ts": "TIMESTAMP",
    "pass2_ts": "TIMESTAMP",
    "pass3_ts": "TIMESTAMP",
    "on_eleme": "INTEGER DEFAULT 0",
    "sinyal_json": "TEXT",
    "celiski_skoru": "REAL",
    "celiski_notu": "TEXT",
    "bot_skoru": "REAL",
    "bot_alt_sinyaller": "TEXT",
    "uzman_onay": "INTEGER DEFAULT 0",
    "post_gorsel_vlm": "TEXT",
    "konum_v2_json": "TEXT",
    "ulke": "TEXT",
    "semt": "TEXT",
    "konum_guven": "REAL",
    "anlati_json": "TEXT",
    "manuel_etiket": "TEXT",
    "manuel_hesap_tipi": "TEXT",
    "manuel_not": "TEXT",
    "manuel_ts": "TIMESTAMP",
}

YENI_LIKER_KOLONLARI: dict[str, str] = {
    "co_occurrence": "INTEGER DEFAULT 1",
    "kaynak_tip": "TEXT DEFAULT 'liker'",
    "sinyal_gucu": "REAL DEFAULT 1.0",
}


def yedek_al(db_yolu: Path | None = None) -> Path | None:
    """SQLite veritabanının tutarlı bir kopyasını alır; dosya yoksa ``None`` döner."""

    kaynak = Path(db_yolu) if db_yolu is not None else profil.db_yolu()
    if not kaynak.exists() or kaynak.stat().st_size == 0:
        return None
    damga = datetime.now(UTC).strftime("%Y%m%d_%H%M%S_%f")
    hedef = kaynak.with_name(f"{kaynak.name}.bak_{damga}")
    try:
        src = sqlite3.connect(kaynak)
        dst = sqlite3.connect(hedef)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
    except Exception:
        try:
            hedef.unlink()
        except OSError:
            pass
        raise
    return hedef


_SEMA_TABLOLARI = {
    "hedef_sayfalar",
    "likerler",
    "kullanicilar",
    "postlar",
    "tagged_postlar",
    "network",
    "segmentler",
    "api_kullanim",
    "vlm_cache",
    "log",
    "yorumcular",
}


def _schema_migrasyonu_gerekli(yol: Path) -> bool:
    """Mevcut DB'de eklenecek tablo/kolon var mı önceden kontrol eder (yazma yapmaz)."""

    if not yol.exists() or yol.stat().st_size == 0:
        return False
    try:
        conn = sqlite3.connect(yol, timeout=5)
    except sqlite3.Error:
        return False
    try:
        tablolar = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        if not tablolar:
            return False
        if not _SEMA_TABLOLARI.issubset(tablolar):
            return True
        mevcut = {
            row[1] for row in conn.execute("PRAGMA table_info(kullanicilar)").fetchall()
        }
        if not set(YENI_KULLANICI_KOLONLARI).issubset(mevcut):
            return True
        mevcut_liker = {
            row[1] for row in conn.execute("PRAGMA table_info(likerler)").fetchall()
        }
        if not set(YENI_LIKER_KOLONLARI).issubset(mevcut_liker):
            return True
        hedef_kolonlar = {
            row[1] for row in conn.execute("PRAGMA table_info(hedef_sayfalar)").fetchall()
        }
        if "gunluk_liker_limit" not in hedef_kolonlar:
            return True
    except sqlite3.Error:
        return False
    finally:
        conn.close()
    return False


def _sema_uygula(conn: sqlite3.Connection) -> None:
    """Şemayı ve eksik kolon migrasyonlarını verilen bağlantıya uygular."""

    conn.executescript(SEMA)
    mevcut = {
        row["name"] for row in conn.execute("PRAGMA table_info(kullanicilar)").fetchall()
    }
    for kolon, tip in YENI_KULLANICI_KOLONLARI.items():
        if kolon not in mevcut:
            conn.execute(f"ALTER TABLE kullanicilar ADD COLUMN {kolon} {tip}")

    mevcut_liker = {
        row["name"] for row in conn.execute("PRAGMA table_info(likerler)").fetchall()
    }
    for kolon, tip in YENI_LIKER_KOLONLARI.items():
        if kolon not in mevcut_liker:
            conn.execute(f"ALTER TABLE likerler ADD COLUMN {kolon} {tip}")

    hedef_kolonlar = {
        row["name"] for row in conn.execute("PRAGMA table_info(hedef_sayfalar)").fetchall()
    }
    if "gunluk_liker_limit" not in hedef_kolonlar:
        conn.execute(
            "ALTER TABLE hedef_sayfalar ADD COLUMN gunluk_liker_limit INTEGER DEFAULT 0"
        )


def kur(db_yolu: Path | None = None) -> None:
    """Şemayı idempotent olarak oluşturur ve eksik kolonları migre eder.

    ``db_yolu`` verilmezse aktif çalışma alanının DB'si kullanılır. Arşiv gibi
    kayıt defterinde olmayan DB'ler için hedef yol açıkça geçilebilir.
    """

    hedef = Path(db_yolu) if db_yolu is not None else profil.db_yolu()
    migrasyon_yedek: Path | None = None
    if _schema_migrasyonu_gerekli(hedef):
        migrasyon_yedek = yedek_al(hedef)

    if db_yolu is None:
        with _islem() as conn:
            _sema_uygula(conn)
    else:
        hedef.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(hedef, timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA busy_timeout=30000")
            with conn:
                _sema_uygula(conn)
                if migrasyon_yedek is not None:
                    conn.execute(
                        "INSERT INTO log(seviye, modul, mesaj) VALUES (?, ?, ?)",
                        ("INFO", "db", f"Şema migrasyonu öncesi yedek alındı: {migrasyon_yedek.name}"),
                    )
                conn.execute(
                    "INSERT INTO log(seviye, modul, mesaj) VALUES (?, ?, ?)",
                    ("INFO", "db", "Veritabanı şeması hazır."),
                )
        finally:
            conn.close()

    if db_yolu is None:
        if migrasyon_yedek is not None:
            log_yaz("INFO", "db", f"Şema migrasyonu öncesi yedek alındı: {migrasyon_yedek.name}")
        log_yaz("INFO", "db", "Veritabanı şeması hazır.")


def _dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def _liste(rows: Iterable[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(row) for row in rows]


def _temiz_username(username: str) -> str:
    return (username or "").strip().lstrip("@").lower()


def _json(deger: Any) -> str:
    if isinstance(deger, str):
        return deger
    return json.dumps(deger, ensure_ascii=False)


# ------------------------------ Hedef sayfalar ------------------------------


def hedef_ekle(
    username: str,
    post_sayisi: int = 5,
    gunluk_liker_limit: int = 0,
) -> None:
    """Hedef sayfa ekler veya günceller. `gunluk_liker_limit=0` varsayılan limiti kullanır."""

    kayitlar = [
        (
            _temiz_username(username),
            max(1, int(post_sayisi)),
            max(0, int(gunluk_liker_limit or 0)),
        )
    ]
    with _islem() as conn:
        conn.executemany(
            """
            INSERT INTO hedef_sayfalar(username, post_sayisi, gunluk_liker_limit, aktif)
            VALUES (?, ?, ?, 1)
            ON CONFLICT(username) DO UPDATE SET
                post_sayisi=excluded.post_sayisi,
                gunluk_liker_limit=excluded.gunluk_liker_limit,
                aktif=1
            """,
            kayitlar,
        )
    log_yaz("INFO", "hedef", f"Hedef sayfa eklendi: {kayitlar[0][0]}")


def hedef_gunluk_limit_ayarla(username: str, limit: int) -> None:
    """Hedef sayfanın günlük liker limitini günceller (0 = varsayılan)."""

    temiz = _temiz_username(username)
    with _islem() as conn:
        conn.execute(
            "UPDATE hedef_sayfalar SET gunluk_liker_limit=? WHERE username=?",
            (max(0, int(limit or 0)), temiz),
        )
    log_yaz("INFO", "hedef", f"{temiz}: günlük liker limiti {int(limit or 0)} olarak ayarlandı.")


def hedef_listele(aktif: bool | None = None) -> list[dict[str, Any]]:
    """Hedef sayfaları listeler."""

    sql = "SELECT * FROM hedef_sayfalar"
    params: list[Any] = []
    if aktif is not None:
        sql += " WHERE aktif=?"
        params.append(int(aktif))
    sql += " ORDER BY eklenme_ts DESC"
    with _islem() as conn:
        return _liste(conn.execute(sql, params).fetchall())


def hedef_sil(username: str) -> None:
    """Hedef sayfayı siler."""

    temiz = _temiz_username(username)
    with _islem() as conn:
        conn.executemany("DELETE FROM hedef_sayfalar WHERE username=?", [(temiz,)])
    log_yaz("INFO", "hedef", f"Hedef sayfa silindi: {temiz}")


def hedef_son_tarama(username: str) -> None:
    """Hedef sayfanın son tarama zamanını günceller."""

    with _islem() as conn:
        conn.executemany(
            "UPDATE hedef_sayfalar SET son_tarama_ts=? WHERE username=?",
            [(utc_simdi(), _temiz_username(username))],
        )


# ------------------------------ Likerler ------------------------------


def liker_ekle_toplu(kayitlar: list[tuple[str, str, str]]) -> int:
    """Likerleri toplu ve tekrara kapalı ekler."""

    temiz = [
        (_temiz_username(u), _temiz_username(kaynak_sayfa), str(kaynak_post))
        for u, kaynak_sayfa, kaynak_post in kayitlar
        if _temiz_username(u) and kaynak_post
    ]
    if not temiz:
        return 0
    with _islem() as conn:
        onceki = conn.total_changes
        conn.executemany(
            """
            INSERT OR IGNORE INTO likerler(username, kaynak_sayfa, kaynak_post)
            VALUES (?, ?, ?)
            """,
            temiz,
        )
        return conn.total_changes - onceki


def liker_sayisi() -> int:
    """Toplam benzersiz liker sayısını döner."""

    with _islem() as conn:
        return int(conn.execute("SELECT COUNT(*) FROM likerler").fetchone()[0])


def liker_gunluk_sayisi(sayfa: str | None = None) -> int:
    """Bugün toplanan liker sayısını döner (UTC). `sayfa` verilirse sadece o kaynak sayfa."""

    sql = "SELECT COUNT(*) FROM likerler WHERE date(cekilme_ts)=date('now')"
    params: list[Any] = []
    if sayfa:
        sql += " AND kaynak_sayfa=?"
        params.append(_temiz_username(sayfa))
    with _islem() as conn:
        return int(conn.execute(sql, params).fetchone()[0])


def liker_gunluk_sayilari() -> dict[str, int]:
    """Bugün kaynak sayfa bazında toplanan liker sayılarını döner (UTC)."""

    with _islem() as conn:
        rows = conn.execute(
            """
            SELECT kaynak_sayfa, COUNT(*) AS sayi
            FROM likerler
            WHERE date(cekilme_ts)=date('now')
            GROUP BY kaynak_sayfa
            """
        ).fetchall()
    return {str(row["kaynak_sayfa"]): int(row["sayi"]) for row in rows}


def siniflandirilmamis_likerler(limit: int | None = None) -> list[str]:
    """VLM temel analizi yapılmamış liker username'lerini döner."""

    sql = """
        SELECT DISTINCT l.username
        FROM likerler l
        LEFT JOIN kullanicilar k ON k.username=l.username
        WHERE k.username IS NULL OR k.vlm_ts IS NULL
        ORDER BY l.username
    """
    params: list[Any] = []
    if limit is not None:
        sql += " LIMIT ?"
        params.append(int(limit))
    with _islem() as conn:
        return [row["username"] for row in conn.execute(sql, params).fetchall()]


# ------------------------------ Kullanıcılar ------------------------------


def kullanici_upsert(veri: dict[str, Any]) -> None:
    """Kullanıcı meta + analiz alanlarını ekler/günceller."""

    temiz = {k: v for k, v in veri.items() if k in KULLANICI_KOLONLARI}
    if not temiz.get("username"):
        raise ValueError("username zorunludur.")
    temiz["username"] = _temiz_username(str(temiz["username"]))
    temiz["guncelleme_ts"] = temiz.get("guncelleme_ts") or utc_simdi()

    kolonlar = list(temiz.keys())
    placeholders = ",".join("?" for _ in kolonlar)
    kolon_sql = ",".join(kolonlar)
    guncellenecek = [k for k in kolonlar if k != "username"]
    if guncellenecek:
        update_sql = ",".join(f"{k}=excluded.{k}" for k in guncellenecek)
        catisma = f"ON CONFLICT(username) DO UPDATE SET {update_sql}"
    else:
        catisma = "ON CONFLICT(username) DO NOTHING"

    sql = f"INSERT INTO kullanicilar({kolon_sql}) VALUES ({placeholders}) {catisma}"
    satirlar = [tuple(temiz[k] for k in kolonlar)]
    with _islem() as conn:
        conn.executemany(sql, satirlar)


def kullanici_al(username: str) -> dict[str, Any] | None:
    """Username ile kullanıcı döner."""

    with _islem() as conn:
        return _dict(
            conn.execute(
                "SELECT * FROM kullanicilar WHERE username=?", (_temiz_username(username),)
            ).fetchone()
        )


def kullanici_listele(filtre: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Kullanıcıları basit eşitlik filtreleriyle listeler."""

    filtre = filtre or {}
    where: list[str] = []
    params: list[Any] = []
    for key, value in filtre.items():
        if key not in KULLANICI_KOLONLARI or value is None:
            continue
        if key == "username":
            value = _temiz_username(str(value))
        where.append(f"{key}=?")
        params.append(value)
    sql = "SELECT * FROM kullanicilar"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY toplanma_ts DESC, username ASC"
    with _islem() as conn:
        return _liste(conn.execute(sql, params).fetchall())


def kullanici_guncelle_alan(username: str, alan: str, deger: Any) -> None:
    """Tek bir kullanıcı alanını günceller."""

    if alan not in KULLANICI_KOLONLARI or alan == "username":
        raise ValueError(f"Geçersiz kullanıcı alanı: {alan}")
    with _islem() as conn:
        conn.executemany(
            f"UPDATE kullanicilar SET {alan}=?, guncelleme_ts=? WHERE username=?",
            [(deger, utc_simdi(), _temiz_username(username))],
        )


def follow_durum_guncelle(username: str, durum: str, takip_atilma_ts: str | None = None) -> None:
    """Takip durumu ve zaman alanlarını atomik olarak günceller."""

    izinli = {"yok", "beklemede", "kabul", "ret"}
    if durum not in izinli:
        raise ValueError(f"Geçersiz takip durumu: {durum}")
    with _islem() as conn:
        conn.executemany(
            """
            UPDATE kullanicilar
            SET follow_status=?, durum_guncelleme_ts=?, guncelleme_ts=?,
                takip_atilma_ts=COALESCE(?, takip_atilma_ts)
            WHERE username=?
            """,
            [
                (
                    durum,
                    utc_simdi(),
                    utc_simdi(),
                    takip_atilma_ts,
                    _temiz_username(username),
                )
            ],
        )


# ------------------------------ Postlar ------------------------------


def post_ekle_toplu(kayitlar: list[dict[str, Any]]) -> int:
    """Postları toplu ekler."""

    temiz: list[tuple[Any, ...]] = []
    kolonlar = [
        "username",
        "image_url",
        "image_hash",
        "caption",
        "hashtags",
        "location",
        "like_count",
        "comment_count",
        "taken_at",
        "cekilme_ts",
    ]
    for kayit in kayitlar:
        if not kayit.get("username"):
            continue
        satir = dict(kayit)
        satir["username"] = _temiz_username(str(satir["username"]))
        satir["cekilme_ts"] = satir.get("cekilme_ts") or utc_simdi()
        if isinstance(satir.get("hashtags"), list):
            satir["hashtags"] = json.dumps(satir["hashtags"], ensure_ascii=False)
        if isinstance(satir.get("taken_at"), datetime):
            satir["taken_at"] = satir["taken_at"].astimezone(timezone.utc).isoformat()
        temiz.append(tuple(satir.get(k) for k in kolonlar))

    if not temiz:
        return 0
    sql = f"INSERT INTO postlar({','.join(kolonlar)}) VALUES ({','.join('?' for _ in kolonlar)})"
    with _islem() as conn:
        conn.executemany(sql, temiz)
    return len(temiz)


def son_postlar(username: str, limit: int = 12) -> list[dict[str, Any]]:
    """Kullanıcının son postlarını döner."""

    with _islem() as conn:
        return _liste(
            conn.execute(
                """
                SELECT * FROM postlar
                WHERE username=?
                ORDER BY COALESCE(taken_at, cekilme_ts) DESC, id DESC
                LIMIT ?
                """,
                (_temiz_username(username), int(limit)),
            ).fetchall()
        )


def tum_postlar(username: str, limit: int = 1000) -> list[dict[str, Any]]:
    """Cross-signal için kullanıcının postlarını döner."""

    with _islem() as conn:
        return _liste(
            conn.execute(
                "SELECT * FROM postlar WHERE username=? ORDER BY taken_at ASC LIMIT ?",
                (_temiz_username(username), int(limit)),
            ).fetchall()
        )


def postlar_kullanici_temizle(username: str) -> None:
    """Yeniden toplama için kullanıcının eski postlarını siler."""

    with _islem() as conn:
        conn.executemany("DELETE FROM postlar WHERE username=?", [(_temiz_username(username),)])


def tagged_post_ekle_toplu(kayitlar: list[dict[str, Any]]) -> int:
    """Etiketli postları toplu ekler."""

    if not kayitlar:
        return 0
    kolonlar = ["username", "tagger_username", "image_url", "caption", "taken_at"]
    satirlar = [tuple(k.get(c) for c in kolonlar) for k in kayitlar if k.get("username")]
    if not satirlar:
        return 0
    with _islem() as conn:
        conn.executemany(
            f"INSERT INTO tagged_postlar({','.join(kolonlar)}) VALUES ({','.join('?' for _ in kolonlar)})",
            satirlar,
        )
    return len(satirlar)


# ------------------------------ Network ------------------------------


def network_ekle_toplu(kayitlar: list[tuple[str, str, str]]) -> int:
    """Network kayıtlarını `(username, follows_username, tur)` biçiminde toplu ekler."""

    temiz = [
        (_temiz_username(u), _temiz_username(f), tur)
        for u, f, tur in kayitlar
        if _temiz_username(u) and _temiz_username(f) and tur in {"following", "follower"}
    ]
    if not temiz:
        return 0
    with _islem() as conn:
        conn.executemany(
            "INSERT OR IGNORE INTO network(username, follows_username, tur) VALUES (?, ?, ?)",
            temiz,
        )
    return len(temiz)


def network_listele(username: str | None = None, tur: str | None = None) -> list[dict[str, Any]]:
    """Network kayıtlarını listeler."""

    where: list[str] = []
    params: list[Any] = []
    if username:
        where.append("username=?")
        params.append(_temiz_username(username))
    if tur:
        where.append("tur=?")
        params.append(tur)
    sql = "SELECT * FROM network"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY follows_username ASC"
    with _islem() as conn:
        return _liste(conn.execute(sql, params).fetchall())


def network_kullanici_temizle(username: str, tur: str | None = None) -> None:
    """Yeniden toplama için eski network kayıtlarını temizler."""

    with _islem() as conn:
        if tur:
            conn.executemany(
                "DELETE FROM network WHERE username=? AND tur=?",
                [(_temiz_username(username), tur)],
            )
        else:
            conn.executemany("DELETE FROM network WHERE username=?", [(_temiz_username(username),)])


# ------------------------------ Ağ analizi ------------------------------


def network_degistir(username: str, tur: str, uyeler: list[str]) -> int:
    """Bir yönün (follower/following) ağ kayıtlarını atomik olarak yeniler."""

    if tur not in {"follower", "following"}:
        raise ValueError(f"Geçersiz ağ türü: {tur}")
    temiz = list(dict.fromkeys(_temiz_username(u) for u in uyeler if _temiz_username(u)))
    with _islem() as conn:
        conn.execute(
            "DELETE FROM network WHERE username=? AND tur=?",
            (_temiz_username(username), tur),
        )
        if temiz:
            conn.executemany(
                "INSERT OR IGNORE INTO network(username, follows_username, tur) VALUES (?, ?, ?)",
                [(_temiz_username(username), u, tur) for u in temiz],
            )
    return len(temiz)


def ag_uyeleri_kaydet(uyeler: list[dict[str, Any]]) -> int:
    """Ağ üyelerinin temel profil bilgilerini toplu ekler; mevcut alanları ezmez."""

    satirlar: list[tuple[Any, ...]] = []
    for uye in uyeler:
        username = _temiz_username(str(uye.get("username") or ""))
        if not username:
            continue
        satirlar.append(
            (
                username,
                str(uye.get("full_name") or ""),
                str(uye.get("pp_url") or ""),
                int(bool(uye.get("is_private"))),
                int(bool(uye.get("is_verified"))),
                str(uye.get("ig_pk") or ""),
            )
        )
    if not satirlar:
        return 0
    with _islem() as conn:
        conn.executemany(
            """
            INSERT INTO kullanicilar(
                username, full_name, pp_url, is_private, is_verified, ig_pk, toplanma_ts
            ) VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(username) DO UPDATE SET
                full_name=COALESCE(NULLIF(excluded.full_name, ''), kullanicilar.full_name),
                pp_url=COALESCE(NULLIF(excluded.pp_url, ''), kullanicilar.pp_url),
                is_private=MAX(COALESCE(kullanicilar.is_private, 0), excluded.is_private),
                is_verified=MAX(COALESCE(kullanicilar.is_verified, 0), excluded.is_verified),
                ig_pk=COALESCE(NULLIF(excluded.ig_pk, ''), kullanicilar.ig_pk)
            """,
            satirlar,
        )
    return len(satirlar)


def ag_uyeler(username: str) -> list[dict[str, Any]]:
    """Bir hesabın takipçi/takip ağındaki üyeleri, profil bilgileriyle döner."""

    with _islem() as conn:
        return _liste(
            conn.execute(
                """
                SELECT
                    u.username,
                    u.takipci,
                    u.takip_edilen,
                    k.full_name,
                    k.bio,
                    k.pp_url,
                    k.is_private,
                    k.is_verified,
                    k.ig_pk,
                    k.is_business,
                    k.follower_count,
                    k.following_count,
                    k.external_url,
                    k.sehir,
                    k.okul,
                    k.is_,
                    k.yas,
                    k.vlm_cinsiyet,
                    k.vlm_yas_araligi,
                    k.vlm_ilgi_alanlari,
                    k.bio_varliklar,
                    k.hesap_tipi,
                    k.follow_status,
                    k.toplanma_ts,
                    k.guncelleme_ts,
                    k.vlm_ts
                FROM (
                    SELECT
                        follows_username AS username,
                        MAX(CASE WHEN tur='follower' THEN 1 ELSE 0 END) AS takipci,
                        MAX(CASE WHEN tur='following' THEN 1 ELSE 0 END) AS takip_edilen
                    FROM network
                    WHERE username=?
                    GROUP BY follows_username
                ) u
                LEFT JOIN kullanicilar k ON k.username=u.username
                ORDER BY COALESCE(k.follower_count, 0) DESC, u.username ASC
                """,
                (_temiz_username(username),),
            ).fetchall()
        )


def ag_bekleyen_profiller(username: str, limit: int | None = None) -> list[str]:
    """Biyografisi henüz çekilmemiş veya ayrıştırılmamış ağ üyelerini döner."""

    sql = """
        SELECT u.username
        FROM (
            SELECT DISTINCT follows_username AS username
            FROM network
            WHERE username=?
        ) u
        LEFT JOIN kullanicilar k ON k.username=u.username
        WHERE k.username IS NULL
           OR k.bio_varliklar IS NULL
           OR TRIM(k.bio_varliklar)=''
        ORDER BY COALESCE(k.follower_count, 0) DESC, u.username ASC
    """
    params: list[Any] = [_temiz_username(username)]
    if limit is not None:
        sql += " LIMIT ?"
        params.append(int(limit))
    with _islem() as conn:
        return [row["username"] for row in conn.execute(sql, params).fetchall()]


def ag_hedefleri() -> list[dict[str, Any]]:
    """Daha önce ağı çekilmiş hesapları ve üye sayılarını döner."""

    with _islem() as conn:
        return _liste(
            conn.execute(
                """
                SELECT
                    username,
                    COUNT(DISTINCT follows_username) AS uye_sayisi,
                    MAX(cekilme_ts) AS son_ts
                FROM network
                GROUP BY username
                ORDER BY son_ts DESC
                """
            ).fetchall()
        )


def ag_liker_kesisimi(username: str) -> list[dict[str, Any]]:
    """Ağ üyelerinden daha önce liker olarak toplananları döner."""

    with _islem() as conn:
        return _liste(
            conn.execute(
                """
                SELECT
                    l.username,
                    COUNT(DISTINCT l.kaynak_sayfa) AS sayfa_sayisi,
                    COUNT(*) AS kayit_sayisi
                FROM (SELECT DISTINCT follows_username FROM network WHERE username=?) n
                JOIN likerler l ON l.username=n.follows_username
                GROUP BY l.username
                ORDER BY sayfa_sayisi DESC, kayit_sayisi DESC
                """,
                (_temiz_username(username),),
            ).fetchall()
        )


def ag_bugun_zenginlestirilen() -> int:
    """Bugün ağ analizi için çekilen profil bio sayısını döner (UTC)."""

    with _islem() as conn:
        return int(
            conn.execute(
                "SELECT COUNT(*) FROM log WHERE modul='ag_profil' AND date(ts)=date('now')"
            ).fetchone()[0]
        )


# ------------------------------ API kullanımı ------------------------------


def api_kullanim_ekle(
    model: str,
    islem_tipi: str,
    username: str | None,
    input_tokens: int,
    output_tokens: int,
    tahmini: int = 0,
) -> None:
    """Her fal.ai çağrısının token kullanımını kaydeder."""

    global _GLOBAL_TOKEN_CACHE
    satirlar = [
        (
            model or "",
            islem_tipi or "temel",
            _temiz_username(username or ""),
            max(0, int(input_tokens or 0)),
            max(0, int(output_tokens or 0)),
            int(tahmini),
        )
    ]
    with _islem() as conn:
        conn.executemany(
            """
            INSERT INTO api_kullanim(
                model, islem_tipi, username, input_tokens, output_tokens, tahmini
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            satirlar,
        )
    with _GLOBAL_TOKEN_KILIT:
        _GLOBAL_TOKEN_CACHE = None


def bugun_token_toplam() -> int:
    """Aktif profilin bugünkü toplam input token kullanımını döner (UTC)."""

    with _islem() as conn:
        return int(
            conn.execute(
                """
                SELECT COALESCE(SUM(input_tokens), 0)
                FROM api_kullanim
                WHERE date(ts)=date('now')
                """
            ).fetchone()[0]
        )


_GLOBAL_TOKEN_CACHE: tuple[float, int] | None = None
_GLOBAL_TOKEN_KILIT = threading.Lock()


def bugun_token_toplam_global(ttl: float = 5.0) -> int:
    """Tüm profillerin bugünkü input token toplamını döner.

    Günlük bütçe globaldir; profil başına ayrı limit uygulanmaz. Sonuç kısa
    süreliğine önbelleklenir, böylece her VLM çağrısında tüm veritabanları
    açılmaz.
    """

    global _GLOBAL_TOKEN_CACHE
    simdi = time.monotonic()
    with _GLOBAL_TOKEN_KILIT:
        if _GLOBAL_TOKEN_CACHE and simdi - _GLOBAL_TOKEN_CACHE[0] < ttl:
            return _GLOBAL_TOKEN_CACHE[1]

    toplam = 0
    for kayit in profil.profiller():
        try:
            yol = profil.dizin(str(kayit["id"])) / "app.db"
        except (ValueError, KeyError):
            continue
        if not yol.exists():
            continue
        try:
            conn = sqlite3.connect(f"file:{yol.as_posix()}?mode=ro", uri=True, timeout=5)
            try:
                toplam += int(
                    conn.execute(
                        """
                        SELECT COALESCE(SUM(input_tokens), 0)
                        FROM api_kullanim
                        WHERE date(ts)=date('now')
                        """
                    ).fetchone()[0]
                )
            finally:
                conn.close()
        except sqlite3.Error:
            continue

    with _GLOBAL_TOKEN_KILIT:
        _GLOBAL_TOKEN_CACHE = (simdi, toplam)
    return toplam


def profil_istatistik(profil_id: str) -> dict[str, int]:
    """Bir profilin veritabanından özet sayıları (salt okunur) döner."""

    try:
        yol = profil.dizin(profil_id) / "app.db"
    except ValueError:
        return {"kullanici": 0, "hedef": 0, "liker": 0, "bugun_token": 0}
    if not yol.exists():
        return {"kullanici": 0, "hedef": 0, "liker": 0, "bugun_token": 0}

    sonuc = {"kullanici": 0, "hedef": 0, "liker": 0, "bugun_token": 0}
    try:
        conn = sqlite3.connect(f"file:{yol.as_posix()}?mode=ro", uri=True, timeout=5)
        try:
            for anahtar, sorgu in (
                ("kullanici", "SELECT COUNT(*) FROM kullanicilar"),
                ("hedef", "SELECT COUNT(*) FROM hedef_sayfalar"),
                ("liker", "SELECT COUNT(*) FROM likerler"),
                (
                    "bugun_token",
                    "SELECT COALESCE(SUM(input_tokens), 0) FROM api_kullanim WHERE date(ts)=date('now')",
                ),
            ):
                try:
                    sonuc[anahtar] = int(conn.execute(sorgu).fetchone()[0])
                except sqlite3.Error:
                    pass
        finally:
            conn.close()
    except sqlite3.Error:
        pass
    return sonuc


def son_7_gun_kullanim() -> list[dict[str, Any]]:
    """Son 7 günün günlük API kullanımını döner."""

    with _islem() as conn:
        return _liste(
            conn.execute(
                """
                SELECT
                    date(ts) AS gun,
                    COALESCE(SUM(input_tokens), 0) AS input_tokens,
                    COALESCE(SUM(output_tokens), 0) AS output_tokens,
                    COUNT(*) AS cagri_sayisi
                FROM api_kullanim
                WHERE date(ts) >= date('now', '-6 days')
                GROUP BY date(ts)
                ORDER BY gun ASC
                """
            ).fetchall()
        )


def api_kullanim_detay() -> list[dict[str, Any]]:
    """API kullanım kayıtlarını döner."""

    with _islem() as conn:
        return _liste(conn.execute("SELECT * FROM api_kullanim ORDER BY ts DESC").fetchall())


def kullanicilar_cinsiyet_toplu(usernames: list[str]) -> dict[str, str | None]:
    """Verilen kullanıcıların `vlm_cinsiyet` değerlerini tek IN sorgusuyla döner."""

    temiz = list(dict.fromkeys(_temiz_username(u) for u in usernames if _temiz_username(u)))
    if not temiz:
        return {}
    sonuc: dict[str, str | None] = {}
    with _islem() as conn:
        for i in range(0, len(temiz), 900):
            parca = temiz[i : i + 900]
            placeholders = ",".join("?" for _ in parca)
            rows = conn.execute(
                f"SELECT username, vlm_cinsiyet FROM kullanicilar WHERE username IN ({placeholders})",
                parca,
            ).fetchall()
            for r in rows:
                sonuc[str(r["username"])] = r["vlm_cinsiyet"]
    return sonuc


def ortalama_token(islem_tipi: str, gun: int = 14) -> int | None:
    """Aktif alanın `api_kullanim` logundan son N günlük ortalama input token'ı döner."""

    pencere = max(1, int(gun))
    with _islem() as conn:
        row = conn.execute(
            """
            SELECT AVG(input_tokens) AS ort, COUNT(*) AS adet
            FROM api_kullanim
            WHERE islem_tipi=?
              AND input_tokens > 0
              AND datetime(ts) >= datetime('now', ?)
            """,
            (islem_tipi, f"-{pencere} days"),
        ).fetchone()
    if row is None or int(row["adet"] or 0) == 0 or row["ort"] is None:
        return None
    return int(round(float(row["ort"])))


def pass_oranlari() -> dict[str, float]:
    """Aktif alanda Pass 1 -> Pass 2 ve Pass 1 -> Pass 3 gözlenen geçiş oranlarını döner."""

    with _islem() as conn:
        row = conn.execute(
            """
            SELECT
                SUM(CASE WHEN pass1_ts IS NOT NULL AND pass1_ts != '' THEN 1 ELSE 0 END) AS p1,
                SUM(CASE WHEN pass2_ts IS NOT NULL AND pass2_ts != '' THEN 1 ELSE 0 END) AS p2,
                SUM(CASE WHEN pass3_ts IS NOT NULL AND pass3_ts != '' THEN 1 ELSE 0 END) AS p3
            FROM kullanicilar
            """
        ).fetchone()
    p1 = int((row["p1"] if row else 0) or 0)
    if p1 < 5:
        return {"pass2_oran": 0.40, "pass3_oran": 0.10}
    p2 = int((row["p2"] if row else 0) or 0)
    p3 = int((row["p3"] if row else 0) or 0)
    return {
        "pass2_oran": round(min(1.0, p2 / p1), 3),
        "pass3_oran": round(min(1.0, p3 / p1), 3),
    }


# ------------------------------ VLM cache ------------------------------


def vlm_cache_al(cache_key: str) -> dict[str, Any] | None:
    """24 saatlik VLM cache kaydını parsed JSON olarak döner."""

    with _islem() as conn:
        row = conn.execute(
            """
            SELECT * FROM vlm_cache
            WHERE cache_key=? AND datetime(ts) >= datetime('now', ?)
            """,
            (cache_key, f"-{VLM_CACHE_SAAT} hours"),
        ).fetchone()
    if row is None:
        return None
    try:
        sonuc = json.loads(row["sonuc_json"] or "{}")
    except json.JSONDecodeError:
        sonuc = {}
    return {"sonuc": sonuc, "sonuc_json": row["sonuc_json"], "ts": row["ts"], "username": row["username"]}


def vlm_cache_yaz(cache_key: str, username: str, sonuc_json: str | dict[str, Any]) -> None:
    """VLM cache kaydını yazar."""

    metin = _json(sonuc_json)
    with _islem() as conn:
        conn.executemany(
            """
            INSERT INTO vlm_cache(cache_key, username, sonuc_json, ts)
            VALUES (?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(cache_key) DO UPDATE SET
                username=excluded.username,
                sonuc_json=excluded.sonuc_json,
                ts=CURRENT_TIMESTAMP
            """,
            [(cache_key, _temiz_username(username), metin)],
        )


def vlm_cache_temizle() -> None:
    """Prompt/model değişikliğinde cache'i sıfırlar."""

    with _islem() as conn:
        conn.execute("DELETE FROM vlm_cache")


# ------------------------------ Segmentler ------------------------------


def segmentler_yaz(kayitlar: list[tuple[str, str, float]]) -> None:
    """Segment skorlarını toplu yazar."""

    if not kayitlar:
        return
    with _islem() as conn:
        conn.executemany(
            """
            INSERT INTO segmentler(username, segment, skor)
            VALUES (?, ?, ?)
            ON CONFLICT(username, segment) DO UPDATE SET skor=excluded.skor
            """,
            kayitlar,
        )


def segmentler_temizle() -> None:
    """Eski segment kayıtlarını siler."""

    with _islem() as conn:
        conn.execute("DELETE FROM segmentler")


def segmentler_listele() -> list[dict[str, Any]]:
    """Segment kayıtlarını döner."""

    with _islem() as conn:
        return _liste(conn.execute("SELECT * FROM segmentler ORDER BY segment, skor DESC").fetchall())


# ------------------------------ Log ------------------------------


def log_yaz(seviye: str, modul: str, mesaj: str) -> None:
    """Türkçe log kaydı yazar."""

    try:
        with _islem() as conn:
            conn.executemany(
                "INSERT INTO log(seviye, modul, mesaj) VALUES (?, ?, ?)",
                [(seviye or "INFO", modul or "genel", str(mesaj))],
            )
    except sqlite3.Error as exc:  # log hatası pipeline'ı durdurmaz
        print(f"Log yazılamadı: {exc}")


def log_son(n: int = 50) -> list[dict[str, Any]]:
    """Son N log kaydını döner."""

    with _islem() as conn:
        return _liste(
            conn.execute("SELECT * FROM log ORDER BY id DESC LIMIT ?", (int(n),)).fetchall()
        )


def _log_kullanici_idleri(conn: sqlite3.Connection, username: str) -> list[int]:
    """Log mesajında kullanıcı adı geçen kayıtların id listesi (kelime sınırlı)."""

    desen = re.compile(r"(?:^|[^a-z0-9_.])" + re.escape(username) + r"(?:[^a-z0-9_.]|$)")
    ids: list[int] = []
    try:
        satirlar = conn.execute("SELECT id, mesaj FROM log").fetchall()
    except sqlite3.Error:
        return []
    for satir in satirlar:
        try:
            mesaj = str(satir["mesaj"] or "").lower()
        except (KeyError, IndexError, TypeError):
            continue
        if desen.search(mesaj):
            try:
                ids.append(int(satir["id"]))
            except (KeyError, IndexError, TypeError, ValueError):
                continue
    return ids


def _tek_db_kisi_sil(yol: Path, username: str) -> dict[str, int]:
    """Tek DB dosyasında kullanıcıya ait tüm satırları ve önbellek dosyalarını siler."""

    sayim: dict[str, int] = {
        "kullanicilar": 0,
        "postlar": 0,
        "tagged_postlar": 0,
        "network": 0,
        "likerler": 0,
        "yorumcular": 0,
        "segmentler": 0,
        "hedef_sayfalar": 0,
        "vlm_cache": 0,
        "api_kullanim": 0,
        "log": 0,
        "dosya": 0,
    }
    conn = sqlite3.connect(yol, timeout=30)
    conn.row_factory = sqlite3.Row
    pp_hash = ""
    image_hashler: list[str] = []
    try:
        conn.execute("PRAGMA busy_timeout=30000")
        with conn:
            try:
                row = conn.execute(
                    "SELECT pp_hash FROM kullanicilar WHERE username=?", (username,)
                ).fetchone()
                pp_hash = str((row["pp_hash"] if row else "") or "")
            except sqlite3.Error:
                pp_hash = ""
            try:
                image_hashler = [
                    str(r["image_hash"] or "")
                    for r in conn.execute(
                        "SELECT image_hash FROM postlar WHERE username=?", (username,)
                    ).fetchall()
                    if r["image_hash"]
                ]
            except sqlite3.Error:
                image_hashler = []
            sorgular: list[tuple[str, tuple[Any, ...]]] = [
                ("DELETE FROM kullanicilar WHERE username=?", (username,)),
                ("DELETE FROM postlar WHERE username=?", (username,)),
                (
                    "DELETE FROM tagged_postlar WHERE username=? OR tagger_username=?",
                    (username, username),
                ),
                (
                    "DELETE FROM network WHERE username=? OR follows_username=?",
                    (username, username),
                ),
                ("DELETE FROM likerler WHERE username=?", (username,)),
                ("DELETE FROM yorumcular WHERE username=?", (username,)),
                ("DELETE FROM segmentler WHERE username=?", (username,)),
                ("DELETE FROM hedef_sayfalar WHERE username=?", (username,)),
                ("DELETE FROM vlm_cache WHERE username=?", (username,)),
                ("DELETE FROM api_kullanim WHERE username=?", (username,)),
            ]
            for sql, params in sorgular:
                try:
                    cur = conn.execute(sql, params)
                    anahtar = sql.split()[2]
                    if anahtar in sayim:
                        sayim[anahtar] += max(0, cur.rowcount or 0)
                except sqlite3.Error:
                    continue
            log_ids = _log_kullanici_idleri(conn, username)
            for i in range(0, len(log_ids), 500):
                parca = log_ids[i : i + 500]
                try:
                    cur = conn.execute(
                        f"DELETE FROM log WHERE id IN ({','.join('?' for _ in parca)})",
                        parca,
                    )
                    sayim["log"] += max(0, cur.rowcount or 0)
                except sqlite3.Error:
                    continue
            silinecek_pp = ""
            if pp_hash and pp_hash != "foto_yok":
                try:
                    kalan = conn.execute(
                        "SELECT COUNT(*) FROM kullanicilar WHERE pp_hash=?", (pp_hash,)
                    ).fetchone()[0]
                    if int(kalan or 0) == 0:
                        silinecek_pp = pp_hash
                except sqlite3.Error:
                    silinecek_pp = ""
            silinecek_post: list[str] = []
            for h in dict.fromkeys(image_hashler):
                try:
                    kalan = conn.execute(
                        "SELECT COUNT(*) FROM postlar WHERE image_hash=?", (h,)
                    ).fetchone()[0]
                    if int(kalan or 0) == 0:
                        silinecek_post.append(h)
                except sqlite3.Error:
                    continue
    finally:
        conn.close()
    kok = yol.parent
    if silinecek_pp:
        hedef = kok / "pp_cache" / f"{silinecek_pp}.jpg"
        try:
            if hedef.exists():
                hedef.unlink()
                sayim["dosya"] += 1
        except OSError:
            pass
    for h in silinecek_post:
        hedef = kok / "post_cache" / f"{h}.jpg"
        try:
            if hedef.exists():
                hedef.unlink()
                sayim["dosya"] += 1
        except OSError:
            pass
    return sayim


def _hedef_db_yollari(tum_alanlar: bool) -> list[Path]:
    if tum_alanlar:
        yollar = [p for p in profil.veritabani_yollari() if p.exists()]
    else:
        yol = profil.db_yolu()
        yollar = [yol] if yol.exists() else []
    gorulen: set[Path] = set()
    tekil: list[Path] = []
    for yol in yollar:
        try:
            cozum = yol.resolve()
        except OSError:
            continue
        if cozum in gorulen:
            continue
        gorulen.add(cozum)
        tekil.append(yol)
    return tekil


def kisi_disa_aktar(username: str) -> dict[str, Any]:
    """Aktif çalışma alanından tek kullanıcıya ait veriyi JSON-uyumlu sözlükle döner."""

    temiz = _temiz_username(username)
    if not temiz:
        raise ValueError("username zorunludur.")
    with _islem() as conn:
        kullanici = _dict(
            conn.execute("SELECT * FROM kullanicilar WHERE username=?", (temiz,)).fetchone()
        )
        postlar = _liste(
            conn.execute("SELECT * FROM postlar WHERE username=?", (temiz,)).fetchall()
        )
        try:
            tagged = _liste(
                conn.execute(
                    "SELECT * FROM tagged_postlar WHERE username=? OR tagger_username=?",
                    (temiz, temiz),
                ).fetchall()
            )
        except sqlite3.Error:
            tagged = []
        try:
            ag = _liste(
                conn.execute(
                    "SELECT * FROM network WHERE username=? OR follows_username=?",
                    (temiz, temiz),
                ).fetchall()
            )
        except sqlite3.Error:
            ag = []
        try:
            liker = _liste(
                conn.execute("SELECT * FROM likerler WHERE username=?", (temiz,)).fetchall()
            )
        except sqlite3.Error:
            liker = []
        try:
            yorum = _liste(
                conn.execute("SELECT * FROM yorumcular WHERE username=?", (temiz,)).fetchall()
            )
        except sqlite3.Error:
            yorum = []
        try:
            segment = _liste(
                conn.execute("SELECT * FROM segmentler WHERE username=?", (temiz,)).fetchall()
            )
        except sqlite3.Error:
            segment = []
        try:
            onbellek = _liste(
                conn.execute("SELECT * FROM vlm_cache WHERE username=?", (temiz,)).fetchall()
            )
        except sqlite3.Error:
            onbellek = []
    return {
        "username": temiz,
        "bulundu": kullanici is not None,
        "kullanici": kullanici or {},
        "postlar": postlar,
        "tagged_postlar": tagged,
        "network": ag,
        "likerler": liker,
        "yorumcular": yorum,
        "segmentler": segment,
        "vlm_cache": onbellek,
        "dis_aktarim_ts": utc_simdi(),
    }


def kisi_sil(username: str, tum_alanlar: bool = True) -> dict[str, Any]:
    """Kullanıcıyı DB satırlarından ve önbellek görsellerinden siler (KVKK silme).

    `tum_alanlar=True` ise kayıtlı tüm çalışma alanları + `_arsiv` taranır;
    arşivleme veriyi silmez, bu fonksiyon kalıcı siler. Yedek alınmaz; önce
    `kisi_disa_aktar` ile JSON alın.
    """

    temiz = _temiz_username(username)
    if not temiz:
        raise ValueError("username zorunludur.")
    toplam: dict[str, int] = {
        "kullanicilar": 0,
        "postlar": 0,
        "tagged_postlar": 0,
        "network": 0,
        "likerler": 0,
        "yorumcular": 0,
        "segmentler": 0,
        "hedef_sayfalar": 0,
        "vlm_cache": 0,
        "api_kullanim": 0,
        "log": 0,
        "dosya": 0,
    }
    db_sayisi = 0
    for yol in _hedef_db_yollari(tum_alanlar):
        try:
            sonuc = _tek_db_kisi_sil(yol, temiz)
        except (sqlite3.Error, OSError):
            continue
        db_sayisi += 1
        for k, v in sonuc.items():
            toplam[k] = toplam.get(k, 0) + int(v or 0)
    log_yaz("INFO", "kvkk", f"Kişi silindi: {temiz} ({db_sayisi} DB tarandı)")
    return {"username": temiz, "db": db_sayisi, "satir": toplam}


def eski_kayitlari_sil(gun: int | None = None) -> dict[str, Any]:
    """`gun` günden eski kullanıcı kayıtlarını ve önbellek dosyalarını temizler.

    `gun=None` ise `config.SAKLAMA_GUN` kullanılır; `0` sınırsız demektir ve
    hiçbir şey silinmez. Arşiv DB'leri de dahildir.
    """

    limit = int(SAKLAMA_GUN if gun is None else gun)
    if limit <= 0:
        return {"gun": limit, "db": 0, "kullanici": 0, "satir": {}, "dosya": 0}
    esik = datetime.now(timezone.utc) - timedelta(days=limit)
    esik_iso = esik.isoformat()
    esik_ts = esik.timestamp()
    toplam_satir: dict[str, int] = {}
    toplam_dosya = 0
    eski_kullanici = 0
    db_sayisi = 0
    for yol in _hedef_db_yollari(True):
        try:
            conn = sqlite3.connect(yol, timeout=30)
            conn.row_factory = sqlite3.Row
        except sqlite3.Error:
            continue
        try:
            try:
                adaylar = [
                    str(r["username"])
                    for r in conn.execute(
                        """
                        SELECT username FROM kullanicilar
                        WHERE COALESCE(guncelleme_ts, toplanma_ts, '') != ''
                          AND COALESCE(guncelleme_ts, toplanma_ts) < ?
                        """
                    , (esik_iso,)).fetchall()
                ]
            except sqlite3.Error:
                adaylar = []
            for aday in adaylar:
                try:
                    sonuc = _tek_db_kisi_sil(yol, aday)
                except (sqlite3.Error, OSError):
                    continue
                eski_kullanici += 1
                for k, v in sonuc.items():
                    if k == "dosya":
                        toplam_dosya += int(v or 0)
                    else:
                        toplam_satir[k] = toplam_satir.get(k, 0) + int(v or 0)
            with conn:
                for tablo in ("log", "api_kullanim", "vlm_cache"):
                    try:
                        cur = conn.execute(f"DELETE FROM {tablo} WHERE ts < ?", (esik_iso,))
                        toplam_satir[tablo] = toplam_satir.get(tablo, 0) + max(0, cur.rowcount or 0)
                    except sqlite3.Error:
                        continue
        finally:
            conn.close()
        for klasor in ("pp_cache", "post_cache"):
            dizin = yol.parent / klasor
            if not dizin.is_dir():
                continue
            try:
                for dosya in dizin.glob("*.jpg"):
                    try:
                        if dosya.stat().st_mtime < esik_ts:
                            dosya.unlink()
                            toplam_dosya += 1
                    except OSError:
                        continue
            except OSError:
                continue
        db_sayisi += 1
    log_yaz("INFO", "saklama", f"Eski kayıt temizliği: {eski_kullanici} kullanıcı ({limit} gün)")
    return {"gun": limit, "db": db_sayisi, "kullanici": eski_kullanici, "satir": toplam_satir, "dosya": toplam_dosya}


def db_yolu() -> Path:
    """Aktif profilin veritabanı yolunu döner."""

    return profil.db_yolu()


# ------------------------------ v2 Zeka Katmanı Yardımcıları ------------------------------


def yorumcu_ekle_toplu(kayitlar: list[tuple[str, str, str, str]]) -> int:
    """`(username, post_id, kaynak_sayfa, yorum_metni)` kayıtlarını tekrara kapalı ekler."""

    temiz = [
        (_temiz_username(u), str(pid), _temiz_username(sayfa), (yorum or "")[:500])
        for u, pid, sayfa, yorum in kayitlar
        if _temiz_username(u) and pid
    ]
    if not temiz:
        return 0
    with _islem() as conn:
        onceki = conn.total_changes
        conn.executemany(
            """
            INSERT OR IGNORE INTO yorumcular(username, post_id, kaynak_sayfa, yorum_metni)
            VALUES (?, ?, ?, ?)
            """,
            temiz,
        )
        return conn.total_changes - onceki


def liker_co_occurrence_guncelle() -> int:
    """`likerler` ve `yorumcular` üzerinden co_occurrence, kaynak_tip ve sinyal_gucu hesaplar."""

    with _islem() as conn:
        conn.execute(
            """
            UPDATE likerler
            SET co_occurrence = (
                SELECT COUNT(DISTINCT l2.kaynak_post)
                FROM likerler l2
                WHERE l2.username = likerler.username
            )
            """
        )
        yorumcular_set = {
            row["username"]
            for row in conn.execute("SELECT DISTINCT username FROM yorumcular").fetchall()
        }
        liker_rows = conn.execute("SELECT DISTINCT username, co_occurrence FROM likerler").fetchall()
        guncellemeler = []
        for row in liker_rows:
            uname = row["username"]
            co = int(row["co_occurrence"] or 1)
            carpan = 1.6 if co >= 3 else (1.3 if co == 2 else 1.0)
            hem_yorumcu = uname in yorumcular_set
            kaynak_tip = "her_ikisi" if hem_yorumcu else "liker"
            sinyal_gucu = round(carpan * (1.35 if hem_yorumcu else 1.0), 3)
            guncellemeler.append((kaynak_tip, sinyal_gucu, uname))
        if guncellemeler:
            conn.executemany(
                "UPDATE likerler SET kaynak_tip=?, sinyal_gucu=? WHERE username=?",
                guncellemeler,
            )
        return len(guncellemeler)


def liker_gunluk_benzersiz_sayisi(sayfa: str | None = None) -> int:
    """Bugün toplanan benzersiz liker kullanıcı sayısını döner (v2 rate-limit düzeltmesi)."""

    with _islem() as conn:
        if sayfa:
            return int(
                conn.execute(
                    "SELECT COUNT(DISTINCT username) FROM likerler WHERE date(cekilme_ts)=date('now') AND kaynak_sayfa=?",
                    (_temiz_username(sayfa),),
                ).fetchone()[0]
            )
        return int(
            conn.execute(
                "SELECT COUNT(DISTINCT username) FROM likerler WHERE date(cekilme_ts)=date('now')"
            ).fetchone()[0]
        )


# ------------------------------ Günlük toplama trendi ------------------------------

LIKER_BOYUT_SQL: dict[str, str] = {
    "cinsiyet": "COALESCE(NULLIF(k.vlm_cinsiyet, ''), 'belirsiz')",
    "sehir": "COALESCE(NULLIF(TRIM(k.sehir), ''), 'belirsiz')",
    "yas": "COALESCE(NULLIF(k.vlm_yas_araligi, ''), 'belirsiz')",
    "durum": "COALESCE(NULLIF(k.follow_status, ''), 'yok')",
    "kaynak": "COALESCE(NULLIF(l.kaynak_sayfa, ''), 'belirsiz')",
}


def _liker_filtre_sql(filtre: dict[str, Any] | None = None) -> tuple[str, list[Any]]:
    """Günlük trend sorguları için ortak WHERE koşulu üretir."""

    filtre = filtre or {}
    kosullar = ["1=1"]
    params: list[Any] = []

    if filtre.get("baslangic"):
        kosullar.append("date(l.cekilme_ts, 'localtime') >= ?")
        params.append(str(filtre["baslangic"]))
    if filtre.get("bitis"):
        kosullar.append("date(l.cekilme_ts, 'localtime') <= ?")
        params.append(str(filtre["bitis"]))

    esleme = {
        "sayfalar": "l.kaynak_sayfa",
        "sehirler": "COALESCE(NULLIF(TRIM(k.sehir), ''), 'belirsiz')",
        "cinsiyetler": "COALESCE(NULLIF(k.vlm_cinsiyet, ''), 'belirsiz')",
        "yaslar": "COALESCE(NULLIF(k.vlm_yas_araligi, ''), 'belirsiz')",
        "durumlar": "COALESCE(NULLIF(k.follow_status, ''), 'yok')",
    }
    for anahtar, ifade in esleme.items():
        degerler = [
            str(deger).strip()
            for deger in (filtre.get(anahtar) or [])
            if deger is not None and str(deger).strip()
        ]
        if degerler:
            kosullar.append(f"{ifade} IN ({','.join('?' for _ in degerler)})")
            params.extend(degerler)

    return " AND ".join(kosullar), params


def liker_tarih_araligi() -> tuple[str | None, str | None]:
    """Liker verisinin lokal tarih olarak ilk ve son gününü döner."""

    with _islem() as conn:
        row = conn.execute(
            """
            SELECT
                MIN(date(cekilme_ts, 'localtime')) AS ilk,
                MAX(date(cekilme_ts, 'localtime')) AS son
            FROM likerler
            """
        ).fetchone()
    return (row["ilk"], row["son"]) if row else (None, None)


def liker_trend_filtre_secenekleri() -> dict[str, list[str]]:
    """Günlük trend filtreleri için mevcut değerleri döner."""

    def _sirala(degerler: list[str]) -> list[str]:
        gorulen: set[str] = set()
        sonuc: list[str] = []
        for deger in degerler:
            if deger and deger not in gorulen:
                gorulen.add(deger)
                sonuc.append(deger)
        return sonuc

    with _islem() as conn:
        sayfalar = [
            row[0]
            for row in conn.execute(
                """
                SELECT DISTINCT kaynak_sayfa FROM likerler
                WHERE kaynak_sayfa IS NOT NULL AND TRIM(kaynak_sayfa) != ''
                ORDER BY kaynak_sayfa
                """
            ).fetchall()
        ]
        sehirler = [
            row[0]
            for row in conn.execute(
                """
                SELECT DISTINCT TRIM(sehir) FROM kullanicilar
                WHERE sehir IS NOT NULL AND TRIM(sehir) != ''
                ORDER BY 1
                """
            ).fetchall()
        ]
        cinsiyetler = [
            row[0]
            for row in conn.execute(
                """
                SELECT DISTINCT vlm_cinsiyet FROM kullanicilar
                WHERE vlm_cinsiyet IS NOT NULL AND TRIM(vlm_cinsiyet) != ''
                ORDER BY 1
                """
            ).fetchall()
        ]
        yaslar = [
            row[0]
            for row in conn.execute(
                """
                SELECT DISTINCT vlm_yas_araligi FROM kullanicilar
                WHERE vlm_yas_araligi IS NOT NULL AND TRIM(vlm_yas_araligi) != ''
                ORDER BY 1
                """
            ).fetchall()
        ]
        durumlar = [
            row[0]
            for row in conn.execute(
                """
                SELECT DISTINCT follow_status FROM kullanicilar
                WHERE follow_status IS NOT NULL AND TRIM(follow_status) != ''
                ORDER BY 1
                """
            ).fetchall()
        ]

    return {
        "sayfalar": _sirala(sayfalar),
        "sehirler": _sirala(sehirler + ["belirsiz"]),
        "cinsiyetler": _sirala(["kadin", "erkek", "belirsiz"] + cinsiyetler),
        "yaslar": _sirala(["18-24", "25-30", "31-40", "40+", "belirsiz"] + yaslar),
        "durumlar": _sirala(["yok", "beklemede", "kabul", "ret"] + durumlar),
    }


def liker_filtre_ozeti(filtre: dict[str, Any] | None = None) -> dict[str, int]:
    """Filtreye uyan toplam kayıt, benzersiz profil ve sınıflandırılan sayısını döner."""

    where, params = _liker_filtre_sql(filtre)
    with _islem() as conn:
        row = conn.execute(
            f"""
            SELECT
                COUNT(*) AS toplam,
                COUNT(DISTINCT l.username) AS benzersiz,
                COUNT(DISTINCT CASE
                    WHEN k.vlm_ts IS NOT NULL AND TRIM(k.vlm_ts) != '' THEN l.username
                END) AS siniflandirilan
            FROM likerler l
            LEFT JOIN kullanicilar k ON k.username = l.username
            WHERE {where}
            """,
            params,
        ).fetchone()
    return {
        "toplam": int(row["toplam"] or 0),
        "benzersiz": int(row["benzersiz"] or 0),
        "siniflandirilan": int(row["siniflandirilan"] or 0),
    }


def liker_gunluk_trend(filtre: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Günlük toplam/benzersiz liker ve cinsiyet kırılımını döner (lokal gün)."""

    where, params = _liker_filtre_sql(filtre)
    with _islem() as conn:
        return _liste(
            conn.execute(
                f"""
                SELECT
                    date(l.cekilme_ts, 'localtime') AS gun,
                    COUNT(*) AS toplam,
                    COUNT(DISTINCT l.username) AS benzersiz,
                    COUNT(DISTINCT CASE
                        WHEN COALESCE(NULLIF(k.vlm_cinsiyet, ''), 'belirsiz') = 'kadin'
                        THEN l.username
                    END) AS kadin,
                    COUNT(DISTINCT CASE
                        WHEN COALESCE(NULLIF(k.vlm_cinsiyet, ''), 'belirsiz') = 'erkek'
                        THEN l.username
                    END) AS erkek,
                    COUNT(DISTINCT CASE
                        WHEN COALESCE(NULLIF(k.vlm_cinsiyet, ''), 'belirsiz') = 'belirsiz'
                        THEN l.username
                    END) AS belirsiz_cinsiyet,
                    COUNT(DISTINCT CASE
                        WHEN k.vlm_ts IS NOT NULL AND TRIM(k.vlm_ts) != '' THEN l.username
                    END) AS siniflandirilan
                FROM likerler l
                LEFT JOIN kullanicilar k ON k.username = l.username
                WHERE {where}
                GROUP BY gun
                ORDER BY gun ASC
                """,
                params,
            ).fetchall()
        )


def liker_gunluk_yeni_profiller(filtre: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Filtrede ilk kez görülen profillerin günlük sayısını döner."""

    where, params = _liker_filtre_sql(filtre)
    with _islem() as conn:
        return _liste(
            conn.execute(
                f"""
                SELECT ilk_gun AS gun, COUNT(*) AS yeni_profil
                FROM (
                    SELECT l.username, MIN(date(l.cekilme_ts, 'localtime')) AS ilk_gun
                    FROM likerler l
                    LEFT JOIN kullanicilar k ON k.username = l.username
                    WHERE {where}
                    GROUP BY l.username
                )
                GROUP BY ilk_gun
                ORDER BY ilk_gun ASC
                """,
                params,
            ).fetchall()
        )


def liker_gunluk_kirilim(
    filtre: dict[str, Any] | None = None,
    boyut: str = "cinsiyet",
) -> list[dict[str, Any]]:
    """Günlük benzersiz profil sayısını seçilen boyuta göre kırar."""

    ifade = LIKER_BOYUT_SQL.get(boyut)
    if not ifade:
        raise ValueError(f"Geçersiz kırılım boyutu: {boyut}")
    where, params = _liker_filtre_sql(filtre)
    with _islem() as conn:
        return _liste(
            conn.execute(
                f"""
                SELECT
                    date(l.cekilme_ts, 'localtime') AS gun,
                    {ifade} AS kategori,
                    COUNT(*) AS toplam,
                    COUNT(DISTINCT l.username) AS benzersiz
                FROM likerler l
                LEFT JOIN kullanicilar k ON k.username = l.username
                WHERE {where}
                GROUP BY gun, kategori
                ORDER BY gun ASC, benzersiz DESC
                """,
                params,
            ).fetchall()
        )


def liker_kirilim_ozeti(
    filtre: dict[str, Any] | None = None,
    boyut: str = "cinsiyet",
) -> list[dict[str, Any]]:
    """Filtre aralığındaki toplam ve benzersiz profil sayısını boyuta göre döner."""

    ifade = LIKER_BOYUT_SQL.get(boyut)
    if not ifade:
        raise ValueError(f"Geçersiz kırılım boyutu: {boyut}")
    where, params = _liker_filtre_sql(filtre)
    with _islem() as conn:
        return _liste(
            conn.execute(
                f"""
                SELECT
                    {ifade} AS kategori,
                    COUNT(*) AS toplam,
                    COUNT(DISTINCT l.username) AS benzersiz
                FROM likerler l
                LEFT JOIN kullanicilar k ON k.username = l.username
                WHERE {where}
                GROUP BY kategori
                ORDER BY benzersiz DESC, kategori ASC
                """,
                params,
            ).fetchall()
        )


def liker_oncelikli_listele(limit: int = 200) -> list[dict[str, Any]]:
    """Co-occurrence ve sinyal gücüne göre sıralı liker özetini döner."""

    with _islem() as conn:
        return _liste(
            conn.execute(
                """
                SELECT
                    username,
                    MAX(co_occurrence) AS co_occurrence,
                    MAX(kaynak_tip) AS kaynak_tip,
                    MAX(sinyal_gucu) AS sinyal_gucu,
                    MAX(cekilme_ts) AS son_ts
                FROM likerler
                GROUP BY username
                ORDER BY sinyal_gucu DESC, co_occurrence DESC, son_ts DESC
                LIMIT ?
                """,
                (int(limit),),
            ).fetchall()
        )


_SINIFLANDIRILDI_SQL = (
    "((vlm_ts IS NOT NULL AND TRIM(vlm_ts) != '') "
    "OR (pass1_ts IS NOT NULL AND TRIM(pass1_ts) != ''))"
)
_ERKEN_CIKIS_SQL = (
    "(COALESCE(on_eleme, 0) = 1 "
    "OR COALESCE(siniflandirma_gerekcesi, '') LIKE 'Ön eleme%')"
)
_DEGERLENDIRILEN_SQL = (
    f"({_SINIFLANDIRILDI_SQL} AND NOT {_ERKEN_CIKIS_SQL} "
    "AND COALESCE(hesap_tipi, '') != 'bos_profil')"
)


def sinyal_sayaclari() -> dict[str, int]:
    """Sinyal sağlığı sayaçlarını tek SQL sorgusuyla döner.

    `celiskili_sayisi` ve `degerlendirilen`; erken çıkış (ön eleme) ve
    `bos_profil` kayıtlarını hariç tutar. `bot_sayisi` boş profilleri saymaz.
    """

    with _islem() as conn:
        row = conn.execute(
            f"""
            SELECT
                COUNT(*) AS toplam_kullanici,
                SUM(CASE WHEN {_SINIFLANDIRILDI_SQL} THEN 1 ELSE 0 END) AS siniflandirilan,
                SUM(CASE WHEN {_DEGERLENDIRILEN_SQL} THEN 1 ELSE 0 END) AS degerlendirilen,
                SUM(CASE WHEN {_DEGERLENDIRILEN_SQL}
                          AND ROUND(COALESCE(celiski_skoru, 0), 3) >= {float(CELISKI_ESIK)}
                    THEN 1 ELSE 0 END) AS celiskili_sayisi,
                SUM(CASE WHEN {_SINIFLANDIRILDI_SQL}
                          AND COALESCE(hesap_tipi, '') != 'bos_profil'
                          AND (COALESCE(bot_skoru, 0) >= 0.60 OR hesap_tipi = 'bot_supheli')
                    THEN 1 ELSE 0 END) AS bot_sayisi,
                SUM(CASE WHEN {_SINIFLANDIRILDI_SQL} AND hesap_tipi = 'bos_profil'
                    THEN 1 ELSE 0 END) AS bos_profil_sayisi,
                SUM(CASE WHEN pass1_ts IS NOT NULL AND TRIM(pass1_ts) != '' THEN 1 ELSE 0 END) AS pass1,
                SUM(CASE WHEN pass2_ts IS NOT NULL AND TRIM(pass2_ts) != '' THEN 1 ELSE 0 END) AS pass2,
                SUM(CASE WHEN pass3_ts IS NOT NULL AND TRIM(pass3_ts) != '' THEN 1 ELSE 0 END) AS pass3,
                SUM(CASE WHEN manuel_ts IS NOT NULL AND TRIM(manuel_ts) != '' THEN 1 ELSE 0 END) AS ground_truth_sayisi,
                SUM(CASE WHEN (manuel_ts IS NULL OR TRIM(manuel_ts) = '')
                          AND (
                              ROUND(COALESCE(celiski_skoru, 0), 3) >= {float(CELISKI_ESIK)}
                              OR vlm_cinsiyet = 'belirsiz'
                              OR hesap_tipi = 'belirsiz'
                              OR (vlm_ts IS NOT NULL AND TRIM(vlm_ts) != ''
                                  AND COALESCE(vlm_cinsiyet_guven, 0) < 0.60)
                          )
                    THEN 1 ELSE 0 END) AS inceleme_kuyrugu
            FROM kullanicilar
            """
        ).fetchone()
    return {anahtar: int(row[anahtar] or 0) for anahtar in row.keys()}


def inceleme_kuyrugu_listele() -> list[dict[str, Any]]:
    """Belirsiz veya çelişkili profilleri manuel inceleme kuyruğu için döner."""

    with _islem() as conn:
        return _liste(
            conn.execute(
                f"""
                SELECT * FROM kullanicilar
                WHERE (manuel_ts IS NULL OR manuel_ts = '')
                  AND (
                    ROUND(COALESCE(celiski_skoru, 0), 3) >= {float(CELISKI_ESIK)}
                    OR vlm_cinsiyet = 'belirsiz'
                    OR hesap_tipi = 'belirsiz'
                    OR (vlm_ts IS NOT NULL AND COALESCE(vlm_cinsiyet_guven, 0) < 0.60)
                  )
                ORDER BY COALESCE(celiski_skoru, 0) DESC, vlm_ts DESC
                """
            ).fetchall()
        )


def bot_oneleme_ornekleri(limit: int = 50) -> list[dict[str, Any]]:
    """Etiketlenmemiş bot ön eleme kararlarından rastgele örnek döner."""

    with _islem() as conn:
        return _liste(
            conn.execute(
                f"""
                SELECT * FROM kullanicilar
                WHERE (manuel_ts IS NULL OR TRIM(manuel_ts) = '')
                  AND COALESCE(hesap_tipi, '') = 'bot_supheli'
                  AND {_ERKEN_CIKIS_SQL}
                ORDER BY RANDOM()
                LIMIT ?
                """,
                (max(0, int(limit)),),
            ).fetchall()
        )


def ground_truth_kaydet(
    username: str,
    etiket: str,
    hesap_tipi: str,
    not_metni: str = "",
) -> None:
    """Manuel inceleme kuyruğundan gelen ground truth etiketini kaydeder.

    Model tahminleri (`hesap_tipi`, `vlm_cinsiyet`) korunur; kalite metrikleri
    tahmin ile ground truth'u karşılaştırabilsin diye gerçek etiket yalnızca
    `manuel_*` kolonlarına yazılır.
    """

    kullanici_upsert(
        {
            "username": _temiz_username(username),
            "manuel_etiket": etiket,
            "manuel_hesap_tipi": hesap_tipi,
            "manuel_not": not_metni,
            "manuel_ts": utc_simdi(),
            "uzman_onay": 1,
        }
    )


def ground_truth_listele() -> list[dict[str, Any]]:
    """Elle etiketlenmiş ground truth profilleri döner."""

    with _islem() as conn:
        return _liste(
            conn.execute(
                "SELECT * FROM kullanicilar WHERE manuel_ts IS NOT NULL AND manuel_ts != '' ORDER BY manuel_ts DESC"
            ).fetchall()
        )
