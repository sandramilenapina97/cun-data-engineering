import os
from pathlib import Path
import pgserver
from pipeline import configure, extract, load, report, publish

with pgserver.get_server(Path("data/postgres").resolve()) as server:
    os.environ["DATABASE_URL"] = server.get_uri()
    for step in [configure, extract, load, report, publish]:
        print(step.__name__, flush=True)
        step()
