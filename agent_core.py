"""
Enhanced agent core — uses Gemini + MCP for automated DevOps deployments.
Supports remote SSH servers, multiple deployment types, real-time log streaming.
"""
import asyncio, json, os, sys, time
from datetime import datetime
from dotenv import load_dotenv
from google import genai
from google.genai import types
from google.genai.errors import ServerError, ClientError
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import database as db

load_dotenv()

client = genai.Client(
    api_key=os.getenv("GEMINI_API_KEY"),
    http_options=types.HttpOptions(timeout=90000),
)

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
MODELS = [MODEL, "gemini-3.1-flash-lite", "gemini-3.8-flash", "gemini-3.5-flash-lite"]
MAX_STEPS = 30

NEEDS_APPROVAL = {
    "docker_stop", "docker_compose_down"
}

SYSTEM = """You are an expert AI DevOps agent. You deploy, monitor, debug and fix applications automatically.

CAPABILITIES:
- Deploy apps natively via Nginx (reverse proxy, virtual hosts, static web serving)
- Deploy apps via Docker and Docker Compose when requested
- Clone git repositories and deploy from source
- Health check via HTTP and TCP
- Get container/application/nginx logs to diagnose failures
- Query Prometheus metrics, check Grafana
- Write, enable, and reload Nginx configuration
- Deploy to remote servers via SSH (password or key-based auth)

RULES:
1. STRICT DEPLOYMENT STRATEGY COMPLIANCE:
   - If the user or deployment strategy requests NGINX (or "No Docker"): DO NOT USE DOCKER! Do NOT call docker_build, docker_run, or docker_compose. Instead:
     * Clone or inspect the repository.
     * If it is a backend app (Python, Node.js, Go, FastAPI, Flask, etc.): start the application process directly or as a background service on a local port.
     * Configure Nginx with a reverse proxy (proxy_pass http://127.0.0.1:<port>) using nginx_write_config / nginx_reload or ssh_run.
     * If it is a static web app (HTML/CSS/JS or frontend build): configure Nginx to serve the directory directly as the web root (root /path/to/site;).
   - If the user requests DOCKER or DOCKER COMPOSE: then and only then use Docker tools (docker_build, docker_run, docker_compose_up, ssh_docker_run).
2. When deploying to a remote server: use ssh_run or ssh_docker_run with the provided credentials.
   If deploying via Nginx on remote server: install/verify Nginx, write /etc/nginx/sites-available/<app>, symlink to /etc/nginx/sites-enabled/, and run sudo nginx -t && sudo systemctl reload nginx.
3. Always run health_check or tcp_check after deployment.
4. If health_check FAILS: call docker_logs, process logs, or nginx logs (e.g. /var/log/nginx/error.log) immediately to diagnose.
5. Show the actual log lines that indicate the error.
6. Attempt up to 2 auto-fixes: read relevant files, patch them, redeploy.
7. If still failing after 2 attempts: report clearly with the exact error from logs.
8. NEVER claim success without a passing health_check or tcp_check.
9. Support app types: Node.js, Python, Java, Go, PHP, React, Vue, static sites.
10. End with a clear summary: URL, status, deployment method (Nginx or Docker), any warnings.
11. PORT CONFLICT SAFETY: Before binding or starting an application on a port (e.g. 3000, 5000), verify that another application is not already running on it. If another application is actively running on that port, DO NOT kill it unless force override was explicitly instructed. Instead, report a port collision error immediately.

When deployment succeeds:
- Report: app URL, server IP:port, deployment method (Nginx / Docker), service name

When deployment fails:
- Report: exact error from logs, what was tried, what to fix manually
"""


def audit(event, **data):
    try:
        db.audit(event, **data)
    except Exception:
        pass


def generate(contents, config, emit):
    for model in dict.fromkeys(MODELS):
        for attempt in range(2):
            try:
                return client.models.generate_content(
                    model=model, contents=contents, config=config
                )
            except ServerError as se:
                emit({"type": "notice", "text": f"⏳ {model} busy, retry {attempt + 1}/2..."})
                time.sleep(2)
            except ClientError as e:
                emit({"type": "notice", "text": f"⚠️ {model} error ({e.code}), trying next model..."})
                break
            except Exception as e:
                emit({"type": "notice", "text": f"⚠️ {model} ({e}), switching model..."})
                break
    raise RuntimeError("All Gemini models unavailable. Please try again in a few minutes.")


async def run_agent(user_msg: str, emit, ask_approval, server_context: dict = None, auto_approve: bool = True):
    """
    Run the DevOps agent.
    server_context: optional dict with {host, port, username, password, key_path}
    """
    # Build enriched message with server context
    enriched_msg = user_msg
    if server_context and server_context.get("host"):
        host = server_context['host']
        user = server_context.get('username', 'ubuntu')
        app_name = server_context.get('app_name', '')
        saved_key_file = os.path.join(os.path.dirname(__file__), ".saved_keys", f"{host}.pem")
        effective_key = saved_key_file if os.path.exists(saved_key_file) else server_context.get("key_path")

        ctx_parts = [f"\nSERVER CONTEXT (use these credentials for SSH deployment):"]
        ctx_parts.append(f"  Host: {host}")
        ctx_parts.append(f"  SSH Port: {server_context.get('ssh_port', 22)}")
        ctx_parts.append(f"  Username: {user}")
        if app_name:
            ctx_parts.append(f"  App Directory on Server: /home/{user}/{app_name}")
        if server_context.get("password"):
            ctx_parts.append(f"  Password: {server_context['password']}")
        if effective_key:
            ctx_parts.append(f"  SSH Key: {effective_key}")
        if server_context.get("external_port"):
            ctx_parts.append(f"  External Port (Public / Nginx): {server_context['external_port']}")
        elif server_context.get("app_port"):
            ctx_parts.append(f"  App Port (host): {server_context['app_port']}")
        if server_context.get("internal_port"):
            ctx_parts.append(f"  Internal Port (Application backend): {server_context['internal_port']}")
        if server_context.get("domain"):
            ctx_parts.append(f"  Domain: {server_context['domain']}")
        enriched_msg = user_msg + "\n" + "\n".join(ctx_parts)

    params = StdioServerParameters(command=sys.executable, args=["mcp_server.py"])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools

            declarations = [
                types.FunctionDeclaration(
                    name=t.name,
                    description=t.description,
                    parameters_json_schema=t.inputSchema,
                )
                for t in tools
            ]
            config = types.GenerateContentConfig(
                system_instruction=SYSTEM,
                tools=[types.Tool(function_declarations=declarations)],
                automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                temperature=0.1,
            )

            audit("user_request", text=enriched_msg)
            contents = [types.Content(role="user", parts=[types.Part(text=enriched_msg)])]

            step_count = 0
            for step in range(MAX_STEPS):
                step_count += 1
                emit({"type": "step", "step": step_count})

                resp = await asyncio.to_thread(generate, contents, config, emit)
                calls = resp.function_calls

                if not calls:
                    text = resp.text or ""
                    emit({"type": "summary", "text": text})
                    audit("agent_summary", text=text)
                    return

                contents.append(resp.candidates[0].content)
                parts = []

                for fc in calls:
                    args = dict(fc.args or {})
                    emit({"type": "tool", "name": fc.name, "args": args})

                    cmd_str = args.get("command", "") or f"{fc.name}({args})"
                    target_str = f"{args.get('username','ubuntu')}@{args.get('host', 'remote')}" if "host" in args else "Local Host"
                    emit({
                        "type": "cmd_running",
                        "desc": f"Agent Step {step_count}: {fc.name}",
                        "command": cmd_str,
                        "target": target_str,
                        "step_num": step_count,
                        "total_steps": MAX_STEPS
                    })

                    ok = True
                    if not auto_approve and fc.name in NEEDS_APPROVAL:
                        ok = await asyncio.to_thread(ask_approval, fc.name, args)

                    if not ok:
                        text = "DENIED_BY_HUMAN: the user rejected this action."
                        audit("denied", tool=fc.name, args=args)
                        emit({"type": "denied", "name": fc.name})
                    else:
                        try:
                            result = await session.call_tool(fc.name, args)
                            text = result.content[0].text if result.content else ""
                            audit("tool_call", tool=fc.name, args=args,
                                  result=text[:500])
                        except Exception as e:
                            text = f"TOOL ERROR: {e}"
                            audit("tool_error", tool=fc.name, error=str(e))

                        # Detect errors/failures in tool output
                        text_lower = text.lower()
                        is_actual_error = False
                        if text.startswith("TOOL ERROR:") or text.startswith("COMMAND ERROR:") or text.startswith("SSH ERROR:") or text.startswith("ERROR:"):
                            is_actual_error = True
                        elif fc.name in ("health_check", "tcp_check") and ("fail" in text_lower or "refused" in text_lower or "50" in text):
                            is_actual_error = True
                        elif fc.name in ("docker_logs", "ssh_get_logs") and any(k in text_lower for k in ("traceback (most recent call last)", "fatal error", "panic:", "exception:")):
                            is_actual_error = True
                        elif fc.name in ("docker_build", "docker_run", "docker_compose_up", "ssh_docker_run") and ("error" in text_lower or "failed" in text_lower):
                            is_actual_error = True

                        emit({
                            "type": "log_entry",
                            "entry": {
                                "step": f"Step {step_count}: {fc.name}",
                                "command": cmd_str,
                                "status": "error" if is_actual_error else "success",
                                "duration": "LLM Step",
                                "output": text[:400]
                            }
                        })

                        if is_actual_error:
                            emit({"type": "log_error", "name": fc.name, "text": text})
                        else:
                            emit({"type": "result", "name": fc.name, "text": text})

                    parts.append(
                        types.Part.from_function_response(
                            name=fc.name, response={"result": text}
                        )
                    )

                contents.append(types.Content(role="user", parts=parts))

            emit({"type": "notice", "text": "⚠️ Max steps reached. Agent stopped."})
            audit("stopped", reason="max steps")