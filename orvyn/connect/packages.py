"""Verify optional publisher envelopes and stage a data-only package in memory."""

import base64
import json
import os
import stat
from pathlib import Path

from .. import operations
from ..develop import encode
from ..store import Problem, require, unique_fields
from . import library


def verify(envelope):
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError as exc:
        raise Problem("Install the Connect extra for signed packages.") from exc
    require(
        set(envelope) == {"format", "publisher", "license", "manifest", "signature"}
        and envelope["format"] == "orvyn-1",
        "Invalid publisher envelope.",
    )
    name = library.label(envelope["publisher"])
    library.label(envelope["license"])
    path = Path(os.environ.get("ORVYN_CONNECT_PUBLISHERS", ""))
    require(
        path.is_absolute() and not path.is_symlink(),
        "Configure the local publisher keyring.",
    )
    with os.fdopen(
        os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as stream:
        info = os.fstat(stream.fileno())
        require(
            stat.S_ISREG(info.st_mode)
            and info.st_uid == os.getuid()
            and not info.st_mode & 0o022
            and info.st_size <= 65536,
            "Use an owner-controlled keyring.",
        )
        keys = json.loads(stream.read(65537), object_pairs_hook=unique_fields)
    require(name in keys, "Untrusted publisher.")
    body = {k: v for k, v in envelope.items() if k != "signature"}
    try:
        pub = Ed25519PublicKey.from_public_bytes(
            base64.b64decode(keys[name], validate=True)
        )
        pub.verify(
            base64.b64decode(envelope["signature"], validate=True),
            encode(body).encode(),
        )
    except Exception as exc:
        raise Problem("Invalid publisher signature.") from exc
    return {
        "publisher": name,
        "key_id": library.key(keys[name]),
        "license": body["license"],
    }


def stage(db, raw):
    require(
        isinstance(raw, str) and len(raw.encode()) <= 16384,
        "Choose a package up to 16 KiB.",
    )
    incoming = (
        None
        if raw.startswith("---\n")
        else json.loads(raw, object_pairs_hook=unique_fields)
    )
    trust = None
    if isinstance(incoming, dict) and "signature" in incoming:
        trust = verify(incoming)
        raw_manifest = encode(incoming["manifest"])
    else:
        raw_manifest = raw
    kind, spec = library.parse(raw_manifest)
    name = spec.get("id", spec["name"])
    pin = library.key(spec)
    signer = operations.setting(db, "cx_signer_" + kind + "_" + name)
    require(
        not signer or (trust and signer == trust["key_id"]),
        "A pinned publisher must sign the update.",
    )
    if kind == "plugin":
        row = db.execute(
            "SELECT manifest FROM plugins WHERE name=?", (name,)
        ).fetchone()
    else:
        row = db.execute(
            "SELECT body FROM cx_packages WHERE kind=? AND name=? ORDER BY created DESC,rowid DESC LIMIT 1",
            (kind, name),
        ).fetchone()
    old = json.loads(row[0]) if row else {}
    changes = {
        k: {"previous": old.get(k), "next": spec.get(k)}
        for k in sorted(old.keys() | spec.keys())
        if old.get(k) != spec.get(k)
    }
    return {
        "kind": kind,
        "digest": pin,
        "trust": trust or "Unverified local package",
        "manifest": spec,
        "changes": changes,
        "dependencies": library.dependencies(db, spec) if kind == "skill" else {},
        "compatibility": "Data format 1",
        "executes_code": False,
    }


def activate(db, raw, expected=None):
    staged = stage(db, raw)
    trust = staged["trust"]
    spec = staged["manifest"]
    if expected:
        require(
            library.key(staged) == expected,
            "Package or installed version changed. Preview again.",
        )
    if isinstance(trust, dict):
        name = spec.get("id", spec["name"])
        operations.save(db, "cx_signer_" + staged["kind"] + "_" + name, trust["key_id"])
        operations.save(db, "cx_signed_" + staged["digest"], raw)
    return library.install(db, encode(spec))


def version(db, pin):
    row = db.execute(
        "SELECT body FROM cx_packages WHERE digest=? AND kind='plugin'", (pin,)
    ).fetchone()
    require(
        row and library.key(json.loads(row[0])) == pin, "Missing or changed version."
    )
    raw = operations.setting(db, "cx_signed_" + pin, row[0])
    require(stage(db, raw)["digest"] == pin, "Invalid rollback package.")
    return raw


def trusted(db, pin):
    """Validate the original signed manifest against the current keyring."""
    raw = operations.setting(db, "cx_signed_" + pin)
    if raw is None:
        return
    envelope = json.loads(raw, object_pairs_hook=unique_fields)
    trust = verify(envelope)
    kind, spec = library.parse(encode(envelope["manifest"]))
    name = spec.get("id", spec["name"])
    require(
        library.key(spec) == pin
        and operations.setting(db, "cx_signer_" + kind + "_" + name) == trust["key_id"],
        "Package trust changed.",
    )


def catalog(db, source):
    """An owner-selected static feed of signed packages. No install hooks."""
    from . import adapters

    require(adapters.enabled("CATALOG"), "Catalog refresh disabled.")
    if source.startswith("https://"):
        adapters.online(db)
        payload = adapters.request(*adapters.endpoint(source))
    else:
        path = Path(source)
        require(
            path.is_file() and not path.is_symlink() and path.stat().st_size <= 524288,
            "Choose a local catalog up to 512 KiB.",
        )
        payload = json.loads(path.read_bytes(), object_pairs_hook=unique_fields)
    require(
        type(payload) is list and len(payload) <= 100,
        "Use an array of at most 100 signed releases.",
    )
    entries = {}
    for entry in payload:
        raw = encode(entry)
        require(len(raw.encode()) <= 16384, "Package exceeds 16 KiB.")
        trust = verify(entry)
        kind, spec = library.parse(encode(entry["manifest"]))
        ident = spec.get("id", spec["name"])
        pin = library.key(spec)
        require(
            pin not in entries
            and not any(
                (x["name"], x["version"], x["kind"]) == (ident, spec["version"], kind)
                for x in entries.values()
            ),
            "Conflicting catalog entries.",
        )
        entries[pin] = {
            **trust,
            "name": ident,
            "kind": kind,
            "version": spec["version"],
            "digest": pin,
            "raw": raw,
            "dependencies": spec.get("dependencies", []),
        }
    return list(entries.values())


def listings(db):
    for item in operations.setting(db, "cx_catalog", []):
        try:
            entry = json.loads(item["raw"], object_pairs_hook=unique_fields)
            trust = verify(entry)
            kind, spec = library.parse(encode(entry["manifest"]))
            pin = library.key(spec)
            require(
                pin == item["digest"] and trust["key_id"] == item["key_id"],
                "Invalid listing.",
            )
            yield {
                **trust,
                "raw": item["raw"],
                "kind": kind,
                "name": spec.get("id", spec["name"]),
                "version": spec["version"],
                "digest": pin,
                "dependencies": spec.get("dependencies", []),
            }
        except (ValueError, Problem, OSError, TypeError, KeyError):
            continue
