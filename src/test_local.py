import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import pgserver
import pipeline as p
import extract as e


from fixture import fake

with tempfile.TemporaryDirectory() as tmp, patch.object(e, "get", fake):
    p.DATA = e.DATA = e.SECRET = Path(tmp)
    (e.SECRET / "github.txt").write_text("demo")
    with pgserver.get_server(Path(tmp) / "pg") as server:
        os.environ["DATABASE_URL"] = server.get_uri()
        for incremental in (False, True):
            p.plan(["Demo/Test", "demo/test"])
            assert bool(p.jobs()[0]["since"]) == incremental
            e.extract()
            p.load()
            p.load()
            p.report()
            with p.db() as conn:
                assert conn.execute("SELECT * FROM summary").fetchall() == [("demo/test", 1, 1)]
                assert conn.execute("SELECT title FROM issues").fetchone()[0] == "Prueba"
                assert conn.execute("SELECT state FROM issues").fetchone()[0] == ("closed" if incremental else "open")
            print((p.DATA / "github_summary.csv").read_text())
