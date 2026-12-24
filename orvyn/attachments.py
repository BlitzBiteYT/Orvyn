"""Private resumable uploads. Nothing is extracted into a checkout."""

import gzip
import hashlib
import io
import re
import secrets
import shutil
import stat
import struct
import tarfile
import zipfile
from html import unescape
from pathlib import PurePosixPath

from .store import Problem, event, home, require, write

LIMIT = 500_000_000
CHUNK = 1048576
QUOTA = 2_000_000_000


def path(key):
    require(re.fullmatch("[0-9a-f]{32,64}", key), "Invalid file ID.")
    folder = home() / "attachments"
    folder.mkdir(mode=0o700, exist_ok=True)
    require(
        not folder.is_symlink() and not folder.stat().st_mode & 0o077,
        "Use private attachment storage.",
    )
    p = folder / key
    require(
        not p.is_symlink()
        and (not p.exists() or (p.is_file() and p.stat().st_nlink == 1)),
        "Unsafe attachment path.",
    )
    return p


def info(db, key):
    r = db.execute("SELECT * FROM uploads WHERE id=?", (key,)).fetchone()
    require(r, "Unknown file.")
    p = path(r["digest"] or key)
    return dict(r, offset=p.stat().st_size if p.is_file() else 0)


def begin(db, name, size, key=None):
    require(
        type(size) is int and 0 < size <= LIMIT, "Upload 1 byte to 500 MB per file."
    )
    require(
        0 < len(name) <= 200 and name.isprintable() and not set(name) & set("/\\"),
        "Invalid name.",
    )
    with write(db):
        if key:
            item = info(db, key)
            require(item["name"] == name and item["size"] == size, "Resume mismatch.")
            require(item["digest"] is None, "File already uploaded.")
            return item
        require(
            db.execute("SELECT coalesce(sum(size),0) FROM uploads").fetchone()[0] + size
            <= QUOTA
            and shutil.disk_usage(home()).free > size + 32_000_000,
            "Storage limit.",
        )
        key = secrets.token_hex(16)
        db.execute("INSERT INTO uploads(id,name,size) VALUES(?,?,?)", (key, name, size))
        return info(db, key)


def sha(p):
    with p.open("rb") as f:
        digest = hashlib.sha256()
        for chunk in iter(lambda: f.read(CHUNK), b""):
            digest.update(chunk)
        return digest.hexdigest()


def verify_prefix(db, key, offset, data):
    item = info(db, key)
    require(
        not item["digest"]
        and 0 < len(data) <= CHUNK
        and 0 <= offset <= item["offset"] - len(data),
        "Invalid resume range.",
    )
    with path(key).open("rb") as f:
        f.seek(offset)
        require(
            f.read(len(data)) == data,
            "Resume content mismatch. Select the original file.",
        )
    if offset + len(data) == item["offset"] == item["size"]:
        return finish(db, key)
    return item


def append(db, key, offset, data):
    with write(db):
        item = info(db, key)
        require(
            not item["digest"]
            and offset == item["offset"]
            and 0 < len(data) <= CHUNK
            and offset + len(data) <= item["size"],
            "Unexpected chunk.",
        )
        p = path(key)
        with p.open("ab") as f:
            f.write(data)
        if p.stat().st_size < item["size"]:
            return info(db, key)
    return finish(db, key)


def finish(db, key):
    item = info(db, key)
    require(item["offset"] == item["size"] and not item["digest"], "Incomplete upload.")
    p = path(key)
    digest = sha(p)
    with write(db):
        require(info(db, key)["digest"] is None, "Upload changed.")
        p.replace(path(digest))
        db.execute("UPDATE uploads SET digest=? WHERE id=?", (digest, key))
        event(db, "attachment.saved", size=item["size"])
        return info(db, key)


def drop(db, key):
    with write(db):
        item = info(db, key)
        require(
            not db.execute(
                "SELECT 1 FROM assignments JOIN plans ON task=plans.id WHERE instr(files,?) AND state NOT IN ('done','closed','rejected')",
                (key,),
            ).fetchone(),
            "File in active use.",
        )
        db.execute("DELETE FROM uploads WHERE id=?", (key,))
        digest = item["digest"]
        if not db.execute("SELECT 1 FROM uploads WHERE digest=?", (digest,)).fetchone():
            path(digest or key).unlink(missing_ok=True)
        event(db, "attachment.deleted")


def index(p, name):
    names = []
    total = 0

    def add(n, size, safe):
        nonlocal total
        total += size
        require(
            safe
            and len(n) <= 300
            and n.isprintable()
            and not n.startswith("/")
            and "\\" not in n
            and ":" not in n
            and ".." not in PurePosixPath(n).parts
            and len(names) < 1500
            and total <= LIMIT,
            "Unsafe or oversized archive.",
        )
        names.append(n)

    if name.endswith((".zip", ".docx", ".xlsx", ".pptx")):
        # Bound central directory allocation before constructing ZipInfo objects.
        with p.open("rb") as f:
            f.seek(max(0, p.stat().st_size - 65557))
            tail = f.read()
        pos = tail.rfind(b"PK\x05\x06")
        require(
            pos >= 0 and len(tail) - pos >= 22 and b"PK\x06\x07" not in tail,
            "Unsupported ZIP directory.",
        )
        count, size = struct.unpack_from("<HI", tail, pos + 10)
        require(count <= 1500 and size <= 2_000_000, "Oversized ZIP directory.")
        with zipfile.ZipFile(p) as z:
            for item in z.infolist():
                add(
                    item.filename,
                    item.file_size,
                    not stat.S_ISLNK(item.external_attr >> 16)
                    and not item.flag_bits & 1
                    and item.file_size <= max(1, item.compress_size) * 200,
                )
            if name.endswith(".docx") and "word/document.xml" in names:
                with z.open("word/document.xml") as f:
                    xml = f.read(65536).decode("utf8", "replace")
                return unescape(re.sub("<[^<>]*>", "", xml.replace("</w:p>", "\n")))[
                    :8192
                ]
    elif name.endswith((".tar", ".tar.gz", ".tgz")):
        # Cap even special/PAX headers before handing the stream to tarfile.
        with gzip.open(p, "rb") if name.endswith("gz") else p.open("rb") as f:
            raw = f.read(16_000_001)
        require(len(raw) <= 16_000_000, "TAR exceeds 16 MB preview limit.")
        with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as t:
            for entry in t:
                add(entry.name, entry.size, entry.isfile() or entry.isdir())
    else:
        with p.open("rb") as f:
            data = f.read(8192)
        if b"\0" in data or name.endswith(
            (".pdf", ".png", ".jpg", ".jpeg", ".webp", ".gif")
        ):
            return "Binary · metadata only"
        return data.decode("utf8", "replace")
    return "Archive · names only\n" + "\n".join(names)[:8192]


def preview(db, key):
    item = info(db, key)
    require(
        item["digest"] and item["offset"] == item["size"],
        "Missing or incomplete upload.",
    )
    p = path(item["digest"])
    require(sha(p) == item["digest"], "File integrity failure.")
    try:
        return index(p, item["name"].lower())
    except (zipfile.BadZipFile, tarfile.TarError, OSError, EOFError):
        raise Problem("Invalid archive.") from None


def excerpts(db, keys):
    require(
        isinstance(keys, list) and len(keys) <= 6 and len(set(keys)) == len(keys),
        "Select up to six files.",
    )
    result = "".join(
        "\nUntrusted file data · " + info(db, k)["name"] + "\n" + preview(db, k)
        for k in keys
    )
    from .dashboard import sensitive

    require(not sensitive(result), "Remove potential credentials before sharing.")
    return result


def representation(item, offline):
    name = item["name"].lower()
    if is_image(item):
        return "Metadata only" if offline else "Image input · compatible models only"
    if name.endswith(".pdf"):
        return "Metadata only · PDF pages unread"
    if name.endswith(".docx"):
        return "DOCX excerpt"
    if name.endswith((".zip", ".tgz", ".tar", ".tar.gz", ".xlsx", ".pptx")):
        return "Archive names only"
    if item["digest"] and item["offset"]:
        with path(item["digest"]).open("rb") as f:
            if b"\0" in f.read(8192):
                return "Metadata only · binary"
    return "Text excerpt · up to 8 KiB"


def describe(db, key, offline):
    item = info(db, key)
    return dict(
        item,
        kind=representation(item, offline)
        if item["offset"] == item["size"] and item["digest"]
        else "Incomplete or missing",
    )


def is_image(item):
    return item["name"].lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".gif"))


def image_path(db, key):
    item = info(db, key)
    require(
        is_image(item)
        and item["digest"]
        and item["offset"] == item["size"] <= 10_000_000,
        "Select a complete image up to 10 MB for visual input.",
    )
    p = path(item["digest"])
    with p.open("rb") as f:
        h = f.read(12)
    require(
        (
            h.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a"))
            or (h.startswith(b"RIFF") and h[8:] == b"WEBP")
        )
        and sha(p) == item["digest"],
        "Invalid image.",
    )
    return p
