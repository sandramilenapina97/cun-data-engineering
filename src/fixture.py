class Page:
    links = {}
    def __init__(self, value):
        self.value = value

    def json(self):
        return self.value


def fake(session, url, params):
    if url.endswith("/issues"):
        issue = dict(number=1, title="Pru\x00eba", state="closed" if params.get("since") else "open",
                     created_at="2026-01-01T00:00:00Z", updated_at="2026-01-02T00:00:00Z",
                     user=dict(id=9, login="demo"))
        return Page([issue, dict(issue, number=2, pull_request={})])
    if url.endswith("/commits"):
        return Page([dict(sha="abc", commit=dict(message="inicio", committer=dict(date="2026-01-01T00:00:00Z")))])
    return Page(dict(id=42, size=10))
