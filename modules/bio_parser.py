"""Bio metinlerinden kapsamlı OSINT varlıkları (okul, bölüm, şehir, ilgi alanı, @mention, ayet, replik, link, isim sinyali) çıkarır."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

# ------------------------------ Sabit sözlükler & desenler ------------------------------

OKUL_KISALTMA_SOZLUK: dict[str, str] = {
    "odtü": "Orta Doğu Teknik Üniversitesi (ODTÜ)",
    "odtu": "Orta Doğu Teknik Üniversitesi (ODTÜ)",
    "metu": "Middle East Technical University (ODTÜ)",
    "itü": "İstanbul Teknik Üniversitesi (İTÜ)",
    "itu": "İstanbul Teknik Üniversitesi (İTÜ)",
    "boğaziçi": "Boğaziçi Üniversitesi",
    "bogazici": "Boğaziçi Üniversitesi",
    "boun": "Boğaziçi Üniversitesi (BOUN)",
    "bü": "Boğaziçi Üniversitesi (BÜ)",
    "koç": "Koç Üniversitesi",
    "koc": "Koç Üniversitesi",
    "ku": "Koç Üniversitesi (KU)",
    "bilkent": "Bilkent Üniversitesi",
    "hacettepe": "Hacettepe Üniversitesi",
    "gazi": "Gazi Üniversitesi",
    "ytü": "Yıldız Teknik Üniversitesi (YTÜ)",
    "ytu": "Yıldız Teknik Üniversitesi (YTÜ)",
    "marmara": "Marmara Üniversitesi",
    "mü": "Marmara Üniversitesi",
    "ege": "Ege Üniversitesi",
    "eü": "Ege Üniversitesi",
    "9 eylül": "Dokuz Eylül Üniversitesi",
    "dokuz eylül": "Dokuz Eylül Üniversitesi",
    "deü": "Dokuz Eylül Üniversitesi (DEÜ)",
    "deu": "Dokuz Eylül Üniversitesi (DEÜ)",
    "sabancı": "Sabancı Üniversitesi",
    "sabanci": "Sabancı Üniversitesi",
    "özyeğin": "Özyeğin Üniversitesi",
    "ozyegin": "Özyeğin Üniversitesi",
    "özü": "Özyeğin Üniversitesi",
    "bilgi": "İstanbul Bilgi Üniversitesi",
    "kadir has": "Kadir Has Üniversitesi",
    "khas": "Kadir Has Üniversitesi",
    "istanbul üni": "İstanbul Üniversitesi",
    "iü": "İstanbul Üniversitesi",
    "iüc": "İstanbul Üniversitesi-Cerrahpaşa",
    "gsü": "Galatasaray Üniversitesi",
    "gsu": "Galatasaray Üniversitesi",
    "tobb": "TOBB Ekonomi ve Teknoloji Üniversitesi",
    "tobb etü": "TOBB ETÜ",
    "bau": "Bahçeşehir Üniversitesi (BAU)",
    "bahçeşehir": "Bahçeşehir Üniversitesi",
    "yeditepe": "Yeditepe Üniversitesi",
    "medipol": "İstanbul Medipol Üniversitesi",
    "acıbadem": "Acıbadem Üniversitesi",
    "acibadem": "Acıbadem Üniversitesi",
    "msgsü": "Mimar Sinan Güzel Sanatlar Üniversitesi",
    "mimar sinan": "Mimar Sinan Güzel Sanatlar Üniversitesi",
    "ktü": "Karadeniz Teknik Üniversitesi (KTÜ)",
    "iyte": "İzmir Yüksek Teknoloji Enstitüsü (İYTE)",
    "gtü": "Gebze Teknik Üniversitesi (GTÜ)",
    "akdeniz": "Akdeniz Üniversitesi",
    "uludağ": "Bursa Uludağ Üniversitesi",
    "anadolu": "Anadolu Üniversitesi",
    "esogü": "Eskişehir Osmangazi Üniversitesi",
    "estü": "Eskişehir Teknik Üniversitesi",
    "çü": "Çukurova Üniversitesi",
    "çukurova": "Çukurova Üniversitesi",
    "omü": "Ondokuz Mayıs Üniversitesi",
    "selçuk": "Selçuk Üniversitesi",
    "erciyes": "Erciyes Üniversitesi",
    "sakarya": "Sakarya Üniversitesi",
    "koü": "Kocaeli Üniversitesi",
    "kocaeli üni": "Kocaeli Üniversitesi",
    "tedü": "TED Üniversitesi",
    "tedu": "TED Üniversitesi",
    "başkent": "Başkent Üniversitesi",
    "çankaya": "Çankaya Üniversitesi",
    "atılım": "Atılım Üniversitesi",
    "ankara üni": "Ankara Üniversitesi",
    "aü": "Ankara Üniversitesi",
    "tum": "Technical University of Munich (TUM)",
    "rwth": "RWTH Aachen University",
    "eth": "ETH Zurich",
    "ucl": "University College London (UCL)",
    "lse": "London School of Economics (LSE)",
    "nyu": "New York University (NYU)",
    "polimi": "Politecnico di Milano",
    "sorbonne": "Sorbonne Université",
    "iue": "İzmir Ekonomi Üniversitesi",
    "ieu": "İzmir Ekonomi Üniversitesi",
    "idu": "İzmir Demokrasi Üniversitesi",
    "ikçü": "İzmir Katip Çelebi Üniversitesi",
    "ikcu": "İzmir Katip Çelebi Üniversitesi",
    "cbu": "Manisa Celal Bayar Üniversitesi",
    "gaün": "Gaziantep Üniversitesi",
    "gaun": "Gaziantep Üniversitesi",
    "pamukkale": "Pamukkale Üniversitesi",
    "celal bayar": "Manisa Celal Bayar Üniversitesi",
    "paü": "Pamukkale Üniversitesi",
    "pau": "Pamukkale Üniversitesi",
    "neü": "Necmettin Erbakan Üniversitesi",
    "izbü": "İzmir Bakırçay Üniversitesi",
    "izbu": "İzmir Bakırçay Üniversitesi",
    "sbü": "Sağlık Bilimleri Üniversitesi",
    "sbu": "Sağlık Bilimleri Üniversitesi",
    "iztech": "İzmir Yüksek Teknoloji Enstitüsü (İYTE)",
    "iuc": "İstanbul Üniversitesi-Cerrahpaşa",
    "baskent": "Başkent Üniversitesi",
}

BOLUM_KISALTMA_SOZLUK: dict[str, str] = {
    "ceng": "Bilgisayar Mühendisliği",
    "cs": "Bilgisayar Bilimleri",
    "bm": "Bilgisayar Mühendisliği",
    "ee": "Elektrik-Elektronik Mühendisliği",
    "eee": "Elektrik-Elektronik Mühendisliği",
    "eem": "Elektrik-Elektronik Mühendisliği",
    "ehm": "Elektronik ve Haberleşme Mühendisliği",
    "ie": "Endüstri Mühendisliği",
    "em": "Endüstri Mühendisliği",
    "me": "Makine Mühendisliği",
    "ce": "İnşaat Mühendisliği",
    "che": "Kimya Mühendisliği",
    "arch": "Mimarlık",
    "mimarlık": "Mimarlık",
    "tıp": "Tıp Fakültesi",
    "med": "Tıp / Medicine",
    "hukuk": "Hukuk Fakültesi",
    "law": "Hukuk",
    "econ": "İktisat / Ekonomi",
    "iktisat": "İktisat",
    "işletme": "İşletme",
    "ba": "İşletme (BA)",
    "ir": "Uluslararası İlişkiler",
    "psikoloji": "Psikoloji",
    "psy": "Psikoloji",
    "pdr": "Psikolojik Danışmanlık ve Rehberlik",
    "diş": "Diş Hekimliği",
    "dent": "Diş Hekimliği",
    "eczacılık": "Eczacılık",
    "pharm": "Eczacılık",
    "mbg": "Moleküler Biyoloji ve Genetik",
    "ybs": "Yönetim Bilişim Sistemleri",
    "mis": "Yönetim Bilişim Sistemleri",
    "iletişim": "İletişim Fakültesi",
    "gsf": "Güzel Sanatlar Fakültesi",
    "besyo": "Beden Eğitimi ve Spor",
    "erasmus": "Erasmus Değişim Öğrencisi",
}

ILGI_SOZLUK: dict[str, tuple[str, ...]] = {
    "müzik": (
        "müzik", "muzik", "music", "spotify", "konser", "concert", "festival", "gitar", "guitar",
        "piyano", "piano", "dj", "rap", "hiphop", "rock", "jazz", "indie", "şarkı", "sarki",
        "albüm", "album", "karaoke", "soundcloud",
    ),
    "seyahat": (
        "seyahat", "travel", "gezgin", "wanderlust", "gezi", "tatil", "holiday", "backpack",
        "vize", "visa", "uçak", "ucak", "otel", "airbnb", "pasaport", "rota", "roadtrip",
    ),
    "kahve": ("kahve", "coffee", "espresso", "latte", "barista", "çekirdek", "cekirdek", "starbucks"),
    "futbol": (
        "futbol", "football", "soccer", "galatasaray", "fenerbahçe", "fenerbahce", "beşiktaş",
        "besiktas", "trabzonspor", "maç", "mac", "taraftar", "ultras", "tribün", "tribun",
    ),
    "basketbol": ("basketbol", "basketball", "nba", "euroleague", "basket"),
    "oyun": (
        "oyun", "gaming", "gamer", "playstation", "xbox", "steam", "valorant", "csgo", "lol",
        "fortnite", "minecraft", "pubg", "esports", "e-spor", "twitch",
    ),
    "moda": (
        "moda", "fashion", "stil", "style", "outfit", "ootd", "vintage", "kombin", "kıyafet",
        "kiyafet", "tasarım", "tasarim",
    ),
    "sanat": ("sanat", "art", "artist", "resim", "painting", "illustrasyon", "illustration", "sergi", "galeri", "gallery"),
    "fotoğraf": (
        "fotoğraf", "fotograf", "photography", "foto", "kamera", "camera", "canon", "nikon",
        "sony", "analog", "film",
    ),
    "kitap": (
        "kitap", "book", "okuma", "reading", "edebiyat", "literature", "roman", "novel", "şiir",
        "siir", "poetry", "yazar", "author", "goodreads",
    ),
    "sinema": ("sinema", "cinema", "film", "movie", "dizi", "series", "netflix", "letterboxd", "imdb", "yönetmen", "yonetmen"),
    "fitness": (
        "fitness", "spor", "gym", "antrenman", "workout", "vücut", "vucut", "bodybuilding",
        "crossfit", "koşu", "kosu", "running", "maraton",
    ),
    "yoga": ("yoga", "meditasyon", "meditation", "mindfulness", "pilates", "wellness"),
    "dans": ("dans", "dance", "salsa", "bachata", "tango", "koreografi", "choreography"),
    "yemek": (
        "yemek", "food", "foodie", "gurme", "tarif", "recipe", "mutfak", "kitchen", "chef",
        "aşçı", "asci", "restoran", "restaurant",
    ),
    "tatlı": ("tatlı", "tatli", "dessert", "pasta", "kek", "cake", "çikolata", "cikolata", "baklava", "dondurma"),
    "doğa": (
        "doğa", "doga", "nature", "kamp", "camping", "hiking", "trekking", "yürüyüş", "yuruyus",
        "dağ", "dag", "orman", "forest", "göl", "gol", "izcilik",
    ),
    "hayvan": ("hayvan", "animal", "kedi", "cat", "köpek", "kopek", "dog", "puppy", "pati", "veteriner"),
    "teknoloji": (
        "teknoloji", "technology", "tech", "yazılım", "yazilim", "software", "coding", "kod",
        "developer", "python", "javascript", "yapay zeka", "artificial intelligence", "startup",
    ),
    "tasarım": ("tasarım", "tasarim", "design", "ui", "ux", "grafik", "graphic", "mimarlık", "mimarlik", "architecture"),
    "makyaj": (
        "makyaj", "makeup", "güzellik", "guzellik", "beauty", "skincare", "cilt bakımı",
        "cilt bakimi", "kozmetik", "parfüm", "parfum",
    ),
    "otomobil": (
        "otomobil", "araba", "car", "automotive", "bmw", "mercedes", "audi", "porsche", "motor",
        "motosiklet", "motorcycle", "drift",
    ),
    "tiyatro": ("tiyatro", "theatre", "theater", "sahne", "stage", "oyunculuk", "acting"),
    "anime": ("anime", "manga", "otaku", "cosplay", "japonya", "japan"),
    "bilim": (
        "bilim", "science", "fizik", "physics", "kimya", "chemistry", "biyoloji", "biology",
        "astronomi", "astronomy", "uzay", "space", "nasa",
    ),
    "tarih": ("tarih", "history", "arkeoloji", "archaeology", "müze", "muze", "museum"),
    "psikoloji": ("psikoloji", "psychology", "felsefe", "philosophy", "sosyoloji", "sociology"),
    "astroloji": ("astroloji", "astrology", "burç", "burc", "horoscope", "tarot"),
    "vegan": ("vegan", "vegetarian", "vejetaryen", "plant based", "bitkisel"),
    "tenis": ("tenis", "tennis", "wimbledon"),
    "voleybol": ("voleybol", "volleyball"),
    "kayak": ("kayak", "snowboard", "ski"),
    "sörf": ("sörf", "surf", "surfing", "dalgası", "dalgasi"),
    "dalış": ("dalış", "dalis", "diving", "scuba"),
    "yüzme": ("yüzme", "yuzme", "swimming", "swim"),
    "satranç": ("satranç", "satranc", "chess"),
    "girişimcilik": (
        "girişimcilik", "girisimcilik", "girişim", "girisim", "startup", "entrepreneur",
        "pazarlama", "marketing", "reklam", "advertising", "iş", "business",
    ),
    "finans": ("finans", "finance", "borsa", "stock", "kripto", "crypto", "bitcoin", "yatırım", "yatirim"),
    "hukuk": ("hukuk", "law", "lawyer", "avukat"),
    "tıp": ("tıp", "tip", "medicine", "doctor", "doktor", "hemşire", "hemsire", "sağlık", "saglik"),
    "mühendislik": ("mühendis", "muhendis", "engineering", "engineer"),
}

OKUL_RE = r"\b(odtü|odtu|metu|itü|itu|boğaziçi|bogazici|boun|bü|koç|koc|ku|bilkent|hacettepe|gazi|ytü|ytu|marmara|ege|9 eylül|dokuz eylül|deü|deu|sabancı|sabanci|özyeğin|ozyegin|bilgi|kadir has|khas|istanbul üni|iüc|gsü|gsu|tobb etü|tobb|bau|bahçeşehir|yeditepe|medipol|acıbadem|acibadem|msgsü|mimar sinan|ktü|iyte|gtü|akdeniz|uludağ|anadolu|esogü|estü|çukurova|omü|selçuk|erciyes|sakarya|tedü|tedu|başkent|çankaya|atılım|iue|ieu|idu|ikçü|ikcu|cbu|gaün|gaun|pamukkale|celal bayar|paü|pau|neü|izbü|izbu|sbü|sbu|iztech|iuc|baskent|eü|koü|tum|rwth|eth|ucl|lse|nyu|polimi|sorbonne)\b"
SEHIR_ADLARI: tuple[str, ...] = (
    # Türkiye — 81 il (Türkçe ve ASCII yazımları)
    "adana", "adıyaman", "adiyaman", "afyonkarahisar", "afyon", "ağrı", "agri", "amasya", "ankara",
    "antalya", "artvin", "aydın", "aydin", "balıkesir", "balikesir", "bilecik", "bingöl", "bingol",
    "bitlis", "bolu", "burdur", "bursa", "çanakkale", "canakkale", "çankırı", "cankiri", "çorum", "corum",
    "denizli", "diyarbakır", "diyarbakir", "edirne", "elazığ", "elazig", "erzincan", "erzurum",
    "eskişehir", "eskisehir", "gaziantep", "giresun", "gümüşhane", "gumushane", "hakkari", "hatay",
    "ısparta", "isparta", "mersin", "istanbul", "izmir", "kars", "kastamonu", "kayseri", "kırklareli",
    "kirklareli", "kırşehir", "kirsehir", "kocaeli", "konya", "kütahya", "kutahya", "malatya", "manisa",
    "kahramanmaraş", "kahramanmaras", "mardin", "muğla", "mugla", "muş", "mus", "nevşehir", "nevsehir",
    "niğde", "nigde", "ordu", "rize", "sakarya", "samsun", "siirt", "sinop", "sivas", "tekirdağ",
    "tekirdag", "tokat", "trabzon", "tunceli", "şanlıurfa", "sanliurfa", "uşak", "usak", "van", "yozgat",
    "zonguldak", "aksaray", "bayburt", "karaman", "kırıkkale", "kirikkale", "batman", "şırnak", "sirnak",
    "bartın", "bartin", "ardahan", "ığdır", "iğdir", "igdir", "yalova", "karabük", "karabuk", "kilis", "osmaniye",
    "düzce", "duzce",
    # Yaygın yurt dışı şehirleri
    "berlin", "london", "londra", "paris", "amsterdam", "münih", "munich", "new york", "milano", "milan",
    "viyana", "vienna", "zürih", "zurich", "brüksel", "brussels", "roma", "rome", "madrid", "barselona",
    "barcelona", "lizbon", "lisbon", "stockholm", "oslo", "kopenhag", "copenhagen", "helsinki", "dublin",
    "toronto", "montreal", "los angeles", "san francisco", "chicago", "miami", "dubai", "tokyo", "seul", "seoul",
)
SEHIR_RE = r"\b(" + "|".join(sorted((re.escape(sehir) for sehir in SEHIR_ADLARI), key=len, reverse=True)) + r")\b"

SEMT_SEHIR_SOZLUK: dict[str, str] = {
    # İzmir
    "bornova": "izmir", "karşıyaka": "izmir", "karsiyaka": "izmir", "bostanlı": "izmir", "bostanli": "izmir",
    "alsancak": "izmir", "göztepe": "izmir", "goztepe": "izmir", "buca": "izmir", "konak": "izmir",
    "urla": "izmir", "çeşme": "izmir", "cesme": "izmir", "alaçatı": "izmir", "alacati": "izmir",
    "balçova": "izmir", "balcova": "izmir", "narlıdere": "izmir", "bayraklı": "izmir", "foça": "izmir",
    "gaziemir": "izmir", "mavişehir": "izmir", "mavisehir": "izmir", "inciraltı": "izmir",
    "dikili": "izmir", "çiğli": "izmir", "cigli": "izmir", "karabağlar": "izmir", "karabaglar": "izmir",
    "güzelbahçe": "izmir", "guzelbahce": "izmir", "menemen": "izmir", "torbalı": "izmir", "torbali": "izmir",
    "ödemiş": "izmir", "odemis": "izmir", "seferihisar": "izmir", "aliağa": "izmir", "aliaga": "izmir",
    "bergama": "izmir", "karaburun": "izmir", "kemalpaşa": "izmir", "kemalpasa": "izmir", "kınık": "izmir", "kinik": "izmir",
    # İstanbul
    "kadıköy": "istanbul", "kadikoy": "istanbul", "beşiktaş": "istanbul", "besiktas": "istanbul",
    "şişli": "istanbul", "sisli": "istanbul", "bakırköy": "istanbul", "ataşehir": "istanbul",
    "üsküdar": "istanbul", "beyoğlu": "istanbul", "sarıyer": "istanbul", "etiler": "istanbul",
    "nişantaşı": "istanbul", "bebek": "istanbul", "ortaköy": "istanbul", "bağdat caddesi": "istanbul",
    "levent": "istanbul", "maslak": "istanbul", "taksim": "istanbul", "karaköy": "istanbul",
    "florya": "istanbul", "yeşilköy": "istanbul", "maltepe": "istanbul", "kartal": "istanbul",
    "pendik": "istanbul", "beylikdüzü": "istanbul", "bahçeşehir": "istanbul",
    # Ankara
    "çankaya": "ankara", "cankaya": "ankara", "bahçelievler": "ankara", "kızılay": "ankara",
    "tunalı": "ankara", "tunali": "ankara", "ümitköy": "ankara", "çayyolu": "ankara",
    "oran": "ankara", "incek": "ankara", "batıkent": "ankara", "eryaman": "ankara",
    # Diğer
    "nilüfer": "bursa", "osmangazi": "bursa", "konyaaltı": "antalya", "lara": "antalya", "muratpaşa": "antalya",
    "bodrum": "muğla", "marmaris": "muğla", "fethiye": "muğla", "datça": "muğla", "datca": "muğla",
    "didim": "aydın", "kuşadası": "aydın", "kusadasi": "aydın", "alanya": "antalya",
    "ayvalık": "balıkesir", "ayvalik": "balıkesir", "cunda": "balıkesir",
    "izmit": "kocaeli", "gebze": "kocaeli", "adapazarı": "sakarya", "adapazari": "sakarya",
    "meram": "konya", "selçuklu": "konya", "selcuklu": "konya", "melikgazi": "kayseri", "kocasinan": "kayseri",
    "şahinbey": "gaziantep", "sahinbey": "gaziantep", "şehitkamil": "gaziantep", "sehitkamil": "gaziantep",
    "kepez": "antalya", "odunpazarı": "eskişehir", "odunpazari": "eskişehir", "tepebaşı": "eskişehir", "tepebasi": "eskişehir",
    "arnavutköy": "istanbul", "arnavutkoy": "istanbul", "avcılar": "istanbul", "avcilar": "istanbul",
    "bağcılar": "istanbul", "bagcilar": "istanbul", "başakşehir": "istanbul", "basaksehir": "istanbul",
    "bayrampaşa": "istanbul", "bayrampasa": "istanbul", "beykoz": "istanbul", "çekmeköy": "istanbul", "cekmekoy": "istanbul",
    "esenler": "istanbul", "esenyurt": "istanbul", "güngören": "istanbul", "gungoren": "istanbul",
    "kağıthane": "istanbul", "kagithane": "istanbul", "küçükçekmece": "istanbul", "kucukcekmece": "istanbul",
    "sancaktepe": "istanbul", "sultangazi": "istanbul", "ümraniye": "istanbul", "umraniye": "istanbul",
    "zeytinburnu": "istanbul", "silivri": "istanbul", "sultanbeyli": "istanbul",
    "cerrahpaşa": "istanbul", "cerrahpasa": "istanbul",
    "etimesgut": "ankara", "keçiören": "ankara", "kecioren": "ankara", "mamak": "ankara", "sincan": "ankara",
    "yenimahalle": "ankara", "pursaklar": "ankara", "polatlı": "ankara", "polatli": "ankara",
}

OKUL_SEHIR_SOZLUK: dict[str, str] = {
    "ege": "izmir", "eü": "izmir", "deü": "izmir", "deu": "izmir", "9 eylül": "izmir", "dokuz eylül": "izmir",
    "iyte": "izmir", "yaşar": "izmir", "izmir ekonomi": "izmir", "ieü": "izmir", "katip çelebi": "izmir",
    "itü": "istanbul", "itu": "istanbul", "boğaziçi": "istanbul", "bogazici": "istanbul", "boun": "istanbul",
    "bü": "istanbul", "ytü": "istanbul", "ytu": "istanbul", "marmara": "istanbul", "mü": "istanbul",
    "koç": "istanbul", "koc": "istanbul", "sabancı": "sabanci" if False else "istanbul", "sabanci": "istanbul",
    "özyeğin": "istanbul", "ozyegin": "istanbul", "bilgi": "istanbul", "kadir has": "istanbul", "khas": "istanbul",
    "gsü": "istanbul", "gsu": "istanbul", "bau": "istanbul", "bahçeşehir": "istanbul", "yeditepe": "istanbul",
    "medipol": "istanbul", "acıbadem": "istanbul", "acibadem": "istanbul", "msgsü": "istanbul", "mimar sinan": "istanbul",
    "istanbul üni": "istanbul", "iü": "istanbul", "iüc": "istanbul",
    "odtü": "ankara", "odtu": "ankara", "metu": "ankara", "bilkent": "ankara", "hacettepe": "ankara",
    "gazi": "ankara", "tobb": "ankara", "tobb etü": "ankara", "tedü": "ankara", "tedu": "ankara",
    "başkent": "ankara", "çankaya": "ankara", "atılım": "ankara", "ankara üni": "ankara", "aü": "ankara",
    "uludağ": "bursa", "akdeniz": "antalya", "anadolu": "eskişehir", "esogü": "eskişehir", "estü": "eskişehir",
    "ktü": "trabzon", "çukurova": "adana", "çü": "adana", "omü": "samsun", "erciyes": "kayseri",
    "selçuk": "konya", "kocaeli üni": "kocaeli", "koü": "kocaeli",
    "iue": "izmir", "ieu": "izmir", "idu": "izmir", "ikçü": "izmir", "ikcu": "izmir",
    "cbu": "manisa", "celal bayar": "manisa", "gaün": "gaziantep", "gaun": "gaziantep",
    "pamukkale": "denizli", "paü": "denizli", "pau": "denizli", "neü": "konya",
    "izbü": "izmir", "izbu": "izmir", "sbü": "ankara", "sbu": "ankara", "iztech": "izmir",
    "iuc": "istanbul", "baskent": "ankara",
}

ILISKI_KESIN_KELIME_RE = re.compile(
    r"\b(evli|nişanlı|nisanli|sözlü|sozlu|married|engaged|wifey|hubby|wife|husband|mom of|dad of|mother of|anne|babası)\b",
    re.IGNORECASE,
)
ILISKI_MUHTEMEL_KELIME_RE = re.compile(
    r"\b(sevgilim|eşim|esim|taken|my love|mylove|bf|gf|soulmate|forever)\b",
    re.IGNORECASE,
)
ILISKI_TARIH_RE = re.compile(r"\b(\d{2}[./]\d{2}[./](?:19|20)?\d{2})\b")
ILISKI_KALP_BAS_HARF_RE = re.compile(r"(?:^|\s)([A-ZÇĞİÖŞÜ])\s*[❤️🤍🖤💙💚💜💛♾🔒💍&+]\s*([A-ZÇĞİÖŞÜ])?(?:\s|$)")
ILISKI_EMOJILER = ("💍", "🔒", "♾", "💑", "👩‍❤️‍👨", "👩🏻‍❤️‍👨🏻", "👨‍👩‍👧", "👰", "🤵")
YAS_RE = r"(?<!\d)(1[5-9]|2[0-9]|3[0-5])(?!\d)|'([0-9]{2})"
IS_RE = r"@([a-zA-Z0-9_.]+)"

OKUL_DESENI = re.compile(OKUL_RE, re.IGNORECASE)
SEHIR_DESENI = re.compile(SEHIR_RE, re.IGNORECASE)
YAS_DESENI = re.compile(YAS_RE)
IS_DESENI = re.compile(IS_RE)

MEZUNIYET_DESENI = re.compile(r"(?:'|\b20)(1[5-9]|2[0-9])\b|\b(201[5-9]|202[0-9])\b")
MENTION_BAGLAM_DESENI = re.compile(r"([^\n]{0,25})@([a-zA-Z0-9_.]{2,30})([^\n]{0,25})")
URL_DESENI = re.compile(r"(https?://[^\s<>\"']+|(?:linktr\.ee|beacons\.ai|taplink\.cc|open\.spotify\.com|youtu\.be|youtube\.com|tiktok\.com|x\.com|twitter\.com|github\.com|linkedin\.com|vsco\.co|letterboxd\.com|goodreads\.com|behance\.net|t\.me)/[^\s<>\"']+)", re.IGNORECASE)
HANDLE_DESENI = re.compile(r"\b(sc|snap|snapchat|tt|tiktok|x|twitter|spotify|dc|discord|twitch|tg|telegram|vsco)\s*[:/\-]\s*([a-zA-Z0-9_.-]{2,35})", re.IGNORECASE)

# Kur'an Sure:Ayet veya İncil Kitap Bölüm:Ayet
DINI_AYET_DESENI = re.compile(
    r"\b("
    r"bakara|al-?i?\s*imran|nisa|maide|enam|araf|enfal|tevbe|yunus|hud|yusuf|rad|ibrahim|hicr|nahl|isra|kehf|meryem|taha|enbiya|hac|müminun|nur|furkan|şuara|neml|kasas|ankebut|rum|lokman|secde|ahzab|sebe|fatır|yasin|saffat|sad|zümer|mümin|fussilet|şura|zuhruf|duhan|casiye|ahkaf|muhammed|fetih|hucurat|kaf|zariyat|tur|necm|kamer|rahman|vakıa|hadid|mücadele|haşr|mümtehine|saf|cuma|münafikun|teğabün|talak|tahrim|mülk|kalem|hakka|mearic|nuh|cin|müzzemmil|müddessir|kıyamet|insan|mürselat|nebe|naziat|abese|tekvir|infitar|mutaffifin|inşikak|buruc|tarık|ala|gaşiye|fecr|beled|şems|leyl|duha|inşirah|tin|alak|kadir|beyyine|zilzal|adiyat|karia|tekasür|asr|hümeze|fil|kureyş|maun|kevser|kafirun|nasr|tebbet|ihlas|felak|nas|"
    r"yuhanna|john|matta|matthew|markos|mark|luka|luke|mezmur|mezmurlar|psalm|psalms|romalılar|romans|korintliler|corinthians|galatyalılar|galatians|efesliler|ephesians|filipililer|philippians|koloseliler|colossians|timoteos|timothy|ibraniler|hebrews|yakup|james|petrus|peter|vahiy|revelation|yaratılış|genesis|mısır'dan çıkış|exodus|yeşaya|isaiah|yeremya|jeremiah|süleyman'ın özdeyişleri|proverbs"
    r")\s*\d{1,3}(?:\s*[:/\-]\s*\d{1,3}(?:\s*-\s*\d{1,3})?)?",
    re.IGNORECASE,
)
DINI_IFADE_DESENI = re.compile(
    r"\b(elhamdülillah|elhamdulillah|alhamdulillah|inşallah|insallah|inshallah|maşallah|masallah|subhanallah|hasbunallah|bismillah|estağfurullah|allah|mevlana|şems|tasavvuf|god first|blessed|christ|jesus|amen|amin|☪️|✝️|🤲|📿|🕌|⛪)\b",
    re.IGNORECASE,
)

ALINTI_TIRNAK_DESENI = re.compile(r'["“«]([^"”»]{8,220})["”»]')
ALINTI_YAZAR_DESENI = re.compile(r"^(.{10,180})\s+[—–~-]\s+([A-ZÇĞİÖŞÜ][a-zçğıöşüA-ZÇĞİÖŞÜ\s.]{2,40})$", re.MULTILINE)

BURC_DESENI = re.compile(r"\b(koç|boğa|ikizler|yengeç|aslan|başak|terazi|akrep|yay|oğlak|kova|balık|aries|taurus|gemini|cancer|leo|virgo|libra|scorpio|sagittarius|capricorn|aquarius|pisces|♈|♉|♊|♋|♌|♍|♎|♏|♐|♑|♒|♓)\b", re.IGNORECASE)

# Cinsiyet & İnsan Adı Sinyalleri (kalibrasyon için)
UNISEX_ISIMLER = {
    "deniz", "ata", "cem", "ege", "yağmur", "yagmur", "derya", "gül", "gul",
    "can", "umut", "özgür", "ozgur", "barış", "baris", "mutlu", "bilge", "evren",
    "toprak", "doğa", "doga", "mavi", "ışık", "isik",
}

KADIN_ISIMLERI = {
    "zeynep", "elif", "defne", "azra", "eylül", "eylul", "merve", "büşra", "busra", "esra", "ayşe", "ayse",
    "fatma", "hatice", "emine", "selin", "melis", "melisa", "ece", "damla", "ceren", "irem", "buse", "yağmur",
    "yagmur", "deniz", "dilara", "gizem", "gamze", "kübra", "kubra", "eda", "seda", "beyza", "aleyna", "hilal",
    "tuğçe", "tugce", "tuğba", "tugba", "betül", "betul", "sude", "sudem", "pelin", "ezgi", "hande", "burcu",
    "simge", "özge", "ozge", "cansu", "aslı", "asli", "başak", "basak", "berfin", "beril", "berra", "bilge",
    "buket", "çağla", "cagla", "didem", "duygu", "ebru", "ela", "elifnur", "elvin", "emiray", "esma", "feyza",
    "fulya", "funda", "gül", "gul", "gülşah", "gulsah", "gülsüm", "havva", "hazal", "hülya", "hulya", "ilayda",
    "ilknur", "ipek", "kardelen", "lale", "leyla", "melek", "mine", "miray", "naz", "nazlı", "nazli", "neslihan",
    "nihal", "nil", "nilüfer", "nisanur", "nisa", "nur", "nurcan", "nurten", "öykü", "oyku", "özlem", "ozlem",
    "pınar", "pinar", "rabia", "rana", "rüya", "ruya", "sena", "serap", "sevda", "sevgi", "sıla", "sila",
    "sinem", "şevval", "sevval", "şeyma", "seyma", "şule", "sule", "tuba", "yasemin", "yaren", "zehra", "zümra",
    "emma", "olivia", "sophia", "sofia", "mia", "ava", "isabella", "charlotte", "amelia", "harper", "evelyn",
    "claire", "chloe", "hannah", "sarah", "anna", "maria", "elena", "laura", "julia", "lisa", "emily", "alice",
}

ERKEK_ISIMLERI = {
    "ahmet", "mehmet", "mustafa", "ali", "hüseyin", "huseyin", "hasan", "ibrahim", "ismail", "yusuf", "ömer",
    "omer", "murat", "emre", "burak", "can", "cem", "kaan", "kerem", "eren", "enes", "furkan", "berk", "berkay",
    "batuhan", "oğuz", "oguz", "oğuzhan", "oguzhan", "onur", "serkan", "sinan", "tolga", "umut", "volkan",
    "yasin", "yiğit", "yigit", "yunus", "arda", "alp", "alper", "alperen", "anil", "anıl", "barış", "baris",
    "baran", "bilal", "bülent", "bulent", "celal", "cihan", "doğan", "dogan", "doruk", "efe", "egemen", "ekrem",
    "emin", "emir", "emirhan", "erdal", "erdem", "erhan", "fatih", "ferhat", "gökhan", "gokhan", "hakan",
    "halil", "hamza", "harun", "ilker", "kaan", "kadir", "kemal", "kenan", "koray", "levent", "mahmut",
    "mert", "metin", "muhammed", "muhammet", "necip", "nihat", "okan", "orhan", "osman", "önder", "onder",
    "özgür", "ozgur", "polat", "ramazan", "recep", "rıza", "riza", "salih", "samet", "selçuk", "selcuk",
    "semih", "serdar", "şahin", "sahin", "taha", "taner", "tarık", "tarik", "tayfun", "tolgahan", "tuncay",
    "uğur", "ugur", "utku", "vedat", "yakup", "yalçın", "yalcin", "yavuz", "zafer", "zeki",
    "john", "james", "michael", "david", "daniel", "alex", "alexander", "lucas", "liam", "noah", "ethan",
    "mason", "oliver", "william", "henry", "jack", "thomas", "max", "leo", "adam", "kevin", "mark", "paul",
}

SAYFA_MARKA_KELIMELERI = {
    "shop", "store", "butik", "boutique", "official", "resmi", "mizah", "meme", "memes", "haber", "news",
    "magazin", "fan", "fanpage", "sayfa", "page", "ajans", "agency", "studio", "stüdyo", "tasarım", "design",
    "coffee", "cafe", "kafe", "restoran", "restaurant", "club", "kulüp", "dernek", "vakıf", "topluluk",
    "media", "medya", "tv", "radyo", "radio", "blog", "daily", "archive", "arşiv", "aesthetic", "edits",
    "edit", "clips", "video", "photo", "photography", "music", "records", "fitness", "gym", "clinic", "klinik",
    "emlak", "otomotiv", "auto", "cars", "modifiye", "giyim", "ayakkabı", "aksesuar", "takı", "kozmetik",
}


def metin_normalize(metin: str | None) -> str:
    """Stilize Unicode karakterleri NFKC ile sadeleştirir."""

    return unicodedata.normalize("NFKC", metin or "")


def _turkce_kucuk(metin: str) -> str:
    """Türkçe İ/I karakterlerini arama için ASCII i'ye yaklaştırır ve stilize Unicode'u sadeleştirir."""

    metin = metin_normalize(metin)
    return metin.replace("İ", "i").replace("I", "i").lower().replace("i̇", "i")


def isim_sinyali(full_name: str | None, username: str | None = None) -> dict[str, Any]:
    """İsim ve kullanıcı adından cinsiyet ve gerçek kişi adı sinyali çıkarır."""

    ad = _turkce_kucuk((full_name or "").strip())
    kadi = _turkce_kucuk((username or "").strip().lstrip("@"))

    kelimeler = [k for k in re.findall(r"[a-zçğıöşü]+", ad) if len(k) >= 2]
    sayfa_ipucu = any(k in SAYFA_MARKA_KELIMELERI for k in kelimeler) or any(
        anahtar in kadi for anahtar in SAYFA_MARKA_KELIMELERI
    )

    unisex_eslesme = [k for k in kelimeler if k in UNISEX_ISIMLER]
    kadin_eslesme = [k for k in kelimeler if k in KADIN_ISIMLERI and k not in UNISEX_ISIMLER]
    erkek_eslesme = [k for k in kelimeler if k in ERKEK_ISIMLERI and k not in UNISEX_ISIMLER]

    # Username içinde ilk isim yakalama (ör. zeynep_k, ahmet.yilmaz)
    if not kadin_eslesme and not erkek_eslesme and not unisex_eslesme and kadi:
        kadi_parcalari = [p for p in re.split(r"[._0-9]+", kadi) if len(p) >= 3]
        for parca in kadi_parcalari[:2]:
            if parca in UNISEX_ISIMLER:
                unisex_eslesme.append(parca)
            elif parca in KADIN_ISIMLERI:
                kadin_eslesme.append(parca)
            elif parca in ERKEK_ISIMLERI:
                erkek_eslesme.append(parca)

    if kadin_eslesme and not erkek_eslesme:
        isim_cinsiyet = "kadin"
        isim_guven = 0.80
    elif erkek_eslesme and not kadin_eslesme:
        isim_cinsiyet = "erkek"
        isim_guven = 0.80
    elif unisex_eslesme and not kadin_eslesme and not erkek_eslesme:
        isim_cinsiyet = "belirsiz"
        isim_guven = 0.35
    else:
        isim_cinsiyet = "belirsiz"
        isim_guven = 0.0

    eslesen_isimler = list(dict.fromkeys([*kadin_eslesme, *erkek_eslesme, *unisex_eslesme]))
    gercek_isim_olasiligi = "yuksek" if eslesen_isimler and not sayfa_ipucu else (
        "dusuk" if sayfa_ipucu else "orta" if len(kelimeler) in (1, 2, 3) else "dusuk"
    )

    return {
        "isim_cinsiyet": isim_cinsiyet,
        "isim_guven": isim_guven,
        "eslesen_isimler": eslesen_isimler,
        "sayfa_marka_ipucu": sayfa_ipucu,
        "gercek_isim_olasiligi": gercek_isim_olasiligi,
    }


def _mention_baglami(sol: str, sag: str) -> str:
    cevre = _turkce_kucuk(f"{sol} {sag}")
    if any(x in cevre for x in ("💍", "❤️", "🤍", "🔒", "♾", "sevgilim", "eşim", "nişanlı", "bf", "gf", "love")):
        return "iliski_partner"
    if any(x in cevre for x in ("spam", "yedek", "backup", "priv", "2nd", "ikinci")):
        return "yedek_hesap"
    if any(x in cevre for x in ("shop", "store", "ajans", "studio", "foto", "art", "design", "ceo", "founder", "kurucu", "iş", "work")):
        return "is_veya_proje"
    return "ilgili_kisi_veya_sayfa"


def _platform_adi(url: str) -> str:
    u = url.lower()
    for anahtar, ad in (
        ("linktr.ee", "Linktree"),
        ("beacons.ai", "Beacons"),
        ("taplink.cc", "Taplink"),
        ("spotify.com", "Spotify"),
        ("youtu", "YouTube"),
        ("tiktok.com", "TikTok"),
        ("x.com", "X / Twitter"),
        ("twitter.com", "X / Twitter"),
        ("github.com", "GitHub"),
        ("linkedin.com", "LinkedIn"),
        ("vsco.co", "VSCO"),
        ("letterboxd.com", "Letterboxd"),
        ("goodreads.com", "Goodreads"),
        ("behance.net", "Behance"),
        ("t.me", "Telegram"),
    ):
        if anahtar in u:
            return ad
    return "Harici Link"


def iliski_sinyali(bio: str | None, full_name: str | None = None) -> dict[str, Any]:
    """Bio ve görünen addan ilişki/partner/evlilik sinyallerini çıkarır."""

    metin = (bio or "").strip()
    ad = (full_name or "").strip()
    birlesik = f"{metin}\n{ad}"
    birlesik_kucuk = _turkce_kucuk(birlesik)

    kanitlar: list[str] = []
    seviye = 0  # 0: belirsiz, 1: muhtemel, 2: kesin

    for emoji in ILISKI_EMOJILER:
        if emoji in birlesik:
            kanitlar.append(f"İlişki emojisi: {emoji}")
            seviye = max(seviye, 2 if emoji in ("💍", "💑", "👩‍❤️‍👨", "👩🏻‍❤️‍👨🏻", "👰", "🤵") else 1)

    for m in ILISKI_KESIN_KELIME_RE.finditer(birlesik_kucuk):
        kanitlar.append(f"İlişki/aile ifadesi: '{m.group(0)}'")
        seviye = 2

    for m in ILISKI_MUHTEMEL_KELIME_RE.finditer(birlesik_kucuk):
        kanitlar.append(f"Partner ifadesi: '{m.group(0)}'")
        seviye = max(seviye, 1)

    for m in MENTION_BAGLAM_DESENI.finditer(metin):
        baglam = _mention_baglami(m.group(1), m.group(3))
        if baglam == "iliski_partner":
            kanitlar.append(f"Partner @mention: @{m.group(2).lower()} ({m.group(0).strip()})")
            seviye = max(seviye, 2 if "💍" in m.group(0) else 1)

    for m in ILISKI_KALP_BAS_HARF_RE.finditer(metin):
        if any(x in m.group(0) for x in ("❤️", "🤍", "🖤", "🔒", "💍", "♾")):
            kanitlar.append(f"Baş harf + kalp/kilit işareti: '{m.group(0).strip()}'")
            seviye = max(seviye, 1)

    tarih_m = ILISKI_TARIH_RE.search(metin)
    if tarih_m and any(x in metin for x in ("❤️", "🤍", "💍", "🔒", "♾", "since")):
        kanitlar.append(f"Özel tarih + kalp/kilit: {tarih_m.group(1)}")
        seviye = max(seviye, 1)

    durum = "var_evli_nisanli" if seviye == 2 else ("var_sevgili_muhtemel" if seviye == 1 else "belirsiz")
    return {"durum": durum, "kanitlar": list(dict.fromkeys(kanitlar))}


BELIRSIZ_SEHIRLER: frozenset[str] = frozenset({"ordu", "van", "uşak", "usak"})


def _sehir_baglami_var(metin_kucuk: str, sehir: str) -> bool:
    """Günlük kelimelerle karışabilen il adlarını yalnızca konum bağlamında kabul eder."""

    if sehir not in BELIRSIZ_SEHIRLER:
        return True
    for satir in metin_kucuk.splitlines():
        if satir.strip(" \t•·.-–—|/") == sehir:
            return True
    k = re.escape(sehir)
    if re.search(rf"(?:📍|🏠|✈️|🏡)\s*[^\n]{{0,25}}{k}\b", metin_kucuk):
        return True
    if re.search(rf"(?:/|\||,|–|—|-)\s*{k}\b|\b{k}\s*(?:/|\||,|–|—|-)", metin_kucuk):
        return True
    if re.search(rf"#{k}\b", metin_kucuk):
        return True
    if re.search(rf"{k}(?:'|’)?(?:da|de|ta|te)?\s+(?:yaşıyorum|yasıyorum|yaşadığım|yasadiğim)", metin_kucuk):
        return True
    return bool(re.search(rf"(?:based in|living in|from)\s+{k}\b", metin_kucuk))


def sehir_cikar(bio: str | None, konum_ipuclari: Any = None) -> dict[str, Any]:
    """Şehir, semt/ilçe, plaka ve üniversite üzerinden şehir çıkarımı yapar."""

    metin = (bio or "").strip()
    metin_kucuk = _turkce_kucuk(metin)
    kanitlar: list[str] = []
    aday_sehirler: list[str] = []

    # 1. Doğrudan şehir adı
    for m in SEHIR_DESENI.finditer(metin_kucuk):
        s = _turkce_kucuk(m.group(0))
        if s == "londra":
            s = "london"
        if not _sehir_baglami_var(metin_kucuk, s):
            continue
        aday_sehirler.append(s)
        kanitlar.append(f"Bio'da şehir: {s}")

    # 2. İlçe / semt adı (çok kelimeli semtler dahil)
    for semt in SEMT_SEHIR_SOZLUK:
        if " " in semt and re.search(rf"(?<!\w){re.escape(semt)}(?!\w)", metin_kucuk):
            s = SEMT_SEHIR_SOZLUK[semt]
            aday_sehirler.append(s)
            kanitlar.append(f"Semt/ilçe ({semt}) → {s}")
    kelimeler = re.findall(r"[a-zçğıöşü]+", metin_kucuk)
    for k in kelimeler:
        if k in SEMT_SEHIR_SOZLUK and " " not in k:
            s = SEMT_SEHIR_SOZLUK[k]
            aday_sehirler.append(s)
            kanitlar.append(f"Semt/ilçe ({k}) → {s}")

    # 2b. Hashtag / @mention içinde şehir öneki (ör. #izmirli, @antalyaspor)
    belirsiz_onekler = {"van", "ordu", "kars", "bolu", "mus", "usak", "sinop", "rize"}
    for etiket in re.findall(r"[@#]([a-z0-9_.]+)", metin_kucuk):
        for sehir in SEHIR_ADLARI:
            if sehir in belirsiz_onekler or len(sehir) < 4:
                continue
            if etiket.startswith(sehir) and len(etiket) >= len(sehir) + 2:
                aday_sehirler.append(sehir)
                kanitlar.append(f"Hashtag/mention ({etiket}) → {sehir}")
                break

    # 3. Üniversite / okul -> şehir
    for m in OKUL_DESENI.finditer(metin_kucuk):
        kod = m.group(0).strip()
        if kod in OKUL_SEHIR_SOZLUK:
            s = OKUL_SEHIR_SOZLUK[kod]
            aday_sehirler.append(s)
            kanitlar.append(f"Üniversite ({kod.upper()}) → {s}")

    # 4. Plaka kodu (ör. '35', '35📍', 'izmir 35')
    if re.search(r"(?:📍|🏠|✈️|🏡|\b)35\b", metin):
        aday_sehirler.append("izmir")
        kanitlar.append("Plaka/konum kodu 35 → izmir")
    elif re.search(r"(?:📍|🏠|✈️|🏡|\b)34\b", metin):
        aday_sehirler.append("istanbul")
        kanitlar.append("Plaka/konum kodu 34 → istanbul")
    elif re.search(r"(?:📍|🏠|✈️|🏡|\b)06\b", metin):
        aday_sehirler.append("ankara")
        kanitlar.append("Plaka/konum kodu 06 → ankara")

    if not aday_sehirler:
        return {"sehir": None, "guven": "belirsiz", "kanitlar": []}

    sayac: dict[str, int] = {}
    ilk_sira: dict[str, int] = {}
    for sira, sehir in enumerate(aday_sehirler):
        sayac[sehir] = sayac.get(sehir, 0) + 1
        ilk_sira.setdefault(sehir, sira)
    en_sik = max(sayac, key=lambda sehir: (sayac[sehir], -ilk_sira[sehir]))
    guven = "kesin" if any(k.startswith("Bio'da şehir") or k.startswith("Semt") for k in kanitlar) else "yuksek"
    return {"sehir": en_sik, "guven": guven, "kanitlar": list(dict.fromkeys(kanitlar))}


def parse(bio: str | None) -> dict[str, str | int | None]:
    """Geriye dönük uyumlu temel çıktı: `{okul, sehir, yas, is_}`."""

    metin = bio or ""
    metin_kucuk = _turkce_kucuk(metin)

    okul_match = OKUL_DESENI.search(metin_kucuk)
    sehir_match = SEHIR_DESENI.search(metin_kucuk)
    yas_match = YAS_DESENI.search(metin)
    is_match = IS_DESENI.search(metin)

    yas: int | None = None
    if yas_match:
        ham_yas = yas_match.group(1) or yas_match.group(2)
        if ham_yas:
            try:
                yas = int(ham_yas)
            except ValueError:
                yas = None

    sehir_bilgi = sehir_cikar(metin)

    return {
        "okul": _turkce_kucuk(okul_match.group(0)) if okul_match else None,
        "sehir": sehir_bilgi.get("sehir") or (_turkce_kucuk(sehir_match.group(0)) if sehir_match else None),
        "yas": yas,
        "is_": is_match.group(1) if is_match else None,
    }


def ilgi_alanlari_cikar(bio: str | None) -> list[str]:
    """Bio metni ve hashtag'lerden ilgi alanı sinyalleri çıkarır."""

    metin = _turkce_kucuk((bio or "").strip())
    if not metin:
        return []
    hashtagler = [_turkce_kucuk(etiket) for etiket in re.findall(r"#([\w]+)", metin, flags=re.UNICODE)]
    bulunan: list[str] = []
    for ilgi, anahtarlar in ILGI_SOZLUK.items():
        for anahtar in anahtarlar:
            anahtar_kucuk = _turkce_kucuk(anahtar)
            desen = rf"(?<!\w){re.escape(anahtar_kucuk)}(?!\w)"
            if re.search(desen, metin) or any(anahtar_kucuk in etiket for etiket in hashtagler):
                bulunan.append(ilgi)
                break
    return bulunan


def parse_detayli(bio: str | None, external_url: str | None = None) -> dict[str, Any]:
    """Bio ve external_url'den tüm yapılandırılmış OSINT varlıklarını çıkarır."""

    metin = (bio or "").strip()
    metin_kucuk = _turkce_kucuk(metin)

    # 1. Okullar ve bölümler
    okullar: list[dict[str, str]] = []
    gorulen_okul: set[str] = set()
    for m in OKUL_DESENI.finditer(metin_kucuk):
        kod = m.group(0).strip()
        if kod not in gorulen_okul:
            gorulen_okul.add(kod)
            okullar.append({"kisaltma": kod, "tam_ad": OKUL_KISALTMA_SOZLUK.get(kod, kod.upper())})

    bolumler: list[dict[str, str]] = []
    gorulen_bolum: set[str] = set()
    for kelime in re.findall(r"[a-zçğıöşü]+", metin_kucuk):
        if kelime in BOLUM_KISALTMA_SOZLUK and kelime not in gorulen_bolum:
            gorulen_bolum.add(kelime)
            bolumler.append({"kisaltma": kelime, "tam_ad": BOLUM_KISALTMA_SOZLUK[kelime]})

    mezuniyet_yillari = list(dict.fromkeys(
        (m.group(1) and f"20{m.group(1)}") or m.group(2)
        for m in MEZUNIYET_DESENI.finditer(metin)
        if m.group(1) or m.group(2)
    ))

    # 2. Şehirler & Burç
    sehirler = list(dict.fromkeys(_turkce_kucuk(m.group(0)) for m in SEHIR_DESENI.finditer(metin_kucuk)))
    burclar = list(dict.fromkeys(m.group(0) for m in BURC_DESENI.finditer(metin_kucuk)))

    # 3. @mention'lar + bağlam
    mentions: list[dict[str, str]] = []
    gorulen_mention: set[str] = set()
    for m in MENTION_BAGLAM_DESENI.finditer(metin):
        sol, kadi, sag = m.group(1), m.group(2).lower(), m.group(3)
        if kadi not in gorulen_mention:
            gorulen_mention.add(kadi)
            mentions.append({
                "username": kadi,
                "baglam": _mention_baglami(sol, sag),
                "cevre_metin": f"{sol}@{kadi}{sag}".strip(),
            })

    # 4. Dini / manevi referanslar
    dini_refler = list(dict.fromkeys(m.group(0).strip() for m in DINI_AYET_DESENI.finditer(metin)))
    dini_ifadeler = list(dict.fromkeys(m.group(0).strip() for m in DINI_IFADE_DESENI.finditer(metin_kucuk)))

    # 5. Alıntı / replik / şarkı sözü adayları
    alintilar: list[str] = []
    for m in ALINTI_TIRNAK_DESENI.finditer(metin):
        alintilar.append(m.group(1).strip())
    for m in ALINTI_YAZAR_DESENI.finditer(metin):
        alintilar.append(f"{m.group(1).strip()} — {m.group(2).strip()}")
    # Tırnaksız uzun anlamlı satırları da aday olarak al (eğer sadece link/@mention/okul değilse)
    for satir in metin.splitlines():
        s = satir.strip()
        if len(s) >= 22 and not s.startswith(("http", "@")) and s not in alintilar:
            if any(isaret in s for isaret in ("🎬", "📖", "🎧", "🎵", "«", "»", "—", "...")):
                alintilar.append(s)
    alintilar = list(dict.fromkeys(alintilar))[:5]

    # 6. Linkler ve harici platform handle'ları
    linkler: list[dict[str, str]] = []
    gorulen_url: set[str] = set()
    tum_url_metni = f"{metin}\n{external_url or ''}"
    for m in URL_DESENI.finditer(tum_url_metni):
        url = m.group(0).strip().rstrip(".,;)")
        if not url.lower().startswith("http"):
            url = "https://" + url
        if url not in gorulen_url:
            gorulen_url.add(url)
            linkler.append({"platform": _platform_adi(url), "url": url})
    if external_url and external_url.strip() and external_url.strip() not in gorulen_url:
        ext = external_url.strip()
        linkler.append({"platform": _platform_adi(ext), "url": ext})

    platform_handlelari: list[dict[str, str]] = []
    for m in HANDLE_DESENI.finditer(metin):
        platform_handlelari.append({"platform": m.group(1).lower(), "handle": m.group(2)})

    iliski_bilgi = iliski_sinyali(metin)
    sehir_bilgi = sehir_cikar(metin)
    hashtagler = list(dict.fromkeys(
        _turkce_kucuk(etiket) for etiket in re.findall(r"#([\w]+)", metin, flags=re.UNICODE)
    ))

    return {
        "okullar": okullar,
        "bolumler": bolumler,
        "mezuniyet_yillari": mezuniyet_yillari,
        "sehirler": sehirler,
        "sehir_cikarim": sehir_bilgi,
        "iliski_sinyali": iliski_bilgi,
        "burclar": burclar,
        "mentions": mentions,
        "dini_referanslar": list(dict.fromkeys(dini_refler + dini_ifadeler)),
        "alinti_adaylari": alintilar,
        "linkler": linkler,
        "platform_handlelari": platform_handlelari,
        "hashtagler": hashtagler,
        "ilgi_alanlari": ilgi_alanlari_cikar(metin),
    }


def calistir(bio: str | None, username: str | None = None, external_url: str | None = None) -> dict[str, Any]:
    """Bio'yu ayrıştırır; username verilirse temel + detaylı DB alanlarını günceller."""

    sonuc = parse(bio)
    detay = parse_detayli(bio, external_url=external_url)
    if username:
        import json
        import db

        for alan, deger in sonuc.items():
            db.kullanici_guncelle_alan(username, alan, deger)
        db.kullanici_guncelle_alan(username, "bio_varliklar", json.dumps(detay, ensure_ascii=False))
    return {**sonuc, "detay": detay}
