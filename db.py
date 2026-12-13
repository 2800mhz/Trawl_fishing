"""SQLite bağlantısı, şema ve CRUD işlemleri."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from config import DB_PATH, VLM_CACHE_SAAT

KULLANICI_KOLONLARI = {
    "username",
    "full_name",
    "bio",
    "pp_url",
    "pp_hash",
    "is_private",
    "is_verified",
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
    "gerceklik_skoru",
    "pp_tipi",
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
    gerceklik_skoru REAL,
    pp_tipi TEXT,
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
    """WAL modunda SQLite bağlantısı döner."""

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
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
    "hesap_tipi": "TEXT",
    "gerceklik_skoru": "REAL",
    "pp_tipi": "TEXT",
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


def kur() -> None:
    """Şemayı idempotent olarak oluşturur ve eksik kolonları migre eder."""

    with _islem() as conn:
        conn.executescript(SEMA)
        mevcut = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(kullanicilar)").fetchall()
        }
        for kolon, tip in YENI_KULLANICI_KOLONLARI.items():
            if kolon not in mevcut:
                conn.execute(f"ALTER TABLE kullanicilar ADD COLUMN {kolon} {tip}")

        mevcut_liker = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(likerler)").fetchall()
        }
        for kolon, tip in YENI_LIKER_KOLONLARI.items():
            if kolon not in mevcut_liker:
                conn.execute(f"ALTER TABLE likerler ADD COLUMN {kolon} {tip}")

        hedef_kolonlar = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(hedef_sayfalar)").fetchall()
        }
        if "gunluk_liker_limit" not in hedef_kolonlar:
            conn.execute(
                "ALTER TABLE hedef_sayfalar ADD COLUMN gunluk_liker_limit INTEGER DEFAULT 0"
            )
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


def bugun_token_toplam() -> int:
    """Bugünkü toplam input token kullanımını döner (UTC)."""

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


def db_yolu() -> Path:
    """Veritabanı yolunu döner."""

    return DB_PATH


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


def inceleme_kuyrugu_listele() -> list[dict[str, Any]]:
    """Belirsiz veya çelişkili profilleri manuel inceleme kuyruğu için döner."""

    with _islem() as conn:
        return _liste(
            conn.execute(
                """
                SELECT * FROM kullanicilar
                WHERE (manuel_ts IS NULL OR manuel_ts = '')
                  AND (
                    COALESCE(celiski_skoru, 0) > 0.30
                    OR vlm_cinsiyet = 'belirsiz'
                    OR hesap_tipi = 'belirsiz'
                    OR (vlm_ts IS NOT NULL AND COALESCE(vlm_cinsiyet_guven, 0) < 0.60)
                  )
                ORDER BY COALESCE(celiski_skoru, 0) DESC, vlm_ts DESC
                """
            ).fetchall()
        )


def ground_truth_kaydet(
    username: str,
    etiket: str,
    hesap_tipi: str,
    not_metni: str = "",
) -> None:
    """Manuel inceleme kuyruğundan gelen ground truth etiketini kaydeder."""

    kullanici_upsert(
        {
            "username": _temiz_username(username),
            "manuel_etiket": etiket,
            "manuel_hesap_tipi": hesap_tipi,
            "manuel_not": not_metni,
            "manuel_ts": utc_simdi(),
            "uzman_onay": 1,
            "vlm_cinsiyet": etiket if etiket in ("kadin", "erkek", "belirsiz") else None,
            "hesap_tipi": hesap_tipi,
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
