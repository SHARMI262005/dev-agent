"""
MCP Server — extended tool set for AI DevOps Agent.
Supports: Docker, Nginx, PM2, Systemd, Git clone + deploy, SSH remote exec,
health checks, log streaming, Prometheus scrape, rollback.
"""
import os, json, subprocess, time, urllib.request, urllib.error, socket
from datetime import datetime
from mcp.server.fastmcp import FastMCP

try:
    import paramiko
    HAS_PARAMIKO = True
except ImportError:
    HAS_PARAMIKO = False

mcp = FastMCP("devops-mcp")

# ── Helpers ────────────────────────────────────────────────────────────────────

def run_local(cmd, cwd=None, timeout=300):
    """Run a command locally and return combined stdout+stderr."""
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_ASKPASS"] = ""
    env["GCM_INTERACTIVE"] = "never"
    flags = 0
    if os.name == "nt":
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        p = subprocess.run(
            cmd, capture_output=True, text=True,
            encoding="utf-8", errors="replace",
            timeout=timeout, cwd=cwd,
            stdin=subprocess.DEVNULL, env=env,
            creationflags=flags
        )
        out = (p.stdout or "") + (p.stderr or "")
        return out.strip()[-5000:]
    except subprocess.TimeoutExpired:
        return f"COMMAND TIMEOUT after {timeout}s: {' '.join(str(c) for c in cmd)}"
    except Exception as e:
        return f"COMMAND ERROR: {e}"


def ssh_exec(host, port, username, password=None, key_path=None, command="", timeout=60):
    """Execute a command over SSH and return output."""
    if not HAS_PARAMIKO:
        return "ERROR: paramiko not installed. Run: pip install paramiko"
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    pkey = None
    temp_key_file = None
    try:
        if not key_path and host:
            saved_key = os.path.join(os.path.dirname(__file__), ".saved_keys", f"{host}.pem")
            if os.path.exists(saved_key):
                key_path = saved_key

        if key_path:
            clean_key = str(key_path).strip()
            if clean_key.startswith("-----BEGIN"):
                import io
                for key_cls in (paramiko.RSAKey, paramiko.Ed25519Key, paramiko.ECDSAKey):
                    try:
                        pkey = key_cls.from_private_key(io.StringIO(clean_key))
                        break
                    except Exception:
                        pass
                if not pkey:
                    import tempfile
                    tf = tempfile.NamedTemporaryFile(mode="w", delete=False, suffix=".pem")
                    tf.write(clean_key + "\n")
                    tf.close()
                    temp_key_file = tf.name
                    key_path = temp_key_file

            if pkey:
                client.connect(host, port=int(port), username=username, pkey=pkey, timeout=timeout)
            else:
                client.connect(host, port=int(port), username=username, key_filename=key_path, timeout=timeout)
        else:
            client.connect(host, port=int(port), username=username,
                           password=password, timeout=timeout)
        stdin, stdout, stderr = client.exec_command(command, timeout=timeout)
        out = stdout.read().decode("utf-8", errors="replace")
        err = stderr.read().decode("utf-8", errors="replace")
        return (out + err).strip()[-5000:]
    except Exception as e:
        return f"SSH ERROR: {e}"
    finally:
        try:
            client.close()
        except Exception:
            pass
        if temp_key_file and os.path.exists(temp_key_file):
            try:
                os.remove(temp_key_file)
            except Exception:
                pass


# ── Container / Docker ─────────────────────────────────────────────────────────

@mcp.tool()
def docker_build(path: str, tag: str, build_args: str = "{}") -> str:
    """Build a Docker image. path=Dockerfile dir, tag=image:version, build_args=JSON dict."""
    args_dict = json.loads(build_args) if build_args else {}
    cmd = ["docker", "build", "-t", tag]
    for k, v in args_dict.items():
        cmd += ["--build-arg", f"{k}={v}"]
    cmd.append(path)
    return run_local(cmd)


@mcp.tool()
def docker_run(image: str, name: str, host_port: int, container_port: int = 8000,
               env_vars: str = "{}", network: str = "bridge", volumes: str = "[]") -> str:
    """Run a Docker container. Automatically replaces any existing container with the same name."""
    env = json.loads(env_vars) if env_vars else {}
    vols = json.loads(volumes) if volumes else []
    # Cleanly remove existing container with the same name if present to prevent conflict
    run_local(["docker", "rm", "-f", name])
    # Also free any container that is already holding host_port to avoid port conflict
    try:
        conflicting_ids = subprocess.run(
            ["docker", "ps", "-q", "--filter", f"publish={host_port}"],
            capture_output=True, text=True, timeout=5
        ).stdout.strip().split()
        for cid in conflicting_ids:
            if cid:
                run_local(["docker", "rm", "-f", cid])
    except Exception:
        pass
    cmd = ["docker", "run", "-d", "--restart=unless-stopped",
           "-p", f"{host_port}:{container_port}",
           "--name", name, "--network", network]
    for k, v in env.items():
        cmd += ["-e", f"{k}={v}"]
    for v in vols:
        cmd += ["-v", v]
    cmd.append(image)
    return run_local(cmd)


@mcp.tool()
def docker_logs(name: str, tail: int = 100) -> str:
    """Get container logs. tail=number of lines."""
    return run_local(["docker", "logs", "--tail", str(tail), "--timestamps", name])


@mcp.tool()
def docker_stop(name: str) -> str:
    """Stop and remove a Docker container."""
    return run_local(["docker", "rm", "-f", name])


@mcp.tool()
def docker_ps() -> str:
    """List all running Docker containers with status."""
    return run_local(["docker", "ps", "-a", "--format",
                      "table {{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}"])


@mcp.tool()
def docker_pull(image: str) -> str:
    """Pull a Docker image from a registry."""
    return run_local(["docker", "pull", image])


@mcp.tool()
def docker_stats(name: str) -> str:
    """Get resource usage stats for a container (single snapshot)."""
    return run_local(["docker", "stats", "--no-stream", "--format",
                      "{{.Name}}: CPU={{.CPUPerc}} MEM={{.MemUsage}} NET={{.NetIO}}", name])


@mcp.tool()
def docker_compose_up(compose_file: str, project_name: str = "", detach: bool = True) -> str:
    """Run docker-compose up on a compose file."""
    cmd = ["docker", "compose", "-f", compose_file]
    if project_name:
        cmd += ["-p", project_name]
    cmd.append("up")
    if detach:
        cmd.append("-d")
    return run_local(cmd)


@mcp.tool()
def docker_compose_down(compose_file: str, project_name: str = "") -> str:
    """Run docker-compose down."""
    cmd = ["docker", "compose", "-f", compose_file]
    if project_name:
        cmd += ["-p", project_name]
    cmd.append("down")
    return run_local(cmd)


# ── Nginx ──────────────────────────────────────────────────────────────────────

@mcp.tool()
def nginx_write_config(site_name: str, config_content: str,
                       sites_path: str = "/etc/nginx/sites-available") -> str:
    """Write an Nginx site config file."""
    path = os.path.join(sites_path, site_name)
    try:
        with open(path, "w") as f:
            f.write(config_content)
        return f"Written to {path}"
    except PermissionError:
        # Try with sudo via shell
        import tempfile, shlex
        tmp = tempfile.mktemp(suffix=".conf")
        with open(tmp, "w") as f:
            f.write(config_content)
        out = run_local(["sudo", "cp", tmp, path])
        os.unlink(tmp)
        return f"Written via sudo: {out}"


@mcp.tool()
def nginx_enable_site(site_name: str, sites_available: str = "/etc/nginx/sites-available",
                      sites_enabled: str = "/etc/nginx/sites-enabled") -> str:
    """Enable an Nginx site by creating a symlink."""
    src = os.path.join(sites_available, site_name)
    dst = os.path.join(sites_enabled, site_name)
    return run_local(["sudo", "ln", "-sf", src, dst])


@mcp.tool()
def nginx_reload() -> str:
    """Test and reload Nginx configuration."""
    test = run_local(["sudo", "nginx", "-t"])
    if "successful" in test.lower() or "ok" in test.lower():
        reload_out = run_local(["sudo", "systemctl", "reload", "nginx"])
        return f"Config OK. Reload: {reload_out}"
    return f"Config FAILED:\n{test}"


@mcp.tool()
def nginx_status() -> str:
    """Get Nginx service status."""
    return run_local(["sudo", "systemctl", "status", "nginx", "--no-pager"])


# ── SSH Remote Execution ───────────────────────────────────────────────────────

@mcp.tool()
def ssh_run(host: str, port: int, username: str, command: str,
            password: str = "", key_path: str = "") -> str:
    """Execute a shell command on a remote server via SSH."""
    return ssh_exec(host, port, username,
                    password=password or None,
                    key_path=key_path or None,
                    command=command)


@mcp.tool()
def ssh_docker_run(host: str, port: int, username: str,
                   image: str, name: str, host_port: int,
                   container_port: int = 8000, env_vars: str = "{}",
                   password: str = "", key_path: str = "") -> str:
    """Deploy a Docker container on a remote server via SSH."""
    env = json.loads(env_vars) if env_vars else {}
    env_str = " ".join(f"-e {k}={v}" for k, v in env.items())
    cmd = (f"docker rm -f {name} 2>/dev/null || true && "
           f"docker pull {image} && "
           f"docker run -d --restart=unless-stopped -p {host_port}:{container_port} "
           f"--name {name} {env_str} {image}")
    return ssh_exec(host, port, username,
                    password=password or None,
                    key_path=key_path or None,
                    command=cmd)


@mcp.tool()
def ssh_get_logs(host: str, port: int, username: str, container_name: str,
                 tail: int = 100, password: str = "", key_path: str = "") -> str:
    """Get Docker container logs from a remote server via SSH."""
    cmd = f"docker logs --tail {tail} --timestamps {container_name} 2>&1"
    return ssh_exec(host, port, username,
                    password=password or None,
                    key_path=key_path or None,
                    command=cmd)


@mcp.tool()
def ssh_server_metrics(host: str, port: int, username: str,
                       password: str = "", key_path: str = "") -> str:
    """Get CPU, RAM, disk usage from a remote server via SSH."""
    cmd = (
        "echo '=CPU=' && top -bn1 | grep 'Cpu(s)' | head -1; "
        "echo '=MEM=' && free -m; "
        "echo '=DISK=' && df -h /; "
        "echo '=LOAD=' && cat /proc/loadavg; "
        "echo '=UPTIME=' && uptime"
    )
    return ssh_exec(host, port, username,
                    password=password or None,
                    key_path=key_path or None,
                    command=cmd)


# ── Git Operations ─────────────────────────────────────────────────────────────

@mcp.tool()
def git_clone(repo_url: str, target_dir: str, branch: str = "main",
              token: str = "") -> str:
    """Clone a git repository. Use token for private repos."""
    if token:
        # inject token into HTTPS URL
        repo_url = repo_url.replace("https://", f"https://{token}@")
    if os.path.exists(target_dir):
        return run_local(["git", "pull", "--rebase"], cwd=target_dir)
    return run_local(["git", "clone", "--branch", branch, "--depth", "1", repo_url, target_dir])


@mcp.tool()
def git_info(directory: str) -> str:
    """Get git log and status for a directory."""
    log = run_local(["git", "log", "--oneline", "-10"], cwd=directory)
    status = run_local(["git", "status", "--short"], cwd=directory)
    return f"Log:\n{log}\n\nStatus:\n{status}"


# ── Health Check ───────────────────────────────────────────────────────────────

@mcp.tool()
def health_check(url: str, retries: int = 6, delay: int = 3) -> str:
    """HTTP GET a URL with retries. Returns status code and response snippet."""
    last = ""
    for i in range(retries):
        try:
            with urllib.request.urlopen(url, timeout=8) as r:
                body = r.read().decode("utf-8", errors="replace")[:300]
                return f"OK {r.status}: {body}"
        except urllib.error.HTTPError as e:
            return f"HTTP {e.code}: {e.reason}"
        except Exception as e:
            last = str(e)
            if i < retries - 1:
                time.sleep(delay)
    return f"FAIL after {retries} tries: {last}"


@mcp.tool()
def tcp_check(host: str, port: int, timeout: int = 5) -> str:
    """Check if a TCP port is open on a host."""
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return f"OK: {host}:{port} is reachable"
    except Exception as e:
        return f"FAIL: {host}:{port} not reachable — {e}"


# ── Prometheus ─────────────────────────────────────────────────────────────────

@mcp.tool()
def prometheus_query(prometheus_url: str, query: str) -> str:
    """Execute a PromQL instant query against a Prometheus instance."""
    import urllib.parse
    encoded = urllib.parse.urlencode({"query": query})
    url = f"{prometheus_url.rstrip('/')}/api/v1/query?{encoded}"
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            data = json.loads(r.read())
            if data.get("status") == "success":
                results = data.get("data", {}).get("result", [])
                if not results:
                    return "No data for query"
                lines = []
                for r2 in results[:20]:
                    metric = r2.get("metric", {})
                    val = r2.get("value", [None, "N/A"])[1]
                    lines.append(f"{json.dumps(metric)}: {val}")
                return "\n".join(lines)
            return f"Error: {data}"
    except Exception as e:
        return f"Prometheus query failed: {e}"


@mcp.tool()
def prometheus_targets(prometheus_url: str) -> str:
    """List all Prometheus scrape targets and their health."""
    url = f"{prometheus_url.rstrip('/')}/api/v1/targets"
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            data = json.loads(r.read())
            active = data.get("data", {}).get("activeTargets", [])
            lines = []
            for t in active[:30]:
                lines.append(
                    f"{t.get('labels', {}).get('job', '?')} | "
                    f"{t.get('scrapeUrl', '?')} | {t.get('health', '?')}"
                )
            return "\n".join(lines) or "No targets"
    except Exception as e:
        return f"Failed: {e}"


# ── System / File ──────────────────────────────────────────────────────────────

@mcp.tool()
def read_file(path: str) -> str:
    """Read a file from the local filesystem (max 8000 chars)."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read(8000)
    except Exception as e:
        return f"ERROR: {e}"


@mcp.tool()
def write_file(path: str, content: str) -> str:
    """Write content to a file on the local filesystem."""
    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return f"Wrote {len(content)} chars to {path}"
    except Exception as e:
        return f"ERROR: {e}"


@mcp.tool()
def list_files(path: str) -> str:
    """List files and dirs in a path."""
    try:
        items = os.listdir(path)
        result = []
        for item in sorted(items):
            full = os.path.join(path, item)
            kind = "DIR " if os.path.isdir(full) else "FILE"
            size = os.path.getsize(full) if os.path.isfile(full) else 0
            result.append(f"{kind}  {item}  ({size} bytes)")
        return "\n".join(result) or "(empty)"
    except Exception as e:
        return f"ERROR: {e}"


@mcp.tool()
def local_metrics() -> str:
    """Get local CPU, RAM, and disk usage using system commands."""
    import platform
    if platform.system() == "Windows":
        cpu = run_local(["wmic", "cpu", "get", "loadpercentage"])
        mem = run_local(["wmic", "OS", "get", "FreePhysicalMemory,TotalVisibleMemorySize"])
        return f"CPU:\n{cpu}\nMemory:\n{mem}"
    else:
        return run_local(["sh", "-c",
            "echo '=CPU=' && top -bn1 | grep Cpu; "
            "echo '=MEM=' && free -m; "
            "echo '=DISK=' && df -h /"])


# ── BDMS Enterprise Tools ─────────────────────────────────────────────────────

@mcp.tool()
def db_test_connection(engine: str, host: str, port: int, db_name: str, username: str, password: str = "") -> str:
    """Test database connection for PostgreSQL, MySQL, MSSQL, SQLite, or MongoDB."""
    import bdms_core
    ok, msg = bdms_core.test_db_connection(engine, host, port, db_name, username, password)
    return f"STATUS: {'SUCCESS' if ok else 'FAILED'}\n{msg}"


@mcp.tool()
def db_backup(db_name: str, engine: str = "postgresql", host: str = "localhost",
              port: int = 5432, username: str = "postgres", password: str = "") -> str:
    """Create a database backup snapshot (stored in backups/ folder) and record into audit history."""
    import bdms_core
    profile = {
        "db_name": db_name,
        "db_engine": engine,
        "db_host": host,
        "db_port": port,
        "db_username": username,
        "db_password": password
    }
    ok, log, path = bdms_core.backup_database(profile)
    return f"STATUS: {'SUCCESS' if ok else 'FAILED'}\nPath: {path}\nDetails:\n{log}"


@mcp.tool()
def db_restore(db_name: str, backup_path: str, engine: str = "postgresql") -> str:
    """Restore a database from a backup file path."""
    import bdms_core
    profile = {"db_name": db_name, "db_engine": engine}
    ok, msg = bdms_core.restore_database(profile, backup_path)
    return f"STATUS: {'SUCCESS' if ok else 'FAILED'}\n{msg}"


@mcp.tool()
def service_control(service_name: str, action: str) -> str:
    """Start, stop, restart, or check status of a system service (nginx, docker, postgresql, redis-server, gunicorn)."""
    import bdms_core
    ok, msg = bdms_core.control_service(service_name, action)
    return f"STATUS: {'SUCCESS' if ok else 'FAILED'}\n{msg}"


@mcp.tool()
def server_diagnostic(diag_key: str) -> str:
    """Run server diagnostic check: disk_usage, memory_usage, cpu_usage, running_services, docker_containers, system_info."""
    import bdms_core
    return bdms_core.run_diagnostic(diag_key)


@mcp.tool()
def domain_health_check(domain_name: str, ssl_enabled: bool = True) -> str:
    """Check domain reachability and SSL certificate expiry days remaining."""
    import bdms_core
    res = bdms_core.check_domain_health(domain_name, ssl_enabled)
    return json.dumps(res, indent=2)


if __name__ == "__main__":
    mcp.run()

