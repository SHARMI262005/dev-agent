"""
SQLite database layer for AI DevOps Agent.
Stores servers, deployments, credentials, domains, audit logs.
"""
import sqlite3
import json
import os
from datetime import datetime
from contextlib import contextmanager

DB_PATH = os.getenv("DEVOPS_DB", "devops_agent.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS servers (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    host        TEXT NOT NULL,
    port        INTEGER NOT NULL DEFAULT 22,
    username    TEXT NOT NULL,
    auth_type   TEXT NOT NULL DEFAULT 'password',
    password    TEXT,
    ssh_key     TEXT,
    tags        TEXT DEFAULT '[]',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS deployments (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id       INTEGER REFERENCES servers(id),
    app_name        TEXT NOT NULL,
    app_type        TEXT NOT NULL DEFAULT 'docker',
    image_or_path   TEXT,
    host_port       INTEGER,
    container_port  INTEGER DEFAULT 8000,
    domain          TEXT,
    env_vars        TEXT DEFAULT '{}',
    status          TEXT NOT NULL DEFAULT 'pending',
    deploy_method   TEXT DEFAULT 'docker',
    git_repo        TEXT,
    git_branch      TEXT DEFAULT 'main',
    nginx_config    TEXT,
    extra_config    TEXT DEFAULT '{}',
    deployed_at     TEXT,
    stopped_at      TEXT,
    logs            TEXT DEFAULT '',
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS deployment_history (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    deployment_id   INTEGER REFERENCES deployments(id),
    action          TEXT NOT NULL,
    image_tag       TEXT,
    status          TEXT,
    logs            TEXT DEFAULT '',
    performed_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS domains (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    domain      TEXT NOT NULL UNIQUE,
    server_id   INTEGER REFERENCES servers(id),
    deployment_id INTEGER REFERENCES deployments(id),
    ssl_enabled INTEGER DEFAULT 0,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS credentials (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    type        TEXT NOT NULL,
    endpoint    TEXT,
    username    TEXT,
    password    TEXT,
    token       TEXT,
    extra       TEXT DEFAULT '{}',
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    event       TEXT NOT NULL,
    entity_type TEXT,
    entity_id   INTEGER,
    user        TEXT DEFAULT 'agent',
    data        TEXT DEFAULT '{}',
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS metrics_cache (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id   INTEGER REFERENCES servers(id),
    cpu_pct     REAL,
    ram_pct     REAL,
    ram_used_mb REAL,
    ram_total_mb REAL,
    disk_pct    REAL,
    load_avg    TEXT,
    uptime      TEXT,
    recorded_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS database_profiles (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    app_name    TEXT,
    server_id   INTEGER REFERENCES servers(id),
    db_engine   TEXT NOT NULL DEFAULT 'postgresql',
    db_name     TEXT NOT NULL,
    db_username TEXT NOT NULL,
    db_password TEXT,
    db_host     TEXT NOT NULL DEFAULT 'localhost',
    db_port     INTEGER NOT NULL DEFAULT 5432,
    is_active   INTEGER DEFAULT 1,
    last_connection_status TEXT,
    last_connection_message TEXT,
    last_connection_test TEXT,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS backup_schedules (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id  INTEGER REFERENCES database_profiles(id),
    interval_days INTEGER NOT NULL DEFAULT 1,
    is_active   INTEGER DEFAULT 1,
    last_run_at TEXT,
    next_run_at TEXT,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS backup_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id  INTEGER REFERENCES database_profiles(id),
    server_id   INTEGER REFERENCES servers(id),
    db_name     TEXT NOT NULL,
    backup_path TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'success',
    file_size_mb REAL DEFAULT 0,
    duration_sec REAL DEFAULT 0,
    log_output  TEXT DEFAULT '',
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS k8s_clusters (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    description TEXT,
    api_server  TEXT NOT NULL,
    kubeconfig_path TEXT,
    namespace   TEXT NOT NULL DEFAULT 'default',
    is_active   INTEGER DEFAULT 1,
    last_tested_at TEXT,
    status      TEXT DEFAULT 'pending',
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS k8s_deployments (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    cluster_id      INTEGER REFERENCES k8s_clusters(id),
    app_name        TEXT NOT NULL,
    docker_image    TEXT NOT NULL,
    image_tag       TEXT DEFAULT 'latest',
    container_port  INTEGER DEFAULT 80,
    service_port    INTEGER DEFAULT 80,
    replicas        INTEGER DEFAULT 1,
    ingress_host    TEXT,
    enable_ingress  INTEGER DEFAULT 0,
    status          TEXT DEFAULT 'deployed',
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_groups (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    description TEXT,
    role        TEXT NOT NULL DEFAULT 'DEVELOPER',
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS access_grants (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id    INTEGER REFERENCES user_groups(id),
    server_id   INTEGER REFERENCES servers(id),
    environment TEXT NOT NULL DEFAULT 'Production',
    role        TEXT NOT NULL DEFAULT 'DEVELOPER',
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS server_commands (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    server_id   INTEGER REFERENCES servers(id),
    command     TEXT NOT NULL,
    exit_code   INTEGER,
    output      TEXT,
    executed_by TEXT DEFAULT 'admin',
    executed_at TEXT NOT NULL
);
"""


@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    with get_db() as conn:
        conn.executescript(SCHEMA)


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


# ── Servers ────────────────────────────────────────────────────────────────────

def add_server(name, host, port, username, auth_type, password=None, ssh_key=None, tags=None):
    with get_db() as conn:
        conn.execute(
            """INSERT INTO servers (name,host,port,username,auth_type,password,ssh_key,tags,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (name, host, int(port), username, auth_type, password, ssh_key,
             json.dumps(tags or []), now_iso(), now_iso())
        )
    return get_server_by_name(name)


def get_all_servers():
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM servers ORDER BY created_at DESC").fetchall()
        return [dict(r) for r in rows]


def get_server_by_id(sid):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM servers WHERE id=?", (sid,)).fetchone()
        return dict(row) if row else None


def get_server_by_name(name):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM servers WHERE name=?", (name,)).fetchone()
        return dict(row) if row else None


def delete_server(sid):
    with get_db() as conn:
        conn.execute("DELETE FROM servers WHERE id=?", (sid,))


def update_server(sid, **kwargs):
    kwargs["updated_at"] = now_iso()
    fields = ", ".join(f"{k}=?" for k in kwargs)
    vals = list(kwargs.values()) + [sid]
    with get_db() as conn:
        conn.execute(f"UPDATE servers SET {fields} WHERE id=?", vals)


# ── Deployments ───────────────────────────────────────────────────────────────

def create_deployment(server_id, app_name, app_type, image_or_path=None,
                      host_port=None, container_port=8000, domain=None,
                      env_vars=None, deploy_method="docker", git_repo=None,
                      git_branch="main", nginx_config=None, extra_config=None,
                      status="running"):
    with get_db() as conn:
        cur = conn.execute(
            """INSERT INTO deployments
               (server_id,app_name,app_type,image_or_path,host_port,container_port,
                domain,env_vars,status,deploy_method,git_repo,git_branch,
                nginx_config,extra_config,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (server_id, app_name, app_type, image_or_path, host_port, container_port,
             domain, json.dumps(env_vars or {}), status, deploy_method, git_repo,
             git_branch, nginx_config, json.dumps(extra_config or {}), now_iso())
        )
        return cur.lastrowid


def get_deployment(did):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM deployments WHERE id=?", (did,)).fetchone()
        return dict(row) if row else None


def get_all_deployments(limit=100):
    with get_db() as conn:
        rows = conn.execute(
            "SELECT d.*, s.name as server_name, s.host FROM deployments d "
            "LEFT JOIN servers s ON d.server_id=s.id "
            "ORDER BY d.created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]


def update_deployment_status(did, status, logs=None, deployed_at=None):
    with get_db() as conn:
        if logs is not None:
            conn.execute(
                "UPDATE deployments SET status=?, logs=?, deployed_at=? WHERE id=?",
                (status, logs, deployed_at or now_iso(), did)
            )
        else:
            conn.execute("UPDATE deployments SET status=? WHERE id=?", (status, did))


def append_deployment_log(did, text):
    with get_db() as conn:
        conn.execute(
            "UPDATE deployments SET logs = logs || ? WHERE id=?",
            ("\n" + text, did)
        )


def add_deployment_history(did, action, image_tag=None, status=None, logs=""):
    with get_db() as conn:
        conn.execute(
            """INSERT INTO deployment_history (deployment_id,action,image_tag,status,logs,performed_at)
               VALUES (?,?,?,?,?,?)""",
            (did, action, image_tag, status, logs, now_iso())
        )


def get_deployment_history(did):
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM deployment_history WHERE deployment_id=? ORDER BY performed_at DESC",
            (did,)
        ).fetchall()
        return [dict(r) for r in rows]


def delete_deployment(did):
    with get_db() as conn:
        conn.execute("DELETE FROM deployment_history WHERE deployment_id=?", (did,))
        conn.execute("DELETE FROM deployments WHERE id=?", (did,))
        return True


def update_deployment_env(did, env_dict):
    with get_db() as conn:
        conn.execute("UPDATE deployments SET env_vars=? WHERE id=?", (json.dumps(env_dict or {}), did))


def update_deployment_domain(did, domain):
    with get_db() as conn:
        conn.execute("UPDATE deployments SET domain=? WHERE id=?", (domain, did))


def update_deployment_extra(did, extra_dict):
    with get_db() as conn:
        row = conn.execute("SELECT extra_config FROM deployments WHERE id=?", (did,)).fetchone()
        current = {}
        if row and row["extra_config"]:
            try:
                current = json.loads(row["extra_config"])
            except Exception:
                current = {}
        current.update(extra_dict)
        conn.execute("UPDATE deployments SET extra_config=? WHERE id=?", (json.dumps(current), did))


def clear_all_deployments():
    with get_db() as conn:
        conn.execute("DELETE FROM deployment_history")
        conn.execute("DELETE FROM deployments")
        return True


# ── Domains ───────────────────────────────────────────────────────────────────

def add_domain(domain, server_id=None, deployment_id=None, ssl_enabled=False):
    with get_db() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO domains (domain,server_id,deployment_id,ssl_enabled,created_at) VALUES (?,?,?,?,?)",
            (domain, server_id, deployment_id, int(ssl_enabled), now_iso())
        )


def get_all_domains():
    with get_db() as conn:
        rows = conn.execute(
            "SELECT d.*, s.name as server_name FROM domains d LEFT JOIN servers s ON d.server_id=s.id"
        ).fetchall()
        return [dict(r) for r in rows]


# ── Credentials ───────────────────────────────────────────────────────────────

def add_credential(name, cred_type, endpoint=None, username=None, password=None, token=None, extra=None):
    with get_db() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO credentials (name,type,endpoint,username,password,token,extra,created_at)
               VALUES (?,?,?,?,?,?,?,?)""",
            (name, cred_type, endpoint, username, password, token, json.dumps(extra or {}), now_iso())
        )


def get_all_credentials():
    with get_db() as conn:
        rows = conn.execute("SELECT id,name,type,endpoint,username,created_at FROM credentials").fetchall()
        return [dict(r) for r in rows]


def get_credential(name):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM credentials WHERE name=?", (name,)).fetchone()
        return dict(row) if row else None


def delete_credential(cid):
    with get_db() as conn:
        conn.execute("DELETE FROM credentials WHERE id=?", (cid,))


# ── Audit ─────────────────────────────────────────────────────────────────────

def audit(event, entity_type=None, entity_id=None, user="agent", **data):
    with get_db() as conn:
        conn.execute(
            "INSERT INTO audit_log (event,entity_type,entity_id,user,data,created_at) VALUES (?,?,?,?,?,?)",
            (event, entity_type, entity_id, user, json.dumps(data, default=str), now_iso())
        )


def get_audit_log(limit=200):
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM audit_log ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [dict(r) for r in rows]


# ── Metrics ───────────────────────────────────────────────────────────────────

def store_metrics(server_id, cpu_pct, ram_pct, ram_used_mb, ram_total_mb, disk_pct, load_avg, uptime):
    with get_db() as conn:
        conn.execute(
            """INSERT INTO metrics_cache
               (server_id,cpu_pct,ram_pct,ram_used_mb,ram_total_mb,disk_pct,load_avg,uptime,recorded_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (server_id, cpu_pct, ram_pct, ram_used_mb, ram_total_mb, disk_pct, load_avg, uptime, now_iso())
        )
        conn.execute(
            """DELETE FROM metrics_cache WHERE server_id=? AND id NOT IN
               (SELECT id FROM metrics_cache WHERE server_id=? ORDER BY recorded_at DESC LIMIT 1000)""",
            (server_id, server_id)
        )


def get_metrics_history(server_id, limit=60):
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM metrics_cache WHERE server_id=? ORDER BY recorded_at DESC LIMIT ?",
            (server_id, limit)
        ).fetchall()
        return list(reversed([dict(r) for r in rows]))


# ── Database Profiles & Backups (BDMS Feature) ───────────────────────────────

def add_database_profile(db_name, db_engine="postgresql", db_username="postgres", db_password="",
                         db_host="localhost", db_port=5432, app_name=None, server_id=None):
    with get_db() as conn:
        cur = conn.execute(
            """INSERT INTO database_profiles
               (app_name,server_id,db_engine,db_name,db_username,db_password,db_host,db_port,
                is_active,created_at,updated_at)
               VALUES (?,?,?,?,?,?,?,?,1,?,?)""",
            (app_name, server_id, db_engine, db_name, db_username, db_password, db_host, int(db_port),
             now_iso(), now_iso())
        )
        return cur.lastrowid


def get_all_database_profiles():
    with get_db() as conn:
        rows = conn.execute(
            """SELECT p.*, s.name as server_name
               FROM database_profiles p
               LEFT JOIN servers s ON p.server_id=s.id
               ORDER BY p.created_at DESC"""
        ).fetchall()
        return [dict(r) for r in rows]


def get_database_profile(pid):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM database_profiles WHERE id=?", (pid,)).fetchone()
        return dict(row) if row else None


def update_database_profile(pid, **kwargs):
    kwargs["updated_at"] = now_iso()
    fields = ", ".join(f"{k}=?" for k in kwargs)
    vals = list(kwargs.values()) + [pid]
    with get_db() as conn:
        conn.execute(f"UPDATE database_profiles SET {fields} WHERE id=?", vals)


def delete_database_profile(pid):
    with get_db() as conn:
        conn.execute("DELETE FROM database_profiles WHERE id=?", (pid,))


def record_backup(profile_id, server_id, db_name, backup_path, status="success",
                  file_size_mb=0.0, duration_sec=0.0, log_output=""):
    with get_db() as conn:
        cur = conn.execute(
            """INSERT INTO backup_history
               (profile_id,server_id,db_name,backup_path,status,file_size_mb,duration_sec,log_output,created_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (profile_id, server_id, db_name, backup_path, status, file_size_mb, duration_sec, log_output, now_iso())
        )
        return cur.lastrowid


def get_backup_history(limit=50):
    with get_db() as conn:
        rows = conn.execute(
            """SELECT b.*, s.name as server_name
               FROM backup_history b
               LEFT JOIN servers s ON b.server_id=s.id
               ORDER BY b.created_at DESC LIMIT ?""",
            (limit,)
        ).fetchall()
        return [dict(r) for r in rows]


# ── Kubernetes (KubeOps Feature) ──────────────────────────────────────────────

def add_k8s_cluster(name, api_server, kubeconfig_path=None, namespace="default", description=""):
    with get_db() as conn:
        cur = conn.execute(
            """INSERT INTO k8s_clusters (name,description,api_server,kubeconfig_path,namespace,is_active,created_at)
               VALUES (?,?,?,?,?,1,?)""",
            (name, description, api_server, kubeconfig_path, namespace, now_iso())
        )
        return cur.lastrowid


def get_all_k8s_clusters():
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM k8s_clusters ORDER BY created_at DESC").fetchall()
        return [dict(r) for r in rows]


def get_k8s_cluster(cid):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM k8s_clusters WHERE id=?", (cid,)).fetchone()
        return dict(row) if row else None


def update_k8s_cluster(cid, **kwargs):
    fields = ", ".join(f"{k}=?" for k in kwargs)
    vals = list(kwargs.values()) + [cid]
    with get_db() as conn:
        conn.execute(f"UPDATE k8s_clusters SET {fields} WHERE id=?", vals)


def delete_k8s_cluster(cid):
    with get_db() as conn:
        conn.execute("DELETE FROM k8s_clusters WHERE id=?", (cid,))


def add_k8s_deployment(cluster_id, app_name, docker_image, image_tag="latest",
                       container_port=80, service_port=80, replicas=1,
                       ingress_host="", enable_ingress=0, status="deployed"):
    with get_db() as conn:
        cur = conn.execute(
            """INSERT INTO k8s_deployments
               (cluster_id,app_name,docker_image,image_tag,container_port,service_port,
                replicas,ingress_host,enable_ingress,status,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (cluster_id, app_name, docker_image, image_tag, int(container_port), int(service_port),
             int(replicas), ingress_host, int(enable_ingress), status, now_iso())
        )
        return cur.lastrowid


def get_all_k8s_deployments():
    with get_db() as conn:
        rows = conn.execute(
            """SELECT d.*, c.name as cluster_name, c.api_server
               FROM k8s_deployments d
               LEFT JOIN k8s_clusters c ON d.cluster_id=c.id
               ORDER BY d.created_at DESC"""
        ).fetchall()
        return [dict(r) for r in rows]


# ── Access Control & RBAC (BDMS Feature) ──────────────────────────────────────

def add_user_group(name, description="", role="DEVELOPER"):
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO user_groups (name,description,role,created_at) VALUES (?,?,?,?)",
            (name, description, role, now_iso())
        )
        return cur.lastrowid


def get_all_user_groups():
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM user_groups ORDER BY created_at DESC").fetchall()
        return [dict(r) for r in rows]


def delete_user_group(gid):
    with get_db() as conn:
        conn.execute("DELETE FROM user_groups WHERE id=?", (gid,))
        conn.execute("DELETE FROM access_grants WHERE group_id=?", (gid,))


def add_access_grant(group_id, server_id, environment="Production", role="DEVELOPER"):
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO access_grants (group_id,server_id,environment,role,created_at) VALUES (?,?,?,?,?)",
            (group_id, server_id, environment, role, now_iso())
        )
        return cur.lastrowid


def get_all_access_grants():
    with get_db() as conn:
        rows = conn.execute(
            """SELECT a.*, g.name as group_name, s.name as server_name, s.host
               FROM access_grants a
               LEFT JOIN user_groups g ON a.group_id=g.id
               LEFT JOIN servers s ON a.server_id=s.id
               ORDER BY a.created_at DESC"""
        ).fetchall()
        return [dict(r) for r in rows]


def delete_access_grant(aid):
    with get_db() as conn:
        conn.execute("DELETE FROM access_grants WHERE id=?", (aid,))


# ── Server Console & Commands (BDMS Feature) ──────────────────────────────────

def log_server_command(server_id, command, exit_code, output, executed_by="admin"):
    with get_db() as conn:
        conn.execute(
            """INSERT INTO server_commands (server_id,command,exit_code,output,executed_by,executed_at)
               VALUES (?,?,?,?,?,?)""",
            (server_id, command, exit_code, (output or "")[:5000], executed_by, now_iso())
        )


def get_server_commands(server_id=None, limit=50):
    with get_db() as conn:
        if server_id:
            rows = conn.execute(
                """SELECT c.*, s.name as server_name
                   FROM server_commands c
                   LEFT JOIN servers s ON c.server_id=s.id
                   WHERE c.server_id=?
                   ORDER BY c.executed_at DESC LIMIT ?""",
                (server_id, limit)
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT c.*, s.name as server_name
                   FROM server_commands c
                   LEFT JOIN servers s ON c.server_id=s.id
                   ORDER BY c.executed_at DESC LIMIT ?""",
                (limit,)
            ).fetchall()
        return [dict(r) for r in rows]


# Init on import
init_db()

