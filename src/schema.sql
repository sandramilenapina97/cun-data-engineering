CREATE TABLE IF NOT EXISTS repositories (
 id bigint PRIMARY KEY, name text UNIQUE NOT NULL, synced_at timestamptz
);
CREATE TABLE IF NOT EXISTS authors (
 id bigint PRIMARY KEY, login text NOT NULL
);
CREATE TABLE IF NOT EXISTS issues (
 repo_id bigint REFERENCES repositories, number bigint,
 author_id bigint REFERENCES authors, title text NOT NULL, state text NOT NULL,
 created_at timestamptz NOT NULL, updated_at timestamptz NOT NULL,
 PRIMARY KEY(repo_id,number)
);
CREATE TABLE IF NOT EXISTS commits (
 repo_id bigint REFERENCES repositories, sha text,
 author_id bigint REFERENCES authors, committed_at timestamptz NOT NULL,
 message text NOT NULL, PRIMARY KEY(repo_id,sha)
);
CREATE OR REPLACE VIEW summary AS
SELECT r.name AS repository,
 (SELECT count(*) FROM issues i WHERE i.repo_id=r.id) AS issues,
 (SELECT count(*) FROM commits c WHERE c.repo_id=r.id) AS commits
FROM repositories r;
