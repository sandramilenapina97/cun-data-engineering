import json
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

import requests

DATA = Path(os.getenv("DATA", "data"))
SECRET = Path(os.getenv("SECRET", "secrets"))


def get(session, url, params):
    for attempt in range(7):
        try:
            response = session.get(url, params=params, timeout=(10, 90))
        except requests.RequestException:
            if attempt == 6:
                raise
            time.sleep(2 ** attempt)
            continue
        if response.status_code in (403, 429):
            headers = response.headers
            if headers.get("X-RateLimit-Remaining") == "0":
                wait = max(1, int(headers["X-RateLimit-Reset"]) - time.time() + 3)
            elif response.status_code == 429 or "Retry-After" in headers or "rate limit" in response.text.lower():
                delay = headers.get("Retry-After", "")
                wait = max(1, int(delay)) if delay.isdigit() else 60 * (2 ** attempt)
            else:
                response.raise_for_status()
            print(f"Esperando por cuota: {wait:.0f}s", flush=True)
            time.sleep(wait)
        elif response.status_code >= 500:
            time.sleep(2 ** attempt)
        else:
            response.raise_for_status()
            return response
    raise RuntimeError("Reintentos agotados en GitHub")


def normalize(kind, row):
    if kind == "issues":
        if "pull_request" in row:
            return
        user = row.get("user")
        fields = [row[k] for k in ("number", "title", "state", "created_at", "updated_at")]
    else:
        user = row.get("author")
        commit = row["commit"]
        fields = [row["sha"], commit["committer"]["date"], commit["message"].replace("\x00", "")]
    return [user["id"] if user else None, user["login"] if user else None, *fields]


def checkpoint(marker, state):
    tmp = marker.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as out:
        json.dump(state, out)
        out.flush()
        os.fsync(out.fileno())
    tmp.replace(marker)


def continuation(url, base, rid, kind):
    # A saved link must never forward the PAT outside the original repository.
    parsed = urlsplit(url)
    paths = {urlsplit(base).path + "/" + kind, f"/repositories/{rid}/{kind}"}
    if parsed.scheme != "https" or parsed.netloc != "api.github.com" or parsed.path.lower() not in paths:
        raise ValueError("Enlace de continuación inesperado")
    return url


def recover(folder, state, kind, params):
    page = state.get("resume", {}).get(kind, 0)
    link = state.get("next", {}).get(kind)
    if not page or link:
        return page, link

    # Legacy checkpoints only recorded a page number every ten pages.
    # Keep complete trailing files, but never trust a partially written file.
    if state["since"] is None:
        for _ in range(10):
            try:
                rows = json.loads((folder / f"{kind}{page}.json").read_text())
            except (FileNotFoundError, json.JSONDecodeError, UnicodeDecodeError):
                break
            if not isinstance(rows, list):
                break
            page += 1
    if kind == "issues":
        # GitHub 'since' filters by update, not creation. Every subsequent
        # issue must have been updated at or after its creation timestamp.
        for index in range(page - 1, -1, -1):
            rows = json.loads((folder / f"issues{index}.json").read_text())
            if rows:
                created = datetime.fromisoformat(rows[-1][5])
                floor = (created - timedelta(seconds=1)).isoformat()
                state["created_floor"] = floor
                params["since"] = floor
                break
    else:
        # Commits accept page numbers. Repeat a page at the boundary.
        params["page"] = max(page - 1, 1)
    print("Recuperando lote anterior", kind, page, flush=True)
    return page, None


def extract():
    session = requests.Session()
    token = (SECRET / "github.txt").read_text().strip()
    session.headers.update(Authorization="Bearer " + token, Accept="application/vnd.github+json")
    for job in json.loads((DATA / "plan.json").read_text()):
        name = job["name"]
        base = "https://api.github.com/repos/" + name
        meta = get(session, base, {}).json()
        folder = DATA / name.replace("/", "@")
        folder.mkdir(exist_ok=True)
        marker = folder / "state.json"
        state = json.loads(marker.read_text()) if marker.exists() else {}
        if state.get("since", False) != job["since"] or state.get("id") != meta["id"]:
            marker.unlink(missing_ok=True)
            state = dict(id=meta["id"], since=job["since"],
                         cutoff=datetime.now(timezone.utc).isoformat(), pages={})
        for kind in ("issues", "commits"):
            if kind in state["pages"]:
                continue
            params = dict(per_page=100)
            if kind == "issues":
                params.update(state="all", sort="created", direction="asc")
            if job["since"]:
                params["since"] = job["since"]
            url = base + "/" + kind
            page, link = recover(folder, state, kind, params)
            if link:
                url, params = continuation(link, base, meta["id"], kind), {}
            while url:
                if kind == "commits" and meta["size"] == 0 and not page:
                    probe = session.get(url, params=params, timeout=60)
                    if probe.status_code == 409 and "empty" in probe.text.lower():
                        break
                response = get(session, url, params)
                rows = [v for r in response.json() if (v := normalize(kind, r))]
                if kind == "issues" and state.get("created_floor"):
                    floor = datetime.fromisoformat(state["created_floor"])
                    rows = [row for row in rows if datetime.fromisoformat(row[5]) >= floor]
                link = response.links.get("next", {}).get("url")
                if link:
                    continuation(link, base, meta["id"], kind)
                checkpoint(folder / f"{kind}{page}.json", rows)
                page += 1
                if page % 50 == 0:
                    print(name, kind, page, flush=True)
                url, params = link, {}
                if url:
                    state.setdefault("resume", {})[kind] = page
                    state.setdefault("next", {})[kind] = url
                    checkpoint(marker, state)
            state["pages"][kind] = page
            state.get("resume", {}).pop(kind, None)
            state.get("next", {}).pop(kind, None)
            checkpoint(marker, state)
            print(name, kind, page, flush=True)


if __name__ == "__main__":
    extract()
