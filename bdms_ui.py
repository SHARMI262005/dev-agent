"""
BDMS UI Components for Streamlit Cockpit
Provides rich UI views matching the BDMS feature set:
- Databases & Backups (PostgreSQL, MySQL, SQLite, MSSQL, MongoDB)
- Remote Operations & Service Control
- Interactive Remote Console
- Domains & SSL Health Monitoring
- Kubernetes Operations (KubeOps)
- Access Control & RBAC
- Comprehensive Audit Log Viewer
- Applications & .env Environment Editor
"""
import os
import json
import time
import streamlit as st
import pandas as pd
from datetime import datetime
import database as db
import bdms_core


# ── 1. Databases & Backups Page ──────────────────────────────────────────────

def render_databases_page(ss):
    st.markdown("""
    <div class="hero-banner-card">
        <div style="display:flex;align-items:center;gap:1.1rem;">
            <div class="hero-bot-avatar" style="background:#eff6ff;color:#2563eb;">
                <i class="fas fa-database"></i>
            </div>
            <div>
                <h1 class="hero-heading">Database Management & Backups (BDMS)</h1>
                <div class="hero-subheading">
                    Manage PostgreSQL, MySQL, SQLite & MSSQL database profiles, automated backup schedules, and point-in-time restore.
                </div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    profiles = db.get_all_database_profiles()
    backups = db.get_backup_history(limit=50)

    # Top summary metrics
    m1, m2, m3, m4 = st.columns(4)
    with m1:
        st.markdown(f"""
        <div class="section-card-white" style="text-align:center;">
            <div style="font-size:0.7rem;color:#64748b;font-weight:700;">DB PROFILES</div>
            <div style="font-size:1.8rem;font-weight:800;color:#2563eb;margin:0.2rem 0;">{len(profiles)}</div>
            <div style="font-size:0.72rem;color:#10b981;">Active Profiles</div>
        </div>
        """, unsafe_allow_html=True)
    with m2:
        st.markdown(f"""
        <div class="section-card-white" style="text-align:center;">
            <div style="font-size:0.7rem;color:#64748b;font-weight:700;">BACKUPS CREATED</div>
            <div style="font-size:1.8rem;font-weight:800;color:#10b981;margin:0.2rem 0;">{len(backups)}</div>
            <div style="font-size:0.72rem;color:#64748b;">Snapshots available</div>
        </div>
        """, unsafe_allow_html=True)
    with m3:
        total_size = sum(b.get("file_size_mb") or 0.0 for b in backups)
        st.markdown(f"""
        <div class="section-card-white" style="text-align:center;">
            <div style="font-size:0.7rem;color:#64748b;font-weight:700;">BACKUP STORAGE</div>
            <div style="font-size:1.8rem;font-weight:800;color:#8b5cf6;margin:0.2rem 0;">{total_size:.2f} MB</div>
            <div style="font-size:0.72rem;color:#64748b;">Total storage used</div>
        </div>
        """, unsafe_allow_html=True)
    with m4:
        st.markdown(f"""
        <div class="section-card-white" style="text-align:center;">
            <div style="font-size:0.7rem;color:#64748b;font-weight:700;">ENGINES SUPPORTED</div>
            <div style="font-size:1.8rem;font-weight:800;color:#f59e0b;margin:0.2rem 0;">5</div>
            <div style="font-size:0.72rem;color:#64748b;">PG, MySQL, MSSQL, SQLite, Mongo</div>
        </div>
        """, unsafe_allow_html=True)

    st.markdown("<div style='height:0.8rem;'></div>", unsafe_allow_html=True)

    tab_profiles, tab_backups, tab_add = st.tabs(["🗄️ Database Profiles", "💾 Backup History & Restore", "➕ Add New Profile"])

    with tab_profiles:
        if not profiles:
            st.info("No database profiles registered yet. Use the 'Add New Profile' tab to create one.")
        else:
            for p in profiles:
                with st.expander(f"📦 {p['db_name']} ({p['db_engine'].upper()}) — Host: {p['db_host']}:{p['db_port']}", expanded=True):
                    c_info, c_acts = st.columns([2, 1])
                    with c_info:
                        st.markdown(f"""
                        **Engine:** `{p['db_engine']}` | **User:** `{p['db_username']}` | **Linked App:** `{p['app_name'] or 'N/A'}`  
                        **Host:** `{p['db_host']}:{p['db_port']}` | **Status:** {'🟢 Active' if p.get('is_active') else '🔴 Inactive'}  
                        **Last Test:** `{p.get('last_connection_test') or 'Not tested yet'}`  
                        **Test Status:** `{p.get('last_connection_status') or 'Pending'}`
                        """)
                        if p.get('last_connection_message'):
                            st.caption(f"Details: {p['last_connection_message']}")

                    with c_acts:
                        col_btn1, col_btn2 = st.columns(2)
                        with col_btn1:
                            if st.button("🔌 Test Connection", key=f"test_db_{p['id']}", use_container_width=True):
                                server = db.get_server_by_id(p.get("server_id")) if p.get("server_id") else None
                                with st.spinner(f"Testing {p['db_engine']} connection..."):
                                    ok, msg = bdms_core.test_db_connection(
                                        p['db_engine'], p['db_host'], p['db_port'],
                                        p['db_name'], p['db_username'], p['db_password'],
                                        server=server
                                    )
                                status_str = "SUCCESS" if ok else "FAILED"
                                db.update_database_profile(p['id'],
                                    last_connection_status=status_str,
                                    last_connection_message=msg,
                                    last_connection_test=db.now_iso()
                                )
                                if ok:
                                    st.success(f"Connected: {msg}")
                                else:
                                    st.error(f"Failed: {msg}")
                                time.sleep(0.8)
                                st.rerun()

                        with col_btn2:
                            if st.button("💾 Backup Now", key=f"bk_db_{p['id']}", type="primary", use_container_width=True):
                                server = db.get_server_by_id(p.get("server_id")) if p.get("server_id") else None
                                with st.spinner(f"Creating SQL backup for {p['db_name']}..."):
                                    ok, log, path = bdms_core.backup_database(p, server=server)
                                if ok:
                                    st.success(f"Backup created: {path}")
                                else:
                                    st.error(f"Backup failed: {log}")
                                time.sleep(1.0)
                                st.rerun()

    with tab_backups:
        st.subheader("Database Backup Snapshots & Restore")
        if not backups:
            st.info("No backups recorded yet. Click 'Backup Now' on any database profile.")
        else:
            for b in backups:
                with st.container():
                    st.markdown(f"""
                    <div style="background:#ffffff;border:1px solid #e2e8f0;border-radius:8px;padding:0.75rem 1rem;margin-bottom:0.6rem;display:flex;justify-content:space-between;align-items:center;">
                        <div>
                            <div style="font-weight:700;font-size:0.9rem;color:#0f172a;">💾 {b['db_name']} Snapshot</div>
                            <div style="font-size:0.75rem;color:#64748b;">Path: <code>{b['backup_path']}</code> · Size: {b['file_size_mb']:.2f} MB · Duration: {b['duration_sec']}s</div>
                            <div style="font-size:0.7rem;color:#94a3b8;">Created: {b['created_at']}</div>
                        </div>
                        <div>
                            <span style="background:{'#dcfce7;color:#15803d' if b['status']=='success' else '#fee2e2;color:#b91c1c'};padding:0.25rem 0.6rem;border-radius:6px;font-size:0.75rem;font-weight:600;">{b['status'].upper()}</span>
                        </div>
                    </div>
                    """, unsafe_allow_html=True)
                    if b.get("log_output"):
                        with st.expander(f"View Backup Logs ({b['created_at']})"):
                            st.code(b["log_output"], language="bash")

            st.markdown("---")
            st.markdown("#### 🔄 Restore Database from Snapshot")
            c_res1, c_res2 = st.columns([3, 1])
            with c_res1:
                restore_file = st.text_input("Enter Backup File Path to Restore", value=backups[0]['backup_path'] if backups else "")
            with c_res2:
                st.write("")
                st.write("")
                if st.button("Execute Restore", type="secondary", use_container_width=True):
                    if restore_file:
                        with st.spinner("Restoring database..."):
                            target_p = profiles[0] if profiles else {"db_name": "target_db", "db_engine": "postgresql"}
                            ok, msg = bdms_core.restore_database(target_p, restore_file)
                            if ok:
                                st.success(msg)
                            else:
                                st.error(msg)
                    else:
                        st.warning("Please specify a valid backup path.")

    with tab_add:
        st.subheader("Register New Database Profile")
        with st.form("form_add_db_profile"):
            col_d1, col_d2 = st.columns(2)
            with col_d1:
                db_name_in = st.text_input("Database Name", placeholder="e.g. production_db")
                engine_in = st.selectbox("Database Engine", ["postgresql", "mysql", "mssql", "sqlite", "mongodb"])
                host_in = st.text_input("Host Address", value="127.0.0.1")
                port_in = st.number_input("Port", value=5432, step=1)
            with col_d2:
                user_in = st.text_input("Database User", value="postgres")
                pass_in = st.text_input("Database Password", type="password")
                app_in = st.text_input("Linked Application", placeholder="e.g. sample-app")
                servers = db.get_all_servers()
                srv_opts = {f"{s['name']} ({s['host']})": s['id'] for s in servers}
                srv_opts["Local Host Engine"] = None
                srv_sel = st.selectbox("Target Server", list(srv_opts.keys()))

            sub_db = st.form_submit_button("Save Database Profile", type="primary")
            if sub_db:
                if not db_name_in:
                    st.error("Database name is required.")
                else:
                    sid = srv_opts.get(srv_sel)
                    db.add_database_profile(
                        db_name=db_name_in,
                        db_engine=engine_in,
                        db_username=user_in,
                        db_password=pass_in,
                        db_host=host_in,
                        db_port=port_in,
                        app_name=app_in,
                        server_id=sid
                    )
                    st.success(f"Database profile '{db_name_in}' registered successfully!")
                    time.sleep(0.8)
                    st.rerun()


# ── 2. Remote Operations & Service Control Page ───────────────────────────────

def render_remote_ops_page(ss):
    st.markdown("""
    <div class="hero-banner-card">
        <div style="display:flex;align-items:center;gap:1.1rem;">
            <div class="hero-bot-avatar" style="background:#fef3c7;color:#d97706;">
                <i class="fas fa-bolt"></i>
            </div>
            <div>
                <h1 class="hero-heading">Remote Operations & System Control (BDMS)</h1>
                <div class="hero-subheading">
                    Whitelisted systemctl service controller (Nginx, Docker, PostgreSQL, Redis, Gunicorn) and live server diagnostics.
                </div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    servers = db.get_all_servers()
    srv_dict = {"Local Host Engine": None}
    for s in servers:
        srv_dict[f"{s['name']} ({s['host']})"] = s

    sel_server_label = st.selectbox("Select Target Server for Remote Ops", list(srv_dict.keys()))
    target_server = srv_dict[sel_server_label]

    st.markdown("<div style='height:0.8rem;'></div>", unsafe_allow_html=True)

    # Section 1: System Services Control
    st.subheader("⚙️ Whitelisted System Services Control")
    st.caption("Manage critical system daemons securely via whitelisted systemctl actions.")

    cols = st.columns(3)
    for i, svc in enumerate(bdms_core.ALLOWED_SERVICES):
        col = cols[i % 3]
        with col:
            st.markdown(f"""
            <div style="background:#ffffff;border:1px solid #e2e8f0;border-radius:10px;padding:0.9rem;margin-bottom:0.8rem;">
                <div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:0.4rem;">
                    <span style="font-weight:700;font-size:0.95rem;color:#0f172a;"><i class="fas fa-cogs" style="color:#2563eb;margin-right:0.4rem;"></i>{svc}</span>
                    <span style="font-size:0.68rem;background:#f1f5f9;color:#475569;padding:0.15rem 0.45rem;border-radius:4px;">systemd</span>
                </div>
            """, unsafe_allow_html=True)
            b1, b2, b3, b4 = st.columns(4)
            with b1:
                if st.button("Status", key=f"svc_stat_{svc}", use_container_width=True):
                    with st.spinner(f"Checking {svc}..."):
                        ok, msg = bdms_core.control_service(svc, "status", target_server)
                        st.session_state[f"svc_out_{svc}"] = msg
            with b2:
                if st.button("Restart", key=f"svc_res_{svc}", type="primary", use_container_width=True):
                    with st.spinner(f"Restarting {svc}..."):
                        ok, msg = bdms_core.control_service(svc, "restart", target_server)
                        st.session_state[f"svc_out_{svc}"] = msg
            with b3:
                if st.button("Start", key=f"svc_start_{svc}", use_container_width=True):
                    with st.spinner(f"Starting {svc}..."):
                        ok, msg = bdms_core.control_service(svc, "start", target_server)
                        st.session_state[f"svc_out_{svc}"] = msg
            with b4:
                if st.button("Stop", key=f"svc_stop_{svc}", use_container_width=True):
                    with st.spinner(f"Stopping {svc}..."):
                        ok, msg = bdms_core.control_service(svc, "stop", target_server)
                        st.session_state[f"svc_out_{svc}"] = msg

            if st.session_state.get(f"svc_out_{svc}"):
                st.code(st.session_state[f"svc_out_{svc}"][:400], language="bash")
            st.markdown("</div>", unsafe_allow_html=True)

    st.markdown("<div style='height:1rem;'></div>", unsafe_allow_html=True)

    # Section 2: Diagnostics
    st.subheader("🔍 Quick System Diagnostics")
    st.caption("Execute instant telemetry probes on storage, memory, CPU, processes, and network.")

    d_col1, d_col2, d_col3 = st.columns(3)
    d_col4, d_col5, d_col6 = st.columns(3)

    diag_buttons = [
        (d_col1, "💾 Disk Usage", "disk_usage"),
        (d_col2, "🧠 Memory Usage", "memory_usage"),
        (d_col3, "⚡ CPU Usage", "cpu_usage"),
        (d_col4, "📋 Running Services", "running_services"),
        (d_col5, "🐳 Docker Containers", "docker_containers"),
        (d_col6, "ℹ️ System Info & Uptime", "system_info"),
    ]

    for col, label, key in diag_buttons:
        with col:
            if st.button(label, key=f"btn_diag_{key}", use_container_width=True):
                with st.spinner(f"Running {label}..."):
                    out = bdms_core.run_diagnostic(key, target_server)
                    ss[f"diag_res_{key}"] = out

    st.markdown("<div style='height:0.5rem;'></div>", unsafe_allow_html=True)

    for _, label, key in diag_buttons:
        if ss.get(f"diag_res_{key}"):
            with st.expander(f"📊 Diagnostic Output: {label}", expanded=True):
                st.code(ss[f"diag_res_{key}"], language="bash")


# ── 3. Interactive Remote Console Page ────────────────────────────────────────

def render_console_page(ss):
    st.markdown("""
    <div class="hero-banner-card">
        <div style="display:flex;align-items:center;gap:1.1rem;">
            <div class="hero-bot-avatar" style="background:#0f172a;color:#10b981;">
                <i class="fas fa-terminal"></i>
            </div>
            <div>
                <h1 class="hero-heading">Interactive Remote Console (BDMS)</h1>
                <div class="hero-subheading">
                    Execute SSH commands directly on remote infrastructure or local instances with full audit trail.
                </div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    servers = db.get_all_servers()
    srv_dict = {"Local Host Engine (127.0.0.1)": None}
    for s in servers:
        srv_dict[f"{s['name']} ({s['host']})"] = s['id']

    c_top1, c_top2 = st.columns([2, 1])
    with c_top1:
        sel_srv_name = st.selectbox("Select Target Server", list(srv_dict.keys()))
        target_sid = srv_dict[sel_srv_name]
    with c_top2:
        st.write("")
        st.write("")
        st.caption("All executed commands are cryptographically logged to the audit system.")

    st.markdown("##### Quick Command Presets")
    qp1, qp2, qp3, qp4, qp5, qp6 = st.columns(6)
    preset_cmd = None
    if qp1.button("docker ps", use_container_width=True):
        preset_cmd = "docker ps -a"
    if qp2.button("df -h", use_container_width=True):
        preset_cmd = "df -h"
    if qp3.button("free -m", use_container_width=True):
        preset_cmd = "free -m"
    if qp4.button("uptime", use_container_width=True):
        preset_cmd = "uptime"
    if qp5.button("nginx -t", use_container_width=True):
        preset_cmd = "sudo nginx -t"
    if qp6.button("netstat", use_container_width=True):
        preset_cmd = "netstat -tuln"

    cmd_input = st.text_input("Enter Shell Command", value=preset_cmd or ss.get("last_console_cmd", ""), placeholder="e.g. ls -la /var/log, docker ps, uname -a")
    run_btn = st.button("🚀 Execute Command", type="primary")

    if run_btn and cmd_input:
        ss["last_console_cmd"] = cmd_input
        with st.spinner(f"Executing: {cmd_input}..."):
            code, out = bdms_core.execute_server_command(target_sid, cmd_input, user="Sharmila L")
            ss["console_output"] = out
            ss["console_exit_code"] = code

    if ss.get("console_output") is not None:
        st.markdown(f"""
        <div style="background:#0b1120;border:1px solid #1e293b;border-radius:8px;padding:0.75rem 1rem;margin-top:0.8rem;">
            <div style="display:flex;justify-content:space-between;color:#94a3b8;font-size:0.75rem;margin-bottom:0.4rem;">
                <span>STDOUT / STDERR</span>
                <span style="color:{'#10b981' if ss.get('console_exit_code')==0 else '#ef4444'};font-weight:700;">Exit Code: {ss.get('console_exit_code')}</span>
            </div>
            <pre style="color:#10b981;font-family:'JetBrains Mono',monospace;font-size:0.82rem;margin:0;white-space:pre-wrap;">{ss.get('console_output') or '(no output returned)'}</pre>
        </div>
        """, unsafe_allow_html=True)

    st.markdown("<div style='height:1.2rem;'></div>", unsafe_allow_html=True)
    st.subheader("📜 Recent Console Commands History")
    cmds = db.get_server_commands(server_id=target_sid, limit=20)
    if not cmds:
        st.caption("No commands executed on this server yet.")
    else:
        cmd_rows = []
        for c in cmds:
            cmd_rows.append({
                "Time": c["executed_at"],
                "Server": c.get("server_name") or "Local",
                "Command": c["command"],
                "Exit Code": c["exit_code"],
                "Executed By": c["executed_by"]
            })
        st.dataframe(pd.DataFrame(cmd_rows), use_container_width=True)


# ── 4. Domains & Reverse Proxy (SSL) Page ─────────────────────────────────────

def render_domains_page(ss):
    st.markdown("""
    <div class="hero-banner-card">
        <div style="display:flex;align-items:center;gap:1.1rem;">
            <div class="hero-bot-avatar" style="background:#f0fdf4;color:#16a34a;">
                <i class="fas fa-globe"></i>
            </div>
            <div>
                <h1 class="hero-heading">Domains & Reverse Proxy (BDMS)</h1>
                <div class="hero-subheading">
                    Configure custom domains, Nginx proxy routes, SSL certificates, and monitor certificate expiry countdowns.
                </div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    domains = db.get_all_domains()

    tab_list, tab_add = st.tabs(["🌐 Monitored Domains", "➕ Register Custom Domain"])

    with tab_list:
        if not domains:
            st.info("No domains registered yet. Use the 'Register Custom Domain' tab.")
        else:
            for d in domains:
                with st.expander(f"🌐 {d['domain']} ({d.get('server_name') or 'Default Server'})", expanded=True):
                    c_info, c_acts = st.columns([2, 1])
                    with c_info:
                        st.markdown(f"""
                        **Domain:** `{d['domain']}` | **SSL Enabled:** {'🔒 Yes' if d.get('ssl_enabled') else '🔓 No'}  
                        **Server:** `{d.get('server_name') or 'Local Host'}` | **Registered:** `{d['created_at']}`
                        """)
                        if ss.get(f"health_res_{d['id']}"):
                            h = ss[f"health_res_{d['id']}"]
                            st.markdown(f"""
                            **Health Status:** <span style="color:{'#10b981' if h['health_status']=='Healthy' else '#ef4444'};font-weight:700;">{h['health_status']}</span>  
                            **SSL Expiry:** `{h.get('ssl_expiry_date') or 'N/A'}` ({h.get('ssl_days_remaining')} days left)  
                            **Message:** {h.get('message')}
                            """, unsafe_allow_html=True)

                    with c_acts:
                        if st.button("🔍 Check Health & SSL", key=f"chk_dom_{d['id']}", use_container_width=True):
                            with st.spinner("Checking domain health..."):
                                res = bdms_core.check_domain_health(d['domain'], ssl_enabled=bool(d.get('ssl_enabled')))
                                ss[f"health_res_{d['id']}"] = res
                            st.rerun()

                        if st.button("⚙️ Generate Nginx Config", key=f"ngx_dom_{d['id']}", use_container_width=True):
                            nginx_block = f"""server {{
    listen 80;
    server_name {d['domain']};

    location / {{
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }}
}}"""
                            ss[f"nginx_block_{d['id']}"] = nginx_block

                    if ss.get(f"nginx_block_{d['id']}"):
                        st.code(ss[f"nginx_block_{d['id']}"], language="nginx")

    with tab_add:
        st.subheader("Register New Domain")
        with st.form("form_reg_domain"):
            d_name = st.text_input("Domain Name", placeholder="e.g. api.bizentrix.com")
            d_ssl = st.checkbox("Enable SSL / HTTPS (Port 443)", value=True)
            servers = db.get_all_servers()
            srv_opts = {f"{s['name']} ({s['host']})": s['id'] for s in servers}
            srv_opts["Local Host Engine"] = None
            srv_target = st.selectbox("Target Server", list(srv_opts.keys()))

            if st.form_submit_button("Register Domain", type="primary"):
                if d_name:
                    sid = srv_opts.get(srv_target)
                    db.add_domain(d_name, server_id=sid, ssl_enabled=d_ssl)
                    st.success(f"Domain {d_name} registered successfully!")
                    time.sleep(0.8)
                    st.rerun()
                else:
                    st.error("Domain name is required.")


# ── 5. Kubernetes Operations (KubeOps) Page ───────────────────────────────────

def render_kubeops_page(ss):
    st.markdown("""
    <div class="hero-banner-card">
        <div style="display:flex;align-items:center;gap:1.1rem;">
            <div class="hero-bot-avatar" style="background:#eff6ff;color:#2563eb;">
                <i class="fas fa-dharmachakra"></i>
            </div>
            <div>
                <h1 class="hero-heading">Kubernetes Operations (KubeOps)</h1>
                <div class="hero-subheading">
                    Manage Kubernetes clusters (K3s, EKS, GKE), test cluster connectivity, and deploy containerized microservices.
                </div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    clusters = db.get_all_k8s_clusters()
    k8s_deps = db.get_all_k8s_deployments()

    tab_clusters, tab_deploy, tab_workloads = st.tabs(["☸️ Clusters", "🚀 Deploy Microservice", "📦 Active Workloads"])

    with tab_clusters:
        if not clusters:
            st.info("No Kubernetes clusters registered. Add one below.")
        else:
            for c in clusters:
                with st.container():
                    st.markdown(f"""
                    <div style="background:#ffffff;border:1px solid #e2e8f0;border-radius:10px;padding:1rem;margin-bottom:0.8rem;">
                        <div style="display:flex;justify-content:space-between;align-items:center;">
                            <div>
                                <div style="font-weight:700;font-size:1rem;color:#0f172a;">☸️ {c['name']}</div>
                                <div style="font-size:0.75rem;color:#64748b;">API: <code>{c['api_server']}</code> · Namespace: <code>{c['namespace']}</code></div>
                                <div style="font-size:0.7rem;color:#94a3b8;">Description: {c.get('description') or 'N/A'}</div>
                            </div>
                        </div>
                    </div>
                    """, unsafe_allow_html=True)
                    if st.button(f"🔌 Test Cluster Connection", key=f"tst_k8s_{c['id']}"):
                        with st.spinner("Testing Kubernetes API reachability..."):
                            ok, msg = bdms_core.test_k8s_connection(c['api_server'], c.get('kubeconfig_path'), c['namespace'])
                            if ok:
                                st.success(f"Cluster Reachable: {msg}")
                            else:
                                st.warning(f"Connection Notice: {msg}")

        st.markdown("---")
        st.subheader("Add Kubernetes Cluster")
        with st.form("form_add_k8s_cluster"):
            k_name = st.text_input("Cluster Name", placeholder="e.g. Primary-K3s-Prod")
            k_api = st.text_input("API Server URL", value="https://127.0.0.1:6443")
            k_ns = st.text_input("Default Namespace", value="default")
            k_conf = st.text_input("Kubeconfig Path (optional)", placeholder="/etc/rancher/k3s/k3s.yaml")
            k_desc = st.text_input("Description", placeholder="Production Kubernetes cluster")
            if st.form_submit_button("Register Cluster", type="primary"):
                if k_name and k_api:
                    db.add_k8s_cluster(k_name, k_api, kubeconfig_path=k_conf, namespace=k_ns, description=k_desc)
                    st.success(f"Cluster '{k_name}' registered!")
                    time.sleep(0.8)
                    st.rerun()

    with tab_deploy:
        st.subheader("Deploy Microservice to Kubernetes")
        if not clusters:
            st.warning("Please register a cluster first.")
        else:
            with st.form("form_deploy_k8s"):
                c_map = {c['name']: c for c in clusters}
                c_sel = st.selectbox("Select Target Cluster", list(c_map.keys()))
                kd_app = st.text_input("Application Name", value="devops-api")
                col_img1, col_img2 = st.columns(2)
                with col_img1:
                    kd_img = st.text_input("Docker Image", value="devops/api")
                with col_img2:
                    kd_tag = st.text_input("Image Tag", value="v1.0")

                col_p1, col_p2, col_p3 = st.columns(3)
                with col_p1:
                    kd_cport = st.number_input("Container Port", value=8000)
                with col_p2:
                    kd_sport = st.number_input("Service Port", value=80)
                with col_p3:
                    kd_rep = st.number_input("Replicas", value=2, min_value=1, max_value=10)

                kd_ing = st.checkbox("Configure Ingress", value=True)
                kd_host = st.text_input("Ingress Domain Host", value="api.bizentrix.com")

                if st.form_submit_button("🚀 Generate Manifest & Deploy", type="primary"):
                    cluster_obj = c_map[c_sel]
                    with st.spinner("Generating manifest and deploying to K8s..."):
                        ok, manifest, did = bdms_core.deploy_k8s_manifest(
                            cluster=cluster_obj,
                            app_name=kd_app,
                            image=kd_img,
                            tag=kd_tag,
                            container_port=kd_cport,
                            service_port=kd_sport,
                            replicas=kd_rep,
                            ingress_host=kd_host,
                            enable_ingress=kd_ing
                        )
                        st.success(f"Application '{kd_app}' deployed successfully to {c_sel}!")
                        st.code(manifest, language="yaml")

    with tab_workloads:
        st.subheader("Active Kubernetes Workloads")
        if not k8s_deps:
            st.info("No Kubernetes workloads deployed yet.")
        else:
            dep_rows = []
            for d in k8s_deps:
                dep_rows.append({
                    "App Name": d["app_name"],
                    "Cluster": d.get("cluster_name") or "Primary",
                    "Image": f"{d['docker_image']}:{d['image_tag']}",
                    "Replicas": d["replicas"],
                    "Ports": f"{d['container_port']} -> {d['service_port']}",
                    "Ingress": d["ingress_host"] if d.get("enable_ingress") else "None",
                    "Status": d["status"],
                    "Deployed At": d["created_at"]
                })
            st.dataframe(pd.DataFrame(dep_rows), use_container_width=True)


# ── 6. Access Control & RBAC Page ─────────────────────────────────────────────

def render_access_control_page(ss):
    st.markdown("""
    <div class="hero-banner-card">
        <div style="display:flex;align-items:center;gap:1.1rem;">
            <div class="hero-bot-avatar" style="background:#faf5ff;color:#9333ea;">
                <i class="fas fa-user-shield"></i>
            </div>
            <div>
                <h1 class="hero-heading">Access Control & RBAC (BDMS)</h1>
                <div class="hero-subheading">
                    Manage role-based user groups, server access grants, and environment-level permissions (Production, Staging, Dev).
                </div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    groups = db.get_all_user_groups()
    grants = db.get_all_access_grants()
    servers = db.get_all_servers()

    col_g, col_grants = st.columns([1, 1.2])

    with col_g:
        st.subheader("👥 User Groups & Roles")
        if not groups:
            st.info("No user groups found.")
        else:
            for g in groups:
                st.markdown(f"""
                <div style="background:#ffffff;border:1px solid #e2e8f0;border-radius:8px;padding:0.75rem 1rem;margin-bottom:0.5rem;">
                    <div style="font-weight:700;color:#0f172a;">{g['name']}</div>
                    <div style="font-size:0.75rem;color:#64748b;">Role: <code>{g['role']}</code> · Created: {g['created_at']}</div>
                    <div style="font-size:0.7rem;color:#94a3b8;">{g.get('description') or ''}</div>
                </div>
                """, unsafe_allow_html=True)

        with st.expander("➕ Create User Group"):
            with st.form("form_create_group"):
                g_name = st.text_input("Group Name", placeholder="e.g. DevOps Engineers")
                g_role = st.selectbox("Role Permission", ["SUPER_ADMIN", "MANAGER", "DEVELOPER", "READ_ONLY"])
                g_desc = st.text_input("Description", placeholder="Full permissions on infrastructure")
                if st.form_submit_button("Create Group", type="primary"):
                    if g_name:
                        db.add_user_group(g_name, g_desc, g_role)
                        st.success(f"Group '{g_name}' created!")
                        time.sleep(0.8)
                        st.rerun()

    with col_grants:
        st.subheader("🔐 Environment Access Grants")
        if not grants:
            st.info("No access grants configured yet.")
        else:
            for a in grants:
                st.markdown(f"""
                <div style="background:#ffffff;border:1px solid #e2e8f0;border-radius:8px;padding:0.75rem 1rem;margin-bottom:0.5rem;display:flex;justify-content:space-between;align-items:center;">
                    <div>
                        <div style="font-weight:700;font-size:0.9rem;">{a.get('group_name') or 'Group'} ➔ {a.get('server_name') or 'Server'}</div>
                        <div style="font-size:0.75rem;color:#64748b;">Environment: <code>{a['environment']}</code> · Role: <code>{a['role']}</code></div>
                    </div>
                    <span style="background:#f1f5f9;color:#0f172a;font-weight:600;font-size:0.7rem;padding:0.2rem 0.5rem;border-radius:4px;">{a['environment']}</span>
                </div>
                """, unsafe_allow_html=True)

        with st.expander("➕ Grant New Access"):
            with st.form("form_add_grant"):
                g_opts = {g['name']: g['id'] for g in groups}
                s_opts = {f"{s['name']} ({s['host']})": s['id'] for s in servers}
                s_opts["All Servers"] = None
                sel_grp = st.selectbox("Select Group", list(g_opts.keys()) if g_opts else ["None"])
                sel_srv = st.selectbox("Select Server", list(s_opts.keys()))
                sel_env = st.selectbox("Environment", ["Production", "Staging", "Development", "DR"])
                sel_rl  = st.selectbox("Grant Role", ["SUPER_ADMIN", "MANAGER", "DEVELOPER", "VIEWER"])

                if st.form_submit_button("Grant Permission", type="primary"):
                    if g_opts:
                        gid = g_opts[sel_grp]
                        sid = s_opts[sel_srv]
                        db.add_access_grant(gid, sid, sel_env, sel_rl)
                        st.success("Access grant saved!")
                        time.sleep(0.8)
                        st.rerun()


# ── 7. Comprehensive Audit Log Page ───────────────────────────────────────────

def render_audit_page(ss):
    st.markdown("""
    <div class="hero-banner-card">
        <div style="display:flex;align-items:center;gap:1.1rem;">
            <div class="hero-bot-avatar" style="background:#f8fafc;color:#0f172a;border:1px solid #cbd5e1;">
                <i class="fas fa-clipboard-check"></i>
            </div>
            <div>
                <h1 class="hero-heading">Audit & Security Activity Log (BDMS)</h1>
                <div class="hero-subheading">
                    Full immutable audit history of deployments, server commands, database backups, and access changes.
                </div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    logs = db.get_audit_log(limit=100)

    col_flt1, col_flt2 = st.columns([2, 1])
    with col_flt1:
        search_term = st.text_input("Filter Audit Logs", placeholder="Search by event, user, server...")
    with col_flt2:
        event_types = ["ALL"] + sorted(list(set(l.get("event") for l in logs if l.get("event"))))
        selected_type = st.selectbox("Event Type", event_types)

    filtered_logs = logs
    if selected_type != "ALL":
        filtered_logs = [l for l in filtered_logs if l.get("event") == selected_type]
    if search_term:
        filtered_logs = [l for l in filtered_logs if search_term.lower() in str(l).lower()]

    if not filtered_logs:
        st.info("No audit logs match your filter criteria.")
    else:
        log_rows = []
        for l in filtered_logs:
            log_rows.append({
                "Timestamp": l["created_at"],
                "Event": l["event"],
                "User": l.get("user") or "system",
                "Entity": f"{l.get('entity_type') or 'system'}:{l.get('entity_id') or '-'}",
                "Details": l.get("data")[:120] if l.get("data") else ""
            })
        st.dataframe(pd.DataFrame(log_rows), use_container_width=True)


# ── 8. Applications & Environment (.env) Editor Page ──────────────────────────

def render_apps_page(ss, start_agent_fn):
    st.markdown("""
    <div class="hero-banner-card">
        <div style="display:flex;align-items:center;gap:1.1rem;">
            <div class="hero-bot-avatar" style="background:#faf5ff;color:#9333ea;">
                <i class="fas fa-boxes"></i>
            </div>
            <div>
                <h1 class="hero-heading">Applications & Stack Management</h1>
                <div class="hero-subheading">
                    Application repositories, git commit inspector, live .env environment variable editor, and AI chat.
                </div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    tab_apps, tab_env, tab_chat = st.tabs(["📦 Application Inventory", "📝 .env Environment Editor", "🤖 AI DevOps Assistant"])

    with tab_apps:
        # Known repositories/apps in the workspace
        workspace_apps = [
            {"name": "sample-app", "path": "sample-app", "framework": "FastAPI / Python", "port": 8000},
            {"name": "devLog-app", "path": "devLog-app", "framework": "Flask / Python", "port": 5000},
            {"name": "broken-app", "path": "broken-app", "framework": "FastAPI (Broken Test)", "port": 8000},
            {"name": "project1", "path": "repos/project1", "framework": "HTML / Python / Java", "port": 80},
        ]

        cols = st.columns(2)
        for i, a in enumerate(workspace_apps):
            with cols[i % 2]:
                st.markdown(f"""
                <div style="background:#ffffff;border:1px solid #e2e8f0;border-radius:10px;padding:1rem;margin-bottom:0.8rem;">
                    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.4rem;">
                        <span style="font-weight:700;font-size:1rem;color:#0f172a;">📦 {a['name']}</span>
                        <span style="font-size:0.7rem;background:#eff6ff;color:#2563eb;padding:0.2rem 0.5rem;border-radius:4px;font-weight:600;">Port {a['port']}</span>
                    </div>
                    <div style="font-size:0.8rem;color:#64748b;margin-bottom:0.6rem;">
                        Framework: <b>{a['framework']}</b><br>Path: <code>{a['path']}</code>
                    </div>
                </div>
                """, unsafe_allow_html=True)

                c_a1, c_a2 = st.columns(2)
                with c_a1:
                    if st.button("🚀 Quick Deploy", key=f"qdep_{a['name']}", type="primary", use_container_width=True):
                        ss.repo_input = a["path"]
                        ss.app_port = a["port"]
                        ss.page = "deploy"
                        st.rerun()
                with c_a2:
                    if st.button("📝 Edit .env", key=f"qenv_{a['name']}", use_container_width=True):
                        ss.selected_env_app = a["path"]
                        ss.page = "apps"
                        st.rerun()

    with tab_env:
        st.subheader("Application Environment (.env) Variable Editor")
        st.caption("Safely inspect, update, and persist application configuration secrets without opening a terminal.")

        env_options = [
            ".env",
            "devLog-app/.env",
            "sample-app/.env",
            "broken-app/.env"
        ]
        chosen_env = st.selectbox("Select Target .env File", env_options, index=0)
        env_content = bdms_core.read_app_env(chosen_env)

        new_env_content = st.text_area("Environment Configuration", value=env_content, height=220)
        if st.button("💾 Save .env File", type="primary"):
            bdms_core.write_app_env(chosen_env, new_env_content)
            db.audit("env_update", file=chosen_env, user="Sharmila L")
            st.success(f"Environment variables saved to '{chosen_env}' successfully!")
            time.sleep(0.8)
            st.rerun()

    with tab_chat:
        st.subheader("AI DevOps Assistant")
        for e in ss.events:
            if e["type"] == "user":
                with st.chat_message("user"):
                    st.write(e["text"])
            elif e["type"] == "summary":
                with st.chat_message("assistant"):
                    st.write(e["text"])
            elif e["type"] == "tool":
                with st.chat_message("assistant"):
                    st.write(f"⚙️ Calling tool: `{e['name']}`")

        chat_input = st.chat_input("Ask AI agent to inspect server, fix deployment, or backup database...")
        if chat_input:
            start_agent_fn(chat_input.strip())
            st.rerun()
