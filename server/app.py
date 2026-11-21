#!/usr/bin/env python3
import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import shutil
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(
    os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
).expanduser() / "master-of-movie"
LEGACY_DB_PATH = Path(__file__).with_name("movies.sqlite3")
LEGACY_UPLOAD_DIR = Path(__file__).with_name("uploads")
DB_PATH = Path(os.environ.get("MOVIE_DB_PATH", DATA_DIR / "movies.sqlite3")).expanduser()
UPLOAD_DIR = Path(os.environ.get("MOVIE_UPLOAD_DIR", DATA_DIR / "uploads")).expanduser()
HOST = os.environ.get("MOVIE_API_HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", os.environ.get("MOVIE_API_PORT", "8000")))
ADMIN_PASSWORD_PATH = Path(
    os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
).expanduser() / "master-of-movie" / "admin-password"
ADMIN_PASSWORD = os.environ.get("MOVIE_ADMIN_PASSWORD", "")
if not ADMIN_PASSWORD:
    try:
        ADMIN_PASSWORD = ADMIN_PASSWORD_PATH.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        pass
DEFAULT_ORIGINS = [f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}"]
for dev_port in (5500, 5501, 5502, 5503, 8080):
    DEFAULT_ORIGINS.extend((f"http://127.0.0.1:{dev_port}", f"http://localhost:{dev_port}"))
ALLOWED_ORIGINS = {
    origin.strip().rstrip("/")
    for origin in os.environ.get("MOVIE_ALLOWED_ORIGINS", ",".join(DEFAULT_ORIGINS)).split(",")
    if origin.strip()
}
SESSION_LIFETIME = timedelta(hours=12)
ONLINE_WINDOW_SECONDS = 75
SESSIONS = {}
SESSIONS_LOCK = threading.Lock()
GENRES = {
    "Action", "Adventure", "Animation", "Comedy", "Documentary",
    "Drama", "Horror", "Romance", "Sci-Fi", "Thriller",
}
ALLOWED_UPLOADS = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/quicktime": ".mov",
}
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
PASSWORD_ITERATIONS = 240_000

# --- Trailer URL helpers (YouTube + Cloudinary) ---
YOUTUBE_EMBED_BASE = "https://www.youtube.com/embed/"
_YOUTUBE_PATTERNS = [
    r"youtube\.com/watch\?v=([a-zA-Z0-9_-]{11})",
    r"youtu\.be/([a-zA-Z0-9_-]{11})",
    r"youtube\.com/embed/([a-zA-Z0-9_-]{11})",
]
_CLOUDINARY_VIDEO_PATTERN = re.compile(
    r"^https?://res\.cloudinary\.com/[^/]+/video/upload/.+$"
)


def is_youtube_url(value):
    """Rekeni ni nala ya YouTube (watch?v=, youtu.be/, au embed/)."""
    if not isinstance(value, str) or not value:
        return False
    return any(re.search(p, value) for p in _YOUTUBE_PATTERNS)


def is_cloudinary_video_url(value):
    """Rekeni ni nala ya video ya Cloudinary."""
    if not isinstance(value, str) or not value:
        return False
    return bool(_CLOUDINARY_VIDEO_PATTERN.match(value.strip()))


def normalize_trailer_url(value):
    """
    Kubadilisha nala ya YouTube (watch?v=... au youtu.be/...) kuwa
    embed URL sahihi (https://www.youtube.com/embed/<VIDEO_ID>).
    Cloudinary URL na nyongeza zingine hushogwa kama vilevile.
    Raha ValueError ikiwa URL haitakiwi.
    """
    if not isinstance(value, str):
        raise ValueError("Trailer URL must be a string.")
    value = value.strip()
    if not value:
        return value
    for pattern in _YOUTUBE_PATTERNS:
        match = re.search(pattern, value)
        if match:
            video_id = match.group(1)
            return f"{YOUTUBE_EMBED_BASE}{video_id}"
    if is_cloudinary_video_url(value):
        return value
    # Auwe URL nyingine za video (mp4 https itakuwa sawa kwa mteja)
    if re.fullmatch(r"https?://[^\s]{1,2000}", value):
        return value
    raise ValueError(
        "Trailer URL must be a YouTube link (watch?v=..., youtu.be/..., or embed/...) "
        "or a Cloudinary video URL."
    )


STARTER_MOVIES = [
    ("neon-horizon", "Neon Horizon", "Sci-Fi", 2025, 128, 9.2,
     "In a city of the future, a pilot uncovers a secret that could change humanity's destiny.", "", "", 1),
    ("silent-echo", "The Silent Echo", "Thriller", 2024, 116, 8.8,
     "A detective returns home to solve the mystery of a sound heard every night.", "", "", 0),
    ("wild-pursuit", "Wild Pursuit", "Action", 2025, 104, 8.5,
     "A dangerous journey through uncharted wilderness becomes a fight to save a family.", "", "", 0),
    ("paper-moons", "Paper Moons", "Drama", 2024, 121, 9.0,
     "Two strangers meet and find a fresh start in a coastal town.", "", "", 0),
    ("laugh-track", "Laugh Track", "Comedy", 2023, 97, 8.1,
     "Three friends try to open a comedy club before their building is sold.", "", "", 0),
    ("blue-hour", "The Blue Hour", "Romance", 2025, 110, 8.7,
     "A letter lost for many years brings two hearts together in a seaside town.", "", "", 0),
]
LEGACY_STARTER_DESCRIPTIONS = [
    ("neon-horizon", "Katika jiji la kesho, rubani mmoja anagundua siri inayoweza kubadili mustakabali wa binadamu."),
    ("silent-echo", "Mpelelezi anarudi nyumbani kufumbua fumbo la sauti inayosikika kila usiku."),
    ("wild-pursuit", "Safari ya hatari kupitia pori lisilojulikana inageuka kuwa mapambano ya kuokoa familia."),
    ("paper-moons", "Watu wawili wasiowafahamu wanakutana na kuanza upya katika mji wa pwani."),
    ("laugh-track", "Marafiki watatu wanajaribu kufungua klabu ya vichekesho kabla ya nyumba yao kuuzwa."),
    ("blue-hour", "Barua iliyopotea kwa miaka mingi inaunganisha mioyo miwili katika mji wa bahari."),
]


def connect_db():
    connection = sqlite3.connect(DB_PATH, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def initialize_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    with connect_db() as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS movies (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL COLLATE NOCASE UNIQUE,
                genre TEXT NOT NULL,
                year INTEGER NOT NULL,
                duration INTEGER NOT NULL,
                rating REAL NOT NULL,
                description TEXT NOT NULL,
                image TEXT NOT NULL DEFAULT '',
                trailer TEXT NOT NULL DEFAULT '',
                featured INTEGER NOT NULL DEFAULT 0
            )
        """)
        movie_columns = {row["name"] for row in connection.execute("PRAGMA table_info(movies)")}
        if "trailer" not in movie_columns:
            connection.execute("ALTER TABLE movies ADD COLUMN trailer TEXT NOT NULL DEFAULT ''")
        if "genres" not in movie_columns:
            connection.execute("ALTER TABLE movies ADD COLUMN genres TEXT NOT NULL DEFAULT '[]'")
        if "trailer_url" not in movie_columns:
            connection.execute("ALTER TABLE movies ADD COLUMN trailer_url TEXT NOT NULL DEFAULT ''")
        if "content_type" not in movie_columns:
            connection.execute("ALTER TABLE movies ADD COLUMN content_type TEXT NOT NULL DEFAULT 'movie'")
        for row in connection.execute("SELECT id, genre FROM movies WHERE genres = '[]'").fetchall():
            genres = [genre.strip() for genre in row["genre"].split(",") if genre.strip()]
            connection.execute(
                "UPDATE movies SET genres = ? WHERE id = ?",
                (json.dumps(genres, ensure_ascii=False), row["id"]),
            )
        connection.execute("""
            CREATE TABLE IF NOT EXISTS accounts (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                phone TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                password_salt TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                movie_id TEXT NOT NULL,
                movie_title TEXT NOT NULL,
                customer TEXT NOT NULL,
                phone TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                customer_id TEXT REFERENCES accounts(id)
            )
        """)
        order_columns = {row["name"] for row in connection.execute("PRAGMA table_info(orders)")}
        if "customer_id" not in order_columns:
            connection.execute("ALTER TABLE orders ADD COLUMN customer_id TEXT REFERENCES accounts(id)")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id TEXT NOT NULL REFERENCES accounts(id),
                sender TEXT NOT NULL CHECK(sender IN ('customer', 'admin', 'bot')),
                content TEXT NOT NULL,
                created_at TEXT NOT NULL,
                seen_by_admin INTEGER NOT NULL DEFAULT 0
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS presence (
                customer_id TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
                last_seen TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS app_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        seeded = connection.execute(
            "SELECT value FROM app_meta WHERE key = 'starter_movies_seeded'"
        ).fetchone()
        if seeded is None:
            if connection.execute("SELECT COUNT(*) FROM movies").fetchone()[0] == 0:
                connection.executemany(
                    """INSERT INTO movies
                       (id, title, genre, year, duration, rating, description, image, trailer, featured)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    STARTER_MOVIES,
                )
            connection.execute(
                "INSERT INTO app_meta (key, value) VALUES ('starter_movies_seeded', 'true')"
            )
        for movie_id, description in LEGACY_STARTER_DESCRIPTIONS:
            connection.execute(
                "UPDATE movies SET description = ? WHERE id = ? AND description = ?",
                (next(movie[6] for movie in STARTER_MOVIES if movie[0] == movie_id), movie_id, description),
            )


def migrate_default_data():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if not os.environ.get("MOVIE_DB_PATH") and LEGACY_DB_PATH.exists() and not DB_PATH.exists():
        with sqlite3.connect(LEGACY_DB_PATH) as source, sqlite3.connect(DB_PATH) as destination:
            source.backup(destination)
    if not os.environ.get("MOVIE_UPLOAD_DIR") and LEGACY_UPLOAD_DIR.is_dir() and not UPLOAD_DIR.exists():
        shutil.copytree(LEGACY_UPLOAD_DIR, UPLOAD_DIR)


def movie_dict(row):
    movie = dict(row)
    movie["featured"] = bool(movie["featured"])
    try:
        genres = json.loads(movie.get("genres", "[]"))
    except (TypeError, json.JSONDecodeError):
        genres = []
    if not isinstance(genres, list) or not all(isinstance(genre, str) for genre in genres):
        genres = []
    if not genres:
        genres = [genre.strip() for genre in movie.get("genre", "").split(",") if genre.strip()]
    movie["genres"] = genres
    movie["contentType"] = movie.pop("content_type", "movie")
    raw_trailer = movie.get("trailer_url", "") or movie.get("trailer", "")
    if raw_trailer and is_youtube_url(raw_trailer):
        movie["trailerUrl"] = normalize_trailer_url(raw_trailer)
    else:
        movie["trailerUrl"] = raw_trailer
    if movie["contentType"] == "series":
        movie["duration"] = None
    return movie


MP4_CONTAINERS = {
    b"moov", b"trak", b"mdia", b"minf", b"stbl",
    b"edts", b"dinf", b"mvex", b"udta", b"meta",
}


def mp4_boxes(data, start, end):
    boxes = []
    position = start
    while position + 8 <= end:
        size = int.from_bytes(data[position:position + 4], "big")
        kind = bytes(data[position + 4:position + 8])
        header_size = 8
        if size == 1:
            if position + 16 > end:
                raise ValueError("The MP4 contains a truncated extended-size box.")
            size = int.from_bytes(data[position + 8:position + 16], "big")
            header_size = 16
        elif size == 0:
            size = end - position
        if size < header_size or position + size > end:
            raise ValueError("The MP4 contains an invalid box size.")
        boxes.append((kind, position, position + size, header_size))
        position += size
    if position != end:
        raise ValueError("The MP4 contains incomplete box data.")
    return boxes


def shift_mp4_chunk_offsets(data, start, end, amount, media_ranges):
    found_offsets = 0
    for kind, box_start, box_end, header_size in mp4_boxes(data, start, end):
        payload_start = box_start + header_size
        if kind in MP4_CONTAINERS:
            child_start = payload_start + (4 if kind == b"meta" else 0)
            found_offsets += shift_mp4_chunk_offsets(data, child_start, box_end, amount, media_ranges)
        elif kind in (b"stco", b"co64"):
            if box_end - payload_start < 8:
                raise ValueError("The MP4 contains an incomplete chunk-offset table.")
            count = int.from_bytes(data[payload_start + 4:payload_start + 8], "big")
            offset_size = 4 if kind == b"stco" else 8
            table_start = payload_start + 8
            if table_start + count * offset_size != box_end:
                raise ValueError("The MP4 contains an invalid chunk-offset table.")
            max_offset = (1 << (offset_size * 8)) - 1
            for index in range(count):
                position = table_start + index * offset_size
                offset = int.from_bytes(data[position:position + offset_size], "big")
                if not any(media_start <= offset < media_end for media_start, media_end in media_ranges):
                    raise ValueError("An MP4 chunk offset does not point inside media data.")
                if offset + amount > max_offset:
                    raise ValueError("An MP4 chunk offset cannot be safely relocated.")
                data[position:position + offset_size] = (offset + amount).to_bytes(offset_size, "big")
            found_offsets += count
    return found_offsets


def faststart_mp4(data):
    top_level = mp4_boxes(data, 0, len(data))
    moov_boxes = [box for box in top_level if box[0] == b"moov"]
    media_boxes = [box for box in top_level if box[0] == b"mdat"]
    if len(moov_boxes) != 1 or not media_boxes or not any(box[0] == b"ftyp" for box in top_level):
        raise ValueError("This MP4 does not have a supported movie or media-data box.")

    _, moov_start, moov_end, moov_header = moov_boxes[0]
    first_media_start = min(box[1] for box in media_boxes)
    if moov_start < first_media_start:
        return data
    if any(box[0] == b"moof" for box in top_level):
        raise ValueError("Fragmented MP4 files cannot be safely relocated.")

    moov = bytearray(data[moov_start:moov_end])
    media_ranges = [(start + header, end) for _, start, end, header in media_boxes]
    chunk_count = shift_mp4_chunk_offsets(
        moov, moov_header, len(moov), len(moov), media_ranges
    )
    if not chunk_count:
        raise ValueError("The MP4 has no chunk offsets to safely relocate.")

    insertion_point = first_media_start
    relocated = data[:insertion_point] + moov + data[insertion_point:moov_start] + data[moov_end:]
    return relocated


def faststart_mp4_file(path):
    original = path.read_bytes()
    optimized = faststart_mp4(original)
    if optimized is original:
        return False
    temporary_path = path.with_name(f".{path.name}.{secrets.token_hex(8)}.tmp")
    try:
        temporary_path.write_bytes(optimized)
        os.chmod(temporary_path, path.stat().st_mode & 0o777)
        os.replace(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)
    return True


def optimize_existing_trailers():
    with connect_db() as connection:
        trailers = connection.execute(
            "SELECT DISTINCT trailer FROM movies WHERE trailer LIKE '/uploads/%.mp4'"
        ).fetchall()
    for row in trailers:
        filename = unquote(row["trailer"][len("/uploads/"):])
        if not re.fullmatch(r"[a-f0-9]{32}\.mp4", filename):
            continue
        path = UPLOAD_DIR / filename
        try:
            if faststart_mp4_file(path):
                print(f"Optimized MP4 for web streaming: {filename}")
        except (OSError, ValueError) as error:
            print(f"Could not optimize trailer {filename}: {error}")


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )
    return salt.hex(), digest.hex()


WELCOME_MESSAGE = (
    "Welcome to Master of Movie! Tell us how we can help, "
    "or send your question to our support team."
)


def faq_answer(message, has_seen_welcome=False):
    text = re.sub(r"[^\w\s]", " ", message.casefold())
    words = set(text.split())
    if words.intersection({"booking", "book", "oda", "kuagiza", "kununua", "reservation", "reserve"}):
        return "To book, open a movie and select “Book”. If you need more help, our team can assist you here."
    if words.intersection({"bei", "gharama", "malipo", "price", "prices", "cost", "payment", "payments", "pesa"}):
        return "For pricing and payment information, send us a message here and our team will help."
    if words.intersection({"movie", "movies", "filamu", "film", "films", "trailer", "trailers", "trela", "mfululizo", "series"}):
        return "New movies and trailers are added to the Movies page. Send us a movie title if you have a question about it."
    if words.intersection({"asante", "shukrani", "thanks", "thank"}) or "thank you" in text:
        return "You’re welcome! If you have another question, just send us a message."
    greetings = {"habari", "hello", "hi", "hey", "mambo", "niaje", "vipi", "shikamoo", "salama", "sasa"}
    if words.intersection(greetings) or "za sasa hivi" in text:
        if not has_seen_welcome:
            return WELCOME_MESSAGE
        return "Hello again! How can I help you today?"
    return "Thanks for your message. It has been saved and sent to our team, who will reply here soon."


class MovieHandler(BaseHTTPRequestHandler):
    server_version = "MasterOfMovieAPI/2.0"
    static_files = {
        "/": ("frontend/index.html", "text/html; charset=utf-8"),
        "/index.html": ("index.html", "text/html; charset=utf-8"),
        "/admin.html": ("admin.html", "text/html; charset=utf-8"),
        "/frontend": ("frontend/index.html", "text/html; charset=utf-8"),
        "/frontend/": ("frontend/index.html", "text/html; charset=utf-8"),
        "/frontend/index.html": ("frontend/index.html", "text/html; charset=utf-8"),
        "/frontend/movies.html": ("frontend/movies.html", "text/html; charset=utf-8"),
        "/frontend/login.html": ("frontend/login.html", "text/html; charset=utf-8"),
        "/frontend/dashboard.html": ("frontend/dashboard.html", "text/html; charset=utf-8"),
        "/frontend/bookings.html": ("frontend/bookings.html", "text/html; charset=utf-8"),
        "/frontend/booking.html": ("frontend/booking.html", "text/html; charset=utf-8"),
        "/frontend/support.html": ("frontend/support.html", "text/html; charset=utf-8"),
        "/frontend/app.js": ("frontend/app.js", "text/javascript; charset=utf-8"),
        "/frontend/styles.css": ("frontend/styles.css", "text/css; charset=utf-8"),
        "/frontend/ui.js": ("frontend/ui.js", "text/javascript; charset=utf-8"),
        "/admin": ("admin/index.html", "text/html; charset=utf-8"),
        "/admin/": ("admin/login.html", "text/html; charset=utf-8"),
        "/admin/index.html": ("admin/index.html", "text/html; charset=utf-8"),
        "/admin/login.html": ("admin/login.html", "text/html; charset=utf-8"),
        "/admin/dashboard.html": ("admin/dashboard.html", "text/html; charset=utf-8"),
        "/admin/movies.html": ("admin/movies.html", "text/html; charset=utf-8"),
        "/admin/bookings.html": ("admin/bookings.html", "text/html; charset=utf-8"),
        "/admin/messages.html": ("admin/messages.html", "text/html; charset=utf-8"),
        "/admin/online.html": ("admin/online.html", "text/html; charset=utf-8"),
        "/admin/app.js": ("admin/app.js", "text/javascript; charset=utf-8"),
        "/admin/styles.css": ("admin/styles.css", "text/css; charset=utf-8"),
        "/admin/ui.js": ("admin/ui.js", "text/javascript; charset=utf-8"),
        "/styles.css": ("styles.css", "text/css; charset=utf-8"),
    }

    def _origin(self):
        return self.headers.get("Origin", "").rstrip("/")

    def _send_json(self, status, payload):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if self._origin() in ALLOWED_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", self._origin())
            self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Upload-Name")
            self.send_header("Access-Control-Max-Age", "600")
            self.send_header("Vary", "Origin")
        self.end_headers()
        self.wfile.write(body)

    def _check_origin(self):
        origin = self._origin()
        if origin and origin not in ALLOWED_ORIGINS:
            self._send_json(403, {"error": "This website is not allowed to access the server."})
            return False
        return True

    def _read_json(self, max_length=128 * 1024):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise ValueError("The request length is invalid.") from error
        if length < 1 or length > max_length:
            raise ValueError("The request data is missing or exceeds the maximum allowed size.")
        try:
            payload = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise ValueError("The submitted data is not valid JSON.") from error
        if not isinstance(payload, dict):
            raise ValueError("The submitted data has an invalid format.")
        return payload

    def _session(self):
        scheme, _, token = self.headers.get("Authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not token:
            return None
        now = datetime.now(timezone.utc)
        with SESSIONS_LOCK:
            session = SESSIONS.get(token)
            if session is None:
                return None
            if session["expires"] <= now:
                SESSIONS.pop(token, None)
                return None
            return dict(session)

    def _require_role(self, role):
        session = self._session()
        if session and session["role"] == role:
            return session
        self._send_json(401, {"error": "Please sign in to your account first."})
        return None

    def _read_body(self, max_length):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise ValueError("The file size is invalid.") from error
        if length < 1 or length > max_length:
            raise ValueError("The file is missing or exceeds the maximum allowed size.")
        return self.rfile.read(length)

    def _static_response(self, path, head_only=False):
        media_file = None
        if path.startswith("/uploads/"):
            filename = unquote(path[len("/uploads/"):])
            if not re.fullmatch(r"[a-f0-9]{32}\.(?:jpg|png|webp|gif|mp4|webm|mov)", filename):
                return False
            file_path = UPLOAD_DIR / filename
            try:
                media_file = file_path.open("rb")
                size = os.fstat(media_file.fileno()).st_size
            except OSError:
                return False
            content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        else:
            entry = self.static_files.get(path)
            if not entry:
                return False
            relative_path, content_type = entry
            try:
                body = (ROOT / relative_path).read_bytes()
            except OSError:
                return False
            size = len(body)

        start = 0
        end = size - 1
        status = 200
        range_header = self.headers.get("Range", "")
        if content_type.startswith("video/") and range_header:
            match = re.fullmatch(r"bytes=(\d*)-(\d*)", range_header.strip())
            if not match or (not match.group(1) and not match.group(2)):
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Accept-Ranges", "bytes")
                self.end_headers()
                if media_file:
                    media_file.close()
                return True
            if match.group(1):
                start = int(match.group(1))
                end = int(match.group(2)) if match.group(2) else end
            else:
                suffix_length = int(match.group(2))
                if suffix_length:
                    start = max(size - suffix_length, 0)
            if start >= size or end < start:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Accept-Ranges", "bytes")
                self.end_headers()
                if media_file:
                    media_file.close()
                return True
            end = min(end, size - 1)
            status = 206

        content_length = end - start + 1 if size else 0
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(content_length))
        self.send_header("X-Content-Type-Options", "nosniff")
        if content_type.startswith("video/"):
            self.send_header("Accept-Ranges", "bytes")
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if not head_only:
            if media_file:
                media_file.seek(start)
                remaining = content_length
                while remaining:
                    chunk = media_file.read(min(64 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
            elif status == 206:
                self.wfile.write(body[start:end + 1])
            else:
                self.wfile.write(body)
        if media_file:
            media_file.close()
        return True

    def do_HEAD(self):
        if not self._static_response(urlsplit(self.path).path, head_only=True):
            self.send_error(404)

    def do_OPTIONS(self):
        if not self._check_origin():
            return
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", self._origin())
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Upload-Name")
        self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Vary", "Origin")
        self.end_headers()

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in ("/frontend", "/admin"):
            self.send_response(301)
            self.send_header("Location", f"{path}/")
            self.end_headers()
            return
        if path == "/api/health":
            self._send_json(200, {"status": "ok"})
            return
        if path == "/api/movies":
            try:
                with connect_db() as connection:
                    rows = connection.execute(
                        "SELECT * FROM movies ORDER BY featured DESC, year DESC, title COLLATE NOCASE"
                    ).fetchall()
                self._send_json(200, {"movies": [movie_dict(row) for row in rows]})
            except sqlite3.Error:
                self._send_json(500, {"error": "Could not read movies from the database."})
            return
        if path == "/api/me":
            session = self._require_role("customer")
            if not session:
                return
            with connect_db() as connection:
                account = connection.execute(
                    "SELECT id, name, email, phone FROM accounts WHERE id = ?",
                    (session["user_id"],),
                ).fetchone()
            if not account:
                self._send_json(401, {"error": "Account not found. Please sign in again."})
                return
            self._send_json(200, {"user": dict(account)})
            return
        if path == "/api/orders/mine":
            session = self._require_role("customer")
            if not session:
                return
            with connect_db() as connection:
                rows = connection.execute(
                    """SELECT id, movie_id AS movieId, movie_title AS movieTitle,
                              customer, phone, quantity, created_at AS date
                       FROM orders WHERE customer_id = ? ORDER BY id DESC LIMIT 100""",
                    (session["user_id"],),
                ).fetchall()
            self._send_json(200, {"orders": [dict(row) for row in rows]})
            return
        if path == "/api/chat/messages":
            session = self._require_role("customer")
            if not session:
                return
            with connect_db() as connection:
                rows = connection.execute(
                    """SELECT id, sender, content, created_at AS date
                       FROM messages WHERE customer_id = ? ORDER BY id ASC LIMIT 200""",
                    (session["user_id"],),
                ).fetchall()
            self._send_json(200, {"messages": [dict(row) for row in rows]})
            return
        if path == "/api/admin/orders":
            if not self._require_role("admin"):
                return
            with connect_db() as connection:
                rows = connection.execute(
                    """SELECT id, movie_id AS movieId, movie_title AS movieTitle,
                              customer, phone, quantity, created_at AS date
                       FROM orders ORDER BY id DESC LIMIT 200"""
                ).fetchall()
            self._send_json(200, {"orders": [dict(row) for row in rows]})
            return
        if path == "/api/admin/online":
            if not self._require_role("admin"):
                return
            cutoff = (datetime.now(timezone.utc) - timedelta(seconds=ONLINE_WINDOW_SECONDS)).isoformat()
            with connect_db() as connection:
                rows = connection.execute(
                    """SELECT a.id, a.name, a.email, a.phone, p.last_seen AS lastSeen
                       FROM presence p JOIN accounts a ON a.id = p.customer_id
                       WHERE p.last_seen >= ? ORDER BY p.last_seen DESC""",
                    (cutoff,),
                ).fetchall()
            self._send_json(200, {"customers": [dict(row) for row in rows]})
            return
        if path == "/api/admin/messages":
            if not self._require_role("admin"):
                return
            with connect_db() as connection:
                rows = connection.execute(
                    """SELECT m.id, m.customer_id AS customerId, a.name AS customerName,
                              m.sender, m.content, m.created_at AS date, m.seen_by_admin AS seen
                       FROM messages m JOIN accounts a ON a.id = m.customer_id
                       ORDER BY m.id DESC LIMIT 300"""
                ).fetchall()
            self._send_json(200, {"messages": [dict(row) for row in rows]})
            return
        if self._static_response(path):
            return
        self._send_json(404, {"error": "The page or API endpoint was not found."})

    def do_POST(self):
        if not self._check_origin():
            return
        path = urlsplit(self.path).path
        if path == "/api/admin/uploads":
            if not self._require_role("admin"):
                return
            content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            suffix = ALLOWED_UPLOADS.get(content_type)
            if not suffix:
                self._send_json(415, {"error": "Unsupported file type. Use a JPEG, PNG, WebP or GIF image, or an MP4, WebM or MOV video."})
                return
            try:
                body = self._read_body(MAX_UPLOAD_BYTES)
            except ValueError as error:
                self._send_json(400, {"error": str(error)})
                return
            if content_type.startswith("image/") and not body.startswith(
                (b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n", b"GIF87a", b"GIF89a", b"RIFF")
            ):
                self._send_json(415, {"error": "The file content does not match the selected image type."})
                return
            if content_type == "video/mp4" and b"ftyp" not in body[:64]:
                self._send_json(415, {"error": "This does not appear to be a valid MP4 video."})
                return
            if content_type == "video/mp4":
                try:
                    body = faststart_mp4(body)
                except ValueError as error:
                    self._send_json(415, {"error": f"This MP4 cannot be prepared for smooth web playback: {error}"})
                    return
            filename = f"{secrets.token_hex(16)}{suffix}"
            try:
                (UPLOAD_DIR / filename).write_bytes(body)
            except OSError:
                self._send_json(500, {"error": "Could not save the file."})
                return
            self._send_json(201, {
                "url": f"/uploads/{filename}",
                "name": self.headers.get("X-Upload-Name", "")[:120],
                "size": len(body),
            })
            return

        try:
            payload = self._read_json()
        except ValueError as error:
            self._send_json(400, {"error": str(error)})
            return

        if path in ("/api/auth/register", "/api/auth/login"):
            self._customer_auth(path, payload)
            return
        if path == "/api/admin/login":
            self._admin_login(payload)
            return
        if path in ("/api/auth/logout", "/api/admin/logout"):
            authorization = self.headers.get("Authorization", "")
            _, _, token = authorization.partition(" ")
            with SESSIONS_LOCK:
                session = SESSIONS.pop(token, None)
            if session and session["role"] == "customer":
                with connect_db() as connection:
                    connection.execute("DELETE FROM presence WHERE customer_id = ?", (session["user_id"],))
            self._send_json(200, {"ok": True})
            return
        if path == "/api/presence":
            session = self._require_role("customer")
            if not session:
                return
            with connect_db() as connection:
                connection.execute(
                    """INSERT INTO presence(customer_id, last_seen) VALUES (?, ?)
                       ON CONFLICT(customer_id) DO UPDATE SET last_seen = excluded.last_seen""",
                    (session["user_id"], now_iso()),
                )
            self._send_json(200, {"ok": True})
            return
        if path == "/api/orders":
            session = self._require_role("customer")
            if not session:
                return
            movie_id = payload.get("movieId")
            quantity = payload.get("quantity")
            if not isinstance(movie_id, str) or not movie_id:
                self._send_json(400, {"error": "Select a movie to book."})
                return
            if type(quantity) is not int or quantity not in (1, 2, 3):
                self._send_json(400, {"error": "The number of copies is invalid."})
                return
            with connect_db() as connection:
                movie = connection.execute(
                    "SELECT id, title FROM movies WHERE id = ?", (movie_id,)
                ).fetchone()
                customer = connection.execute(
                    "SELECT name, phone FROM accounts WHERE id = ?", (session["user_id"],)
                ).fetchone()
                if movie is None:
                    self._send_json(404, {"error": "This movie is no longer available."})
                    return
                cursor = connection.execute(
                    """INSERT INTO orders
                       (movie_id, movie_title, customer, phone, quantity, created_at, customer_id)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (movie["id"], movie["title"], customer["name"], customer["phone"],
                     quantity, now_iso(), session["user_id"]),
                )
            self._send_json(201, {"ok": True, "orderId": cursor.lastrowid})
            return
        if path == "/api/chat/messages":
            session = self._require_role("customer")
            if not session:
                return
            content = payload.get("content")
            content = content.strip() if isinstance(content, str) else ""
            if not 1 <= len(content) <= 1000:
                self._send_json(400, {"error": "Messages must contain between 1 and 1,000 characters."})
                return
            now = now_iso()
            with connect_db() as connection:
                has_seen_welcome = connection.execute(
                    """SELECT 1 FROM messages
                       WHERE customer_id = ? AND sender = 'bot' AND content = ?
                       LIMIT 1""",
                    (session["user_id"], WELCOME_MESSAGE),
                ).fetchone() is not None
                response = faq_answer(content, has_seen_welcome)
                connection.execute(
                    "INSERT INTO messages(customer_id, sender, content, created_at) VALUES (?, 'customer', ?, ?)",
                    (session["user_id"], content, now),
                )
                connection.execute(
                    "INSERT INTO messages(customer_id, sender, content, created_at) VALUES (?, 'bot', ?, ?)",
                    (session["user_id"], response, now_iso()),
                )
            self._send_json(201, {"ok": True, "answer": response})
            return
        if path == "/api/admin/messages/reply":
            session = self._require_role("admin")
            if not session:
                return
            customer_id = payload.get("customerId")
            content = payload.get("content")
            content = content.strip() if isinstance(content, str) else ""
            if not isinstance(customer_id, str) or not customer_id or not 1 <= len(content) <= 1000:
                self._send_json(400, {"error": "Select a customer and enter a message between 1 and 1,000 characters."})
                return
            with connect_db() as connection:
                account = connection.execute("SELECT id FROM accounts WHERE id = ?", (customer_id,)).fetchone()
                if not account:
                    self._send_json(404, {"error": "This customer was not found."})
                    return
                connection.execute(
                    "INSERT INTO messages(customer_id, sender, content, created_at) VALUES (?, 'admin', ?, ?)",
                    (customer_id, content, now_iso()),
                )
                connection.execute(
                    "UPDATE messages SET seen_by_admin = 1 WHERE customer_id = ?",
                    (customer_id,),
                )
            self._send_json(201, {"ok": True})
            return
        if path == "/api/admin/messages/read":
            session = self._require_role("admin")
            if not session:
                return
            customer_id = payload.get("customerId")
            if not isinstance(customer_id, str) or not customer_id:
                self._send_json(400, {"error": "Select a customer conversation."})
                return
            with connect_db() as connection:
                connection.execute(
                    """UPDATE messages SET seen_by_admin = 1
                       WHERE customer_id = ? AND sender = 'customer'""",
                    (customer_id,),
                )
            self._send_json(200, {"ok": True})
            return
        if path == "/api/admin/movies":
            if not self._require_role("admin"):
                return
            self._create_movie(payload)
            return
        self._send_json(404, {"error": "The API endpoint was not found."})

    def _customer_auth(self, path, payload):
        email = payload.get("email")
        password = payload.get("password")
        if not isinstance(email, str) or not isinstance(password, str):
            self._send_json(400, {"error": "Enter your email address and password."})
            return
        email = email.strip().lower()
        if not re.fullmatch(r"[^@\s]{1,100}@[^@\s]{1,100}\.[^@\s]{2,30}", email):
            self._send_json(400, {"error": "Enter a valid email address."})
            return
        if not 8 <= len(password) <= 128:
            self._send_json(400, {"error": "The password must contain 8 to 128 characters."})
            return
        if path.endswith("/register"):
            name = payload.get("name")
            phone = payload.get("phone")
            name = name.strip() if isinstance(name, str) else ""
            phone = phone.strip() if isinstance(phone, str) else ""
            if not 1 <= len(name) <= 80:
                self._send_json(400, {"error": "The name must contain 1 to 80 characters."})
                return
            if not re.fullmatch(r"[0-9+() -]{7,20}", phone):
                self._send_json(400, {"error": "Enter a valid phone number."})
                return
            salt, password_hash = hash_password(password)
            user_id = secrets.token_urlsafe(18)
            try:
                with connect_db() as connection:
                    connection.execute(
                        """INSERT INTO accounts(id, name, email, phone, password_hash, password_salt, created_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?)""",
                        (user_id, name, email, phone, password_hash, salt, now_iso()),
                    )
            except sqlite3.IntegrityError:
                self._send_json(409, {"error": "This email address is already registered. Please sign in."})
                return
        else:
            with connect_db() as connection:
                account = connection.execute(
                    "SELECT id, name, email, phone, password_hash, password_salt FROM accounts WHERE email = ?",
                    (email,),
                ).fetchone()
            if not account:
                self._send_json(401, {"error": "The email address or password is incorrect."})
                return
            _, supplied_hash = hash_password(password, bytes.fromhex(account["password_salt"]))
            if not hmac.compare_digest(supplied_hash, account["password_hash"]):
                self._send_json(401, {"error": "The email address or password is incorrect."})
                return
            user_id = account["id"]
        with connect_db() as connection:
            account = connection.execute(
                "SELECT id, name, email, phone FROM accounts WHERE id = ?", (user_id,)
            ).fetchone()
        token = secrets.token_urlsafe(32)
        with SESSIONS_LOCK:
            SESSIONS[token] = {
                "role": "customer", "user_id": user_id,
                "expires": datetime.now(timezone.utc) + SESSION_LIFETIME,
            }
        self._send_json(200, {"token": token, "user": dict(account)})

    def _admin_login(self, payload):
        if not ADMIN_PASSWORD:
            self._send_json(503, {"error": "The admin password is not configured. Set MOVIE_ADMIN_PASSWORD or create the local Admin password file."})
            return
        supplied = payload.get("password")
        if not isinstance(supplied, str) or not hmac.compare_digest(supplied, ADMIN_PASSWORD):
            self._send_json(401, {"error": "The password is incorrect."})
            return
        token = secrets.token_urlsafe(32)
        with SESSIONS_LOCK:
            SESSIONS[token] = {
                "role": "admin", "user_id": "admin",
                "expires": datetime.now(timezone.utc) + SESSION_LIFETIME,
            }
        self._send_json(200, {"token": token, "expiresIn": int(SESSION_LIFETIME.total_seconds())})

    def _create_movie(self, payload):
        title = payload.get("title")
        genre = payload.get("genre")
        genres = payload.get("genres", [genre] if isinstance(genre, str) else [])
        content_type = payload.get("contentType", "movie")
        description = payload.get("description")
        image = payload.get("image", "")
        trailer = payload.get("trailer", "")
        trailer_url = payload.get("trailerUrl", "")
        if not isinstance(trailer_url, str):
            self._send_json(400, {"error": "The trailer URL must have the correct format."})
            return
        if not all(isinstance(value, str) for value in (title, genre, description, image, trailer)):
            self._send_json(400, {"error": "Title, genre, description, poster and trailer must have the correct format."})
            return
        title = title.strip()
        description = description.strip()
        if not 1 <= len(title) <= 60:
            self._send_json(400, {"error": "The movie title must contain 1 to 60 characters."})
            return
        if not isinstance(genres, list) or not 1 <= len(genres) <= 10 or not all(isinstance(item, str) for item in genres):
            self._send_json(400, {"error": "Select between 1 and 10 movie genres."})
            return
        genres = list(dict.fromkeys(item.strip() for item in genres))
        if any(not 1 <= len(item) <= 40 or not re.fullmatch(r"[\w &+.'-]+", item, re.UNICODE) for item in genres):
            self._send_json(400, {"error": "Each genre must contain 1 to 40 letters, numbers or basic punctuation."})
            return
        if content_type not in ("movie", "series"):
            self._send_json(400, {"error": "Select whether this title is a movie or a series."})
            return
        if not 1 <= len(description) <= 240:
            self._send_json(400, {"error": "The movie description must contain 1 to 240 characters."})
            return
        year, duration, rating = payload.get("year"), payload.get("duration"), payload.get("rating")
        if type(year) is not int or not 1900 <= year <= 2099:
            self._send_json(400, {"error": "Enter a valid movie year."})
            return
        if content_type == "movie" and (type(duration) is not int or not 1 <= duration <= 999):
            self._send_json(400, {"error": "Movie duration must be between 1 and 999 minutes."})
            return
        if content_type == "series":
            duration = 0
        if type(rating) not in (int, float) or not 1 <= rating <= 10:
            self._send_json(400, {"error": "The rating must be between 1 and 10."})
            return
        if any(value and not (value.startswith("/uploads/") or re.fullmatch(r"https?://[^\s]{1,2000}", value))
               for value in (image, trailer)):
            self._send_json(400, {"error": "The poster and trailer file must be uploaded files or valid HTTP(S) links."})
            return
        if trailer_url and not (
            is_youtube_url(trailer_url) or is_cloudinary_video_url(trailer_url)
            or re.fullmatch(r"https?://[^\s]{1,2000}", trailer_url)
        ):
            self._send_json(400, {"error": "The trailer URL must be a YouTube link, Cloudinary video URL, or a valid HTTP(S) link."})
            return
        if trailer_url:
            trailer_url = normalize_trailer_url(trailer_url)
        movie_id = secrets.token_urlsafe(12)
        genre = ", ".join(genres)
        try:
            with connect_db() as connection:
                connection.execute(
                    """INSERT INTO movies
                       (id, title, genre, genres, content_type, year, duration, rating,
                        description, image, trailer, trailer_url, featured)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)""",
                    (movie_id, title, genre, json.dumps(genres, ensure_ascii=False), content_type,
                     year, duration, float(rating), description, image, trailer, trailer_url),
                )
        except sqlite3.IntegrityError:
            self._send_json(409, {"error": "A movie with this title already exists."})
            return
        except sqlite3.Error:
            self._send_json(500, {"error": "Could not save the movie. Please try again."})
            return
        self._send_json(201, {"ok": True, "movieId": movie_id})

    def do_DELETE(self):
        if not self._check_origin():
            return
        path = urlsplit(self.path).path
        movie_prefix = "/api/admin/movies/"
        upload_prefix = "/api/admin/uploads/"
        if not path.startswith((movie_prefix, upload_prefix)):
            self._send_json(404, {"error": "The API endpoint was not found."})
            return
        if not self._require_role("admin"):
            return
        if path.startswith(upload_prefix):
            filename = unquote(path[len(upload_prefix):])
            if not re.fullmatch(r"[a-f0-9]{32}\.(?:jpg|png|webp|gif|mp4|webm|mov)", filename):
                self._send_json(400, {"error": "The file identifier is invalid."})
                return
            try:
                (UPLOAD_DIR / filename).unlink()
            except FileNotFoundError:
                self._send_json(404, {"error": "File not found."})
                return
            except OSError:
                self._send_json(500, {"error": "Could not delete the file."})
                return
            self._send_json(200, {"ok": True})
            return
        movie_id = unquote(path[len(movie_prefix):])
        if not movie_id or "/" in movie_id:
            self._send_json(400, {"error": "The movie identifier is invalid."})
            return
        try:
            with connect_db() as connection:
                movie = connection.execute(
                    "SELECT image, trailer FROM movies WHERE id = ?", (movie_id,)
                ).fetchone()
                if movie is None:
                    self._send_json(404, {"error": "Movie not found."})
                    return
                connection.execute("DELETE FROM movies WHERE id = ?", (movie_id,))
            for url in (movie["image"], movie["trailer"]):
                if url.startswith("/uploads/"):
                    filename = url.rsplit("/", 1)[-1]
                    if re.fullmatch(r"[a-f0-9]{32}\.(?:jpg|png|webp|gif|mp4|webm|mov)", filename):
                        try:
                            (UPLOAD_DIR / filename).unlink(missing_ok=True)
                        except OSError:
                            self.log_error("Could not remove uploaded file %s", filename)
        except sqlite3.Error:
            self._send_json(500, {"error": "Could not delete the movie. Please try again."})
            return
        self._send_json(200, {"ok": True})

    def log_error(self, message, *args):
        print(message % args)


def main():
    migrate_default_data()
    initialize_db()
    optimize_existing_trailers()
    server = ThreadingHTTPServer((HOST, PORT), MovieHandler)
    print(f"Master of Movie API listening at http://{HOST}:{PORT}")
    print(f"Customer site: http://{HOST}:{PORT}/frontend/")
    print(f"Admin site:    http://{HOST}:{PORT}/admin/")
    server.serve_forever()


if __name__ == "__main__":
    main()
