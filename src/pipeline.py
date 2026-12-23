import csv
import json
import os
import re
from datetime import timedelta
from pathlib import Path

import psycopg
from google.auth.transport.requests import AuthorizedSession
from google.oauth2.credentials import Credentials

from extract import DATA, SECRET, extract

API = "https://www.googleapis.com/drive/v3/files"
UPLOAD = API.replace("/drive/", "/upload/drive/")


def drive():
    return AuthorizedSession(Credentials.from_authorized_user_file(str(SECRET / "token.json")))


def upload(session, file_id, content, mime):
    result = session.patch(f"{UPLOAD}/{file_id}", params={"uploadType": "media"},
                           headers={"Content-Type": mime}, data=content, timeout=90)
    result.raise_for_status()


def setup():
    from google_auth_oauthlib.flow import InstalledAppFlow
    scope = ["https://www.googleapis.com/auth/drive.file"]
    auth = InstalledAppFlow.from_client_secrets_file(str(SECRET / "client.json"), scope)
    credentials = auth.run_local_server(port=0, prompt="consent")
    (SECRET / "token.json").write_text(credentials.to_json())
    session = drive()
    ids = {}
    for name, mime in [("Github ETL", "application/vnd.google-apps.folder"),
                       ("repositories.json", "application/json"), ("github_summary.csv", "text/csv")]:
        payload = dict(name=name, mimeType=mime)
        if ids:
            payload["parents"] = [ids["Github ETL"]]
        response = session.post(API, json=payload, timeout=60)
        response.raise_for_status()
        ids[name] = response.json()["id"]
    (SECRET / "ids.json").write_text(json.dumps(ids))
    upload(session, ids["repositories.json"], Path("repositories.json").read_bytes(), "application/json")
    print("https://drive.google.com/drive/folders/" + ids["Github ETL"])


def db():
    return psycopg.connect(os.environ["DATABASE_URL"])


def plan(names):
    if not isinstance(names, list) or not names:
        raise ValueError("Se requiere una lista de repositorios")
    jobs = {}
    with db() as conn:
        conn.execute(Path(__file__).with_name("schema.sql").read_text())
        for name in names:
            if not re.fullmatch(r"[a-zA-Z0-9-]+/[a-zA-Z0-9_.-]+", name) or name.split("/")[1] in (".", ".."):
                raise ValueError("Repositorio inválido")
            name = name.lower()
            row = conn.execute("SELECT synced_at FROM repositories WHERE name=%s", (name,)).fetchone()
            since = (row[0] - timedelta(minutes=10)).isoformat() if row and row[0] else None
            jobs[name] = dict(name=name, since=since)
    (DATA / "plan.json").write_text(json.dumps(list(jobs.values())))


def ids():
    return json.loads((SECRET / "ids.json").read_text())


def configure():
    res = drive().get(API + "/" + ids()["repositories.json"], params={"alt": "media"}, timeout=60)
    res.raise_for_status()
    plan(res.json()["repositories"])


def jobs():
    return json.loads((DATA / "plan.json").read_text())


def load():
    for job in jobs():
        folder = DATA / job["name"].replace("/", "@")
        state = json.loads((folder / "state.json").read_text())
        if state["since"] != job["since"]:
            raise ValueError("Lote desactualizado")
        rid = state["id"]
        with db() as conn, conn.cursor() as cur:
            cur.execute("""INSERT INTO repositories VALUES (%s,%s,%s)
                ON CONFLICT(id) DO UPDATE SET name=excluded.name,
                synced_at=greatest(repositories.synced_at,excluded.synced_at)""",
                        (rid, job["name"], state["cutoff"]))
            for kind in ("issues", "commits"):
                cur.execute(f"CREATE TEMP TABLE stage (LIKE {kind}) ON COMMIT DROP")
                authors = {}
                with cur.copy("COPY stage FROM STDIN") as stream:
                    for page in range(state["pages"][kind]):
                        for uid, login, key, *values in json.loads((folder / f"{kind}{page}.json").read_text()):
                            # PostgreSQL text cannot store NUL. Keep the original page unchanged.
                            if kind == "issues":
                                values[0] = values[0].replace("\x00", "")
                            if uid is not None:
                                authors[uid] = login
                            stream.write_row((rid, key, uid, *values))
                cur.executemany("""INSERT INTO authors VALUES (%s,%s)
                    ON CONFLICT(id) DO UPDATE SET login=excluded.login""", list(authors.items()))
                if kind == "issues":
                    cur.execute("""INSERT INTO issues SELECT DISTINCT ON (number) * FROM stage
                        ORDER BY number,updated_at DESC ON CONFLICT(repo_id,number) DO UPDATE
                        SET author_id=excluded.author_id,title=excluded.title,state=excluded.state,
                        updated_at=excluded.updated_at WHERE issues.updated_at<=excluded.updated_at""")
                else:
                    cur.execute("INSERT INTO commits SELECT * FROM stage ON CONFLICT DO NOTHING")
                cur.execute("DROP TABLE stage")


def report():
    names = [j["name"] for j in jobs()]
    with db() as conn:
        rows = conn.execute("SELECT * FROM summary WHERE repository=ANY(%s) ORDER BY repository", (names,)).fetchall()
    if len(rows) != len(names):
        raise ValueError("Faltan repositorios")
    with (DATA / "github_summary.csv").open("w", newline="", encoding="utf-8") as out:
        writer = csv.writer(out)
        writer.writerow(["repository", "issues", "commits"])
        writer.writerows(rows)


def publish():
    upload(drive(), ids()["github_summary.csv"], (DATA / "github_summary.csv").read_bytes(), "text/csv")


if __name__ == "__main__":
    import sys
    actions = dict(setup=setup, configure=configure, extract=extract, load=load, report=report, publish=publish)
    for action in sys.argv[1:]:
        actions[action]()
