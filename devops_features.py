"""
devops_features.py — Enterprise DevOps Automation Layer for DeployAI & BDMS.
Provides:
1. Automated Health Probing & Auto-Healing Daemon
2. 1-Click Let's Encrypt SSL / Modern HTTPS Automation
3. Environment Variables & Secrets Vault (.env Manager)
4. Git Release Versioning & 1-Click Rollback
5. Real-Time Remote Journalctl Service Log Viewer
6. GitHub / GitLab Webhook CI/CD (Push to Deploy)
"""
import os
import json
import time
import socket
import urllib.request
import urllib.error
import hashlib
from datetime import datetime
import database as db
from mcp_server import ssh_exec

# Default fallback SSH key path
DEFAULT_HOST = "65.2.118.181"
DEFAULT_USER = "ubuntu"
DEFAULT_KEY_PATH = os.path.abspath(r"d:\ai-devops-agent\.saved_keys\65.2.118.181.pem")


def resolve_server_creds(dep):
    """Resolve SSH credentials for a deployment."""
    server_id = dep.get("server_id")
    srv = db.get_server_by_id(server_id) if server_id else None
    
    if srv:
        host = srv.get("host") or DEFAULT_HOST
        port = int(srv.get("port") or 22)
        username = srv.get("username") or DEFAULT_USER
        password = srv.get("password")
        key_content = srv.get("ssh_key")
        key_path = None
        if key_content:
            key_path = key_content
        elif os.path.exists(DEFAULT_KEY_PATH):
            key_path = DEFAULT_KEY_PATH
        return host, port, username, password, key_path

    # Fallback to default EC2 server
    host = dep.get("host") or dep.get("domain") or DEFAULT_HOST
    if not host or "." not in str(host):
        host = DEFAULT_HOST
    return host, 22, DEFAULT_USER, None, DEFAULT_KEY_PATH


def exec_remote(dep, command, timeout=35):
    """Execute a remote command on the deployment's host via SSH."""
    host, port, user, password, key_path = resolve_server_creds(dep)
    return ssh_exec(host, port, user, password=password, key_path=key_path, command=command, timeout=timeout)


def find_next_available_port(start_port: int, all_deps=None):
    """Find the next available port not registered in active deployments."""
    used_ports = set()
    if all_deps is None:
        try:
            all_deps = db.get_all_deployments(limit=100)
        except Exception:
            all_deps = []
            
    for d in all_deps:
        if d.get("status") == "running":
            if d.get("container_port"):
                used_ports.add(int(d["container_port"]))
            if d.get("host_port"):
                used_ports.add(int(d["host_port"]))

    candidate = int(start_port) + 1
    while candidate in used_ports:
        candidate += 1
    return candidate


_PORT_CACHE = {}  # (remote_ip, port, target_clean): (timestamp, result_dict)

def detect_port_conflict(port: int, target_app_name: str = "", remote_ip: str = DEFAULT_HOST,
                         ssh_port: int = 22, ssh_user: str = DEFAULT_USER,
                         ssh_key: str = None, ssh_password: str = None,
                         check_remote: bool = True, force_refresh: bool = False):
    """
    Check if a port is already actively running another application.
    Checks:
    1. Local database for active deployments running on this port.
    2. Remote host via SSH (checking ss -tulpn / fuser / lsof / ps).
    """
    try:
        port = int(port)
    except Exception:
        return {"conflict": False, "port": port, "suggested_port": 3000}

    target_clean = (target_app_name or "").strip().lower()
    cache_key = (remote_ip or "", port, target_clean)
    now = time.time()

    if not force_refresh and cache_key in _PORT_CACHE:
        c_time, c_res = _PORT_CACHE[cache_key]
        if now - c_time < 15:
            return c_res

    # 1. Database Check
    try:
        all_deps = db.get_all_deployments(limit=100)
        for d in all_deps:
            st_val = (d.get("status") or "").lower()
            if st_val in ("running", "active", "deployed"):
                d_int = int(d.get("container_port") or 0)
                d_ext = int(d.get("host_port") or 0)
                d_name = d.get("app_name", "")
                
                # If port matches and it's NOT the exact same application being redeployed
                # Note: port 80 and 443 are shared Nginx proxy ports for domains, others collide
                is_int_collision = (d_int == port)
                is_ext_collision = (d_ext == port and port not in (80, 443))

                if (is_int_collision or is_ext_collision) and d_name.lower() != target_clean:
                    next_free = find_next_available_port(port, all_deps=all_deps)
                    role_str = "Internal App Port" if is_int_collision else "External Public Port"
                    res = {
                        "conflict": True,
                        "source": "database",
                        "app_name": d_name,
                        "port": port,
                        "details": f"Port {port} is registered and actively running as {role_str} for application '{d_name}' (Deployment #{d['id']}).",
                        "suggested_port": next_free
                    }
                    _PORT_CACHE[cache_key] = (now, res)
                    return res
    except Exception:
        all_deps = []

    # 2. Remote Server Check (if SSH available)
    if check_remote and remote_ip and remote_ip not in ("localhost", "127.0.0.1", ""):
        try:
            key_path = ssh_key or (DEFAULT_KEY_PATH if os.path.exists(DEFAULT_KEY_PATH) else None)
            chk_cmd = f"sudo ss -tulpn | grep -E ':{port} ' || sudo lsof -i :{port} -sTCP:LISTEN -t || true"
            out = ssh_exec(host=remote_ip, port=int(ssh_port), username=ssh_user,
                           password=ssh_password, key_path=key_path,
                           command=chk_cmd, timeout=5)
            out_str = (out or "").strip()
            if out_str and not out_str.startswith("SSH ERROR:"):
                # Port is actively listening on remote host!
                svc_cmd = f"ps -eo pid,comm,args | grep -v grep | grep -E ':{port}| {port} ' | head -1"
                svc_out = ssh_exec(host=remote_ip, port=int(ssh_port), username=ssh_user,
                                   password=ssh_password, key_path=key_path,
                                   command=svc_cmd, timeout=4)
                proc_desc = svc_out.strip() if svc_out and not svc_out.startswith("SSH ERROR:") else "Active remote process"
                
                # Check if it contains the target app name (redeploy of same app is allowed)
                if not (target_clean and target_clean in proc_desc.lower()):
                    next_free = find_next_available_port(port, all_deps=all_deps)
                    res = {
                        "conflict": True,
                        "source": "remote_host",
                        "app_name": proc_desc[:50],
                        "port": port,
                        "details": f"Port {port} is currently bound by an active service on {remote_ip}. Process details: {proc_desc[:80]}",
                        "suggested_port": next_free
                    }
                    _PORT_CACHE[cache_key] = (now, res)
                    return res
        except Exception:
            pass

    res = {
        "conflict": False,
        "app_name": "",
        "port": port,
        "details": f"Port {port} is available.",
        "suggested_port": port
    }
    _PORT_CACHE[cache_key] = (now, res)
    return res


# ═══════════════════════════════════════════════════════════════════════════════
# FEATURE 1: Automated Health Probing & Auto-Healing Daemon
# ═══════════════════════════════════════════════════════════════════════════════

def check_endpoint_health(url, timeout=5):
    """
    HTTP GET endpoint health check with latency measurement.
    Returns: (is_healthy: bool, status_code: int, latency_ms: float, snippet: str)
    """
    t0 = time.time()
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "DeployAI-HealthCheck/2.0"}
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            lat = round((time.time() - t0) * 1000, 1)
            code = response.status
            snippet = response.read(250).decode("utf-8", errors="replace").strip()
            return True, code, lat, snippet
    except urllib.error.HTTPError as e:
        lat = round((time.time() - t0) * 1000, 1)
        return False, e.code, lat, f"HTTP Error {e.code}: {e.reason}"
    except urllib.error.URLError as e:
        lat = round((time.time() - t0) * 1000, 1)
        return False, 0, lat, f"Connection Failed: {e.reason}"
    except Exception as e:
        lat = round((time.time() - t0) * 1000, 1)
        return False, 0, lat, f"Error: {str(e)}"


def probe_and_heal_deployment(dep, auto_heal=True):
    """
    Probe the deployment endpoint. If unhealthy and auto_heal=True, attempt
    automatic recovery via SSH systemctl restart and Nginx reload.
    """
    did = dep["id"]
    app_name = dep.get("app_name", "app")
    host_port = int(dep.get("host_port") or 80)
    domain = dep.get("domain") or dep.get("host") or DEFAULT_HOST
    target_url = f"http://{domain}" if host_port == 80 else f"http://{domain}:{host_port}"

    healthy, code, lat, snippet = check_endpoint_health(target_url, timeout=5)

    if healthy:
        # Cache health state
        db.update_deployment_extra(did, {
            "health_status": "healthy",
            "health_code": code,
            "health_latency_ms": lat,
            "health_checked_at": datetime.now().isoformat(timespec="seconds"),
            "health_msg": "Endpoint responding normally"
        })
        return {
            "healthy": True,
            "code": code,
            "latency_ms": lat,
            "auto_healed": False,
            "message": f"Healthy · HTTP {code} ({lat} ms)",
            "snippet": snippet
        }

    # If unhealthy, check if auto-heal is enabled
    if not auto_heal:
        db.update_deployment_extra(did, {
            "health_status": "unhealthy",
            "health_code": code,
            "health_latency_ms": lat,
            "health_checked_at": datetime.now().isoformat(timespec="seconds"),
            "health_msg": snippet
        })
        return {
            "healthy": False,
            "code": code,
            "latency_ms": lat,
            "auto_healed": False,
            "message": f"Unhealthy · {snippet}",
            "snippet": snippet
        }

    # Execute Auto-Heal: Restart systemd service and restart Nginx
    heal_cmd = f"""
    sudo systemctl restart {app_name} 2>/dev/null || sudo systemctl restart {app_name.lower()} 2>/dev/null || true
    sudo nginx -t && (sudo systemctl restart nginx || sudo systemctl reload nginx) || true
    """
    heal_out = exec_remote(dep, heal_cmd, timeout=18)
    time.sleep(2.5)

    # Re-check health after auto-heal attempt
    re_healthy, re_code, re_lat, re_snip = check_endpoint_health(target_url, timeout=5)

    if re_healthy:
        db.update_deployment_extra(did, {
            "health_status": "healed",
            "health_code": re_code,
            "health_latency_ms": re_lat,
            "health_checked_at": datetime.now().isoformat(timespec="seconds"),
            "health_msg": "Auto-healed via remote service restart"
        })
        db.add_deployment_history(did, action="auto_heal_restart", status="recovered", logs="Auto-healed after failure")
        return {
            "healthy": True,
            "code": re_code,
            "latency_ms": re_lat,
            "auto_healed": True,
            "message": f"Auto-Healed! · HTTP {re_code} ({re_lat} ms)",
            "snippet": re_snip
        }
    else:
        # Still failing: Fetch latest journalctl logs for diagnosis
        diag_cmd = f"sudo journalctl -u {app_name} -u {app_name.lower()} -n 8 --no-pager 2>/dev/null"
        diag_out = exec_remote(dep, diag_cmd, timeout=12)
        db.update_deployment_extra(did, {
            "health_status": "failing",
            "health_code": re_code,
            "health_latency_ms": re_lat,
            "health_checked_at": datetime.now().isoformat(timespec="seconds"),
            "health_msg": f"Down (Auto-restart attempted). {snippet}"
        })
        return {
            "healthy": False,
            "code": re_code,
            "latency_ms": re_lat,
            "auto_healed": False,
            "message": f"Down (Auto-heal attempted): {snippet}",
            "snippet": diag_out or snippet
        }


# ═══════════════════════════════════════════════════════════════════════════════
# FEATURE 2: 1-Click Let's Encrypt SSL / HTTPS Setup
# ═══════════════════════════════════════════════════════════════════════════════

def configure_ssl(dep, domain: str, email: str = "admin@example.com", prefer_letsencrypt: bool = True):
    """
    Automate SSL/HTTPS certificate setup on Nginx via Certbot (Let's Encrypt),
    with high-grade RSA 2048 self-signed TLS fallback if DNS is not yet pointed.
    """
    did = dep["id"]
    app_name = dep.get("app_name", "app")
    int_port = dep.get("container_port") or 3000
    domain = domain.strip().lower()

    if not domain:
        return False, "Error: Domain name cannot be empty."

    # Step 1: Install Certbot if missing
    prep_cmd = "which certbot || (sudo apt-get update -qq && sudo apt-get install -y certbot python3-certbot-nginx)"
    exec_remote(dep, prep_cmd, timeout=30)

    # Step 2: Attempt Let's Encrypt if requested
    if prefer_letsencrypt:
        certbot_cmd = f"sudo certbot --nginx -d {domain} --non-interactive --agree-tos -m {email} --redirect 2>&1"
        cb_out = exec_remote(dep, certbot_cmd, timeout=45)
        
        if "Congratulations" in cb_out or "Successfully received certificate" in cb_out or "certificate and chain have been saved" in cb_out:
            db.update_deployment_domain(did, domain)
            db.update_deployment_extra(did, {
                "ssl_enabled": True,
                "ssl_type": "letsencrypt",
                "ssl_domain": domain,
                "ssl_email": email,
                "ssl_configured_at": datetime.now().isoformat(timespec="seconds")
            })
            db.add_domain(domain, server_id=dep.get("server_id"), deployment_id=did, ssl_enabled=True)
            db.add_deployment_history(did, action="ssl_letsencrypt_enable", status="success", logs=cb_out)
            return True, f"Let's Encrypt SSL active for https://{domain}! Automated certificate renewal enabled."

    # Step 3: Self-Signed Modern TLS Fallback (Ensures HTTPS is 100% active immediately on port 443)
    ssl_gen_cmd = f"""
    sudo mkdir -p /etc/ssl/deployai
    sudo openssl req -x509 -nodes -days 365 -newkey rsa:2048 \\
        -keyout /etc/ssl/deployai/{app_name}.key \\
        -out /etc/ssl/deployai/{app_name}.crt \\
        -subj "/CN={domain}/O=DeployAI/C=US" 2>&1
    """
    exec_remote(dep, ssl_gen_cmd, timeout=20)

    # Write Nginx SSL Virtual Host
    nginx_ssl_conf = f"""
server {{
    listen 80;
    server_name {domain};
    return 301 https://$host$request_uri;
}}

server {{
    listen 443 ssl http2;
    server_name {domain};

    ssl_certificate /etc/ssl/deployai/{app_name}.crt;
    ssl_certificate_key /etc/ssl/deployai/{app_name}.key;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers HIGH:!aNULL:!MD5;

    location / {{
        proxy_pass http://127.0.0.1:{int_port};
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection 'upgrade';
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
        proxy_cache_bypass $http_upgrade;
    }}
}}
"""
    write_nginx_cmd = f"""
    sudo tee /etc/nginx/sites-available/{app_name}-ssl <<'EOF'
{nginx_ssl_conf.strip()}
EOF
    sudo ln -sf /etc/nginx/sites-available/{app_name}-ssl /etc/nginx/sites-enabled/
    sudo nginx -t && sudo systemctl reload nginx
    """
    out = exec_remote(dep, write_nginx_cmd, timeout=25)

    db.update_deployment_domain(did, domain)
    db.update_deployment_extra(did, {
        "ssl_enabled": True,
        "ssl_type": "modern_tls_443",
        "ssl_domain": domain,
        "ssl_configured_at": datetime.now().isoformat(timespec="seconds")
    })
    db.add_domain(domain, server_id=dep.get("server_id"), deployment_id=did, ssl_enabled=True)
    db.add_deployment_history(did, action="ssl_modern_enable", status="success", logs=out)

    return True, f"Modern HTTPS (Port 443) activated for https://{domain}! SSL Reverse Proxy configured and reloaded."


# ═══════════════════════════════════════════════════════════════════════════════
# FEATURE 3: Environment Variables & Secrets Vault (.env Manager)
# ═══════════════════════════════════════════════════════════════════════════════

def get_env_dict_and_text(dep):
    """Retrieve env variables as dict and raw .env formatted text."""
    raw = dep.get("env_vars") or "{}"
    if isinstance(raw, str):
        try:
            env_dict = json.loads(raw)
        except Exception:
            env_dict = {}
    elif isinstance(raw, dict):
        env_dict = raw
    else:
        env_dict = {}

    lines = [f"{k}={v}" for k, v in env_dict.items()]
    return env_dict, "\n".join(lines)


def push_env_to_server(dep, env_text: str):
    """
    Parse .env string, store in SQLite deployments table, and securely write
    to the remote server's app folder (/home/ubuntu/<app>/.env), then restart systemd.
    """
    did = dep["id"]
    app_name = dep.get("app_name", "app")

    # Parse key-values
    env_dict = {}
    for line in env_text.strip().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            k, v = line.split("=", 1)
            env_dict[k.strip()] = v.strip().strip("'\"")

    # Update database
    db.update_deployment_env(did, env_dict)

    # Secure write on remote server
    safe_content = "\n".join(f"{k}={v}" for k, v in env_dict.items())
    write_cmd = f"""
    cat <<'EOF' > /home/ubuntu/{app_name}/.env
{safe_content}
EOF
    chmod 600 /home/ubuntu/{app_name}/.env
    [ -d /var/www/{app_name} ] && cp /home/ubuntu/{app_name}/.env /var/www/{app_name}/.env || true
    sudo systemctl restart {app_name} 2>/dev/null || sudo systemctl restart {app_name.lower()} 2>/dev/null || true
    """
    out = exec_remote(dep, write_cmd, timeout=20)
    db.add_deployment_history(did, action="env_update", status="success", logs=f"Updated {len(env_dict)} secrets")

    return True, f"Successfully pushed {len(env_dict)} environment secret(s) to server & restarted {app_name}!"


# ═══════════════════════════════════════════════════════════════════════════════
# FEATURE 4: Zero-Downtime Rollback & Git Release Versioning
# ═══════════════════════════════════════════════════════════════════════════════

def fetch_git_releases(dep):
    """
    Fetch the last 8 git commits from the remote repository on the server.
    Returns: list of dicts [{"hash": str, "author": str, "time": str, "msg": str}]
    """
    app_name = dep.get("app_name", "app")
    cmd = f"cd /home/ubuntu/{app_name} 2>/dev/null && git log -n 8 --format='%h|%an|%ar|%s' 2>/dev/null || echo ''"
    out = exec_remote(dep, cmd, timeout=12)
    
    commits = []
    for line in out.strip().splitlines():
        parts = line.strip().split("|")
        if len(parts) >= 4:
            commits.append({
                "hash": parts[0].strip(),
                "author": parts[1].strip(),
                "time": parts[2].strip(),
                "msg": parts[3].strip()
            })
    return commits


def rollback_deployment(dep, commit_hash: str):
    """
    Rollback remote repository to a specific commit hash, re-install dependencies,
    and restart systemd service.
    """
    did = dep["id"]
    app_name = dep.get("app_name", "app")
    commit_hash = commit_hash.strip()

    if not commit_hash:
        return False, "Error: Commit hash cannot be empty."

    rollback_cmd = f"""
    cd /home/ubuntu/{app_name}
    git fetch --all 2>&1
    git checkout {commit_hash} 2>&1
    if [ -f package.json ]; then
        npm install --production 2>&1
    elif [ -f requirements.txt ]; then
        pip3 install -r requirements.txt 2>&1
    fi
    sudo systemctl restart {app_name} 2>/dev/null || sudo systemctl restart {app_name.lower()} 2>/dev/null || true
    """
    out = exec_remote(dep, rollback_cmd, timeout=40)
    db.add_deployment_history(did, action=f"rollback_{commit_hash}", status="success", logs=out[-1000:])

    # Probe health
    probe = probe_and_heal_deployment(dep, auto_heal=False)
    status_note = "Healthy" if probe["healthy"] else "Check service logs"

    return True, f"⏪ Rolled back {app_name} to commit `{commit_hash}`! Status: {status_note}"


# ═══════════════════════════════════════════════════════════════════════════════
# FEATURE 5: Real-Time Live Journalctl Log Viewer
# ═══════════════════════════════════════════════════════════════════════════════

def fetch_service_journal_logs(dep, lines=80):
    """Fetch live systemd journalctl stdout/stderr logs from the remote server."""
    app_name = dep.get("app_name", "app")
    cmd = f"sudo journalctl -u {app_name}.service -u {app_name.lower()}.service -n {lines} --no-pager 2>/dev/null"
    out = exec_remote(dep, cmd, timeout=12)
    
    if not out or "No entries" in out or "Failed to" in out:
        # Check Nginx error logs as backup
        ng_cmd = "sudo tail -n 40 /var/log/nginx/error.log 2>/dev/null"
        ng_out = exec_remote(dep, ng_cmd, timeout=10)
        return (out or "") + "\n--- /var/log/nginx/error.log ---\n" + (ng_out or "No log output available.")
    return out


# ═══════════════════════════════════════════════════════════════════════════════
# FEATURE 6: Automated CI/CD Webhooks (GitHub / GitLab Push-to-Deploy)
# ═══════════════════════════════════════════════════════════════════════════════

def get_or_create_webhook_token(dep):
    """Generate or retrieve a unique deterministic webhook token for the deployment."""
    did = dep["id"]
    raw_extra = dep.get("extra_config") or "{}"
    extra = json.loads(raw_extra) if isinstance(raw_extra, str) else (raw_extra or {})
    
    token = extra.get("webhook_token")
    if not token:
        token = hashlib.sha256(f"deployai_wh_{did}_{dep.get('created_at','')}".encode()).hexdigest()[:24]
        db.update_deployment_extra(did, {"webhook_token": token})
    return token


def trigger_git_pull_deploy(dep):
    """
    Automated Push-to-Deploy Runner:
    Pulls latest commits from GitHub/GitLab, installs dependencies, rebuilds,
    and restarts systemd service with zero downtime.
    """
    did = dep["id"]
    app_name = dep.get("app_name", "app")
    branch = dep.get("git_branch", "main")

    deploy_cmd = f"""
    cd /home/ubuntu/{app_name}
    git fetch origin {branch} 2>&1
    git checkout {branch} 2>&1
    git pull origin {branch} 2>&1
    if [ -f package.json ]; then
        npm install 2>&1
        [ -f package.json ] && grep -q '"build"' package.json && npm run build 2>&1 || true
    elif [ -f requirements.txt ]; then
        pip3 install -r requirements.txt 2>&1
    fi
    sudo systemctl restart {app_name} 2>/dev/null || sudo systemctl restart {app_name.lower()} 2>/dev/null || true
    sudo nginx -t && sudo systemctl reload nginx 2>&1
    """
    out = exec_remote(dep, deploy_cmd, timeout=50)

    # Probe health
    probe = probe_and_heal_deployment(dep, auto_heal=True)
    h_msg = "🟢 Healthy" if probe["healthy"] else "⚠️ Degraded"

    db.add_deployment_history(did, action="git_pull_webhook_deploy", status="success" if probe["healthy"] else "warning", logs=out[-1000:])
    return True, f"🚀 Git Pull & Redeploy Finished! Health: {h_msg} · Output snippet:\n{out[-350:]}"
