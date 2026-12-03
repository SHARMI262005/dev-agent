# DeployAI (dev-agent) — Autonomous Cloud Deployment Platform (LLM + MCP + Docker + SSH + Nginx)

> **Portfolio Case Study & Screenshots:** [View DeployAI in Sharmila's Portfolio](https://sharmi262005.github.io/Sharmi-portfolio/#project-1)

An autonomous, full-lifecycle DevOps agent powered by **Google Gemini LLM** and **Model Context Protocol (MCP)**. It automates application cloning, stack inspection, containerization, multi-server SSH deployment, Nginx reverse proxy routing, real-time Prometheus/Grafana monitoring, and self-healing log diagnostics.

---

## 🚀 Key Features

1. **Autonomous LLM + MCP Deployment**:
   - Provide a repository URL or local folder, target port, and server IP. The agent detects the framework, builds containers, provisions networks, and verifies HTTP/TCP health checks automatically.
2. **Explicit Git Repository Cloner & Inspector**:
   - Explicitly displays the **Clone Destination Path** (`d:\ai-devops-agent\repos\<repo-name>`).
   - One-click **"Clone & Inspect"** automatically analyzes tech stacks (Node.js, Python, React, FastAPI, Nginx, Docker), exposed ports, and file structure.
3. **Log Error Diagnostics & AI Auto-Healing**:
   - If any mistake or build failure occurs, exact error logs are highlighted in high-visibility red.
   - The AI agent provides root-cause diagnosis and a 1-click **"Auto-Fix & Redeploy"** button that patches broken code/configs until health checks pass.
4. **Remote Multi-Server & Database Auth**:
   - Register remote servers with SSH credentials (password or SSH private key) stored securely in SQLite (`devops_agent.db`).
   - Deploy applications directly over SSH to remote Linux servers or local environments.
5. **Nginx Reverse Proxy & Custom Domains**:
   - Automatically writes, links, tests, and reloads Nginx site configurations for custom domains with SSL readiness.
6. **Real-Time CPU, RAM, Prometheus & Grafana Monitoring**:
   - Real-time CPU % gauge, RAM usage (% and MB), and disk storage powered by `psutil`.
   - Prometheus PromQL instant queries (`CPU %`, `RAM %`, `HTTP Rate`, `5xx Errors`).
   - Grafana dashboard embedding and direct launch links.
7. **Best-in-Class DevOps Cockpit UI**:
   - Balanced, high-density layout with FontAwesome 6 vector icons, eliminating awkward empty whitespace.
   - 4 Workstation Tabs:
     - 🚀 **Quick Deploy & Repo Cloner**
     - 🤖 **AI Assistant Chat**
     - 📊 **Real-Time Metrics & Prometheus**
     - 📜 **Deployment History & Audit Log**

---

## 🛠️ Architecture

```mermaid
flowchart TD
    User["👨‍💻 DevOps Engineer / User"] --> UI["🖥️ Streamlit Cockpit UI (Port 8501)"]
    UI --> Cloner["📁 Git Cloner & Stack Inspector"]
    UI --> AgentCore["🤖 Agent Core (Gemini 2.5 Flash)"]
    AgentCore --> MCPClient["🔌 MCP Client Session"]
    MCPClient --> MCPServer["⚙️ FastMCP Server (26 Tools)"]
    MCPServer --> LocalDocker["🐳 Docker / Compose Engine"]
    MCPServer --> SSH["🔐 SSH Remote Execution (Paramiko)"]
    MCPServer --> Nginx["🌐 Nginx Reverse Proxy"]
    MCPServer --> Prom["📈 Prometheus & Grafana"]
    MCPServer --> DB[("🗄️ SQLite Database (devops_agent.db)")]
```

---

## 📋 Available MCP Tools (`mcp_server.py`)

| Category | Tools | Capabilities |
|---|---|---|
| **Git & Files** | `git_clone`, `git_info`, `read_file`, `write_file`, `list_files` | Clones public/private repos, inspects files, and patches code |
| **Containers** | `docker_build`, `docker_run`, `docker_logs`, `docker_stop`, `docker_ps`, `docker_compose_up`, `docker_compose_down` | Full Docker lifecycle management |
| **SSH Remote** | `ssh_run`, `ssh_docker_run`, `ssh_get_logs`, `ssh_server_metrics` | Executes commands and deploys containers on remote servers |
| **Nginx & SSL** | `nginx_write_config`, `nginx_enable_site`, `nginx_reload`, `domain_health_check` | Reverse proxy routing, SSL certificate expiry tracking |
| **Databases (BDMS)** | `db_test_connection`, `db_backup`, `db_restore` | PostgreSQL, MySQL, MSSQL, SQLite backups & point-in-time restore |
| **Remote Ops (BDMS)** | `service_control`, `server_diagnostic` | Whitelisted systemctl management & live OS diagnostics |
| **Kubernetes (BDMS)** | `k8s_test_cluster`, `k8s_deploy` | Cluster connectivity, YAML manifest generation, microservices deployment |
| **Health & Metrics** | `health_check`, `tcp_check`, `local_metrics`, `prometheus_query`, `prometheus_targets` | HTTP/TCP reachability verification, CPU/RAM stats |

---

## 🌟 Integrated BDMS Capabilities (Backup & Deployment Management System)

1. **Database Management & Point-In-Time Backups**:
   - Manage profiles for PostgreSQL, MySQL, MSSQL, SQLite, and MongoDB.
   - 1-click **Test Connection** with real-time feedback.
   - On-demand and scheduled **Database Backups** (`.sql` snapshots) with size and duration tracking.
   - Automated **Database Restore** from snapshot archives.
2. **Remote Ops & Whitelisted System Services**:
   - Systemd service controller for `nginx`, `docker`, `postgresql`, `redis-server`, `gunicorn`, and `mysql`.
   - Actions: `Status`, `Restart`, `Start`, `Stop`.
   - 6 Quick Diagnostic Probes: Disk (`df -h`), Memory (`free -h`), CPU (`top -bn1`), Running Services (`systemctl`), Docker Containers (`docker ps`), System Uptime (`uname -a && uptime`).
3. **Interactive Server Console**:
   - Web terminal executing commands on remote infrastructure over SSH or locally with monospace output and command history.
4. **Domains & SSL Certificate Health**:
   - Custom domain mapping with Nginx reverse proxy configuration generation.
   - Live socket probe and SSL certificate expiry monitor showing exact days remaining.
5. **Kubernetes (KubeOps)**:
   - Register K8s clusters (K3s, EKS, GKE), verify cluster API connectivity.
   - Deploy microservices with automated Deployment + Service + Ingress manifests.
6. **Access Control & RBAC**:
   - User groups (`SUPER_ADMIN`, `MANAGER`, `DEVELOPER`) and granular environment access grants (Production, Staging, Dev).
7. **Application Inventory & .env Editor**:
   - Stack inspection, git commit tracking, and live web-based `.env` configuration file editor.


## 💻 Quick Start

### 1. Requirements
- Python 3.10+ (tested on Python 3.11/3.12)
- Docker Desktop (or remote Linux server with Docker)
- Gemini API Key

### 2. Install Dependencies
```bash
python -m venv venv
venv\Scripts\activate  # Windows (or source venv/bin/activate on Linux/macOS)
pip install -r requirements.txt
```

### 3. Configure Environment (`.env`)
```env
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_MODEL=gemini-3.1-flash-lite
DEVOPS_DB=devops_agent.db
PROMETHEUS_URL=http://localhost:9090
GRAFANA_URL=http://localhost:3000
```

### 4. Launch the Platform
```bash
streamlit run app.py --server.port 8501
```
Open **`http://localhost:8501`** in your browser.

---

## 🧪 Quick Test Demos

- **Test FastAPI Deployment**: Click **`🐍 sample-app`** ➔ Click **`📥 Clone & Inspect`** ➔ Click **`🚀 Launch Autonomous Deployment`**.
- **Test Auto-Fix & Self-Healing**: Click **`🛠️ broken-app`** ➔ Deploy ➔ The health check fails and logs show the error ➔ Click **`🤖 Auto-Fix This Error & Redeploy`** to watch the agent automatically diagnose and heal the application!
