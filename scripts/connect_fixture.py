"""Exercise data-only examples against a temporary project without a provider."""

import json
from pathlib import Path
from unittest.mock import patch

from orvyn import plugins
from orvyn.connect import adapters, library, packages
from tests.test_connect import Connect


def main():
    folder = Path(__file__).resolve().parents[1] / "examples" / "connect"
    fixture = Connect()
    try:
        fixture.setUp()
        with patch(
            "socket.getaddrinfo", side_effect=AssertionError("Unexpected network")
        ):
            for filename in ("SKILL.md", "queue.json"):
                raw = (folder / filename).read_text()
                result = packages.stage(fixture.db, raw)
                fixture.change("install", raw=raw, review=library.key(result))
                print(result["kind"], result["digest"])
            row = fixture.db.execute(
                "SELECT * FROM plugins WHERE name='queue-summary'"
            ).fetchone()
            print(plugins.run(fixture.db, row))
            example = json.loads((folder / "read-only.json").read_text())
            with patch.object(
                adapters, "request", return_value=example["fixture"]
            ) as get:
                print(
                    adapters.read(example, "fixture", example["tool"], example["args"])
                )
                get.assert_called_once_with("example.org", "/status", "fixture")
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    main()
