"""Wake page for the on-demand AWS deployment (Lambda, Python 3.12, public Function URL).

The EC2 VM that runs docker/compose.oracle.yml is stopped while nobody is calling
(scripts/idle_stop.sh powers it off). This always-on page starts it again:

    GET  /        the page: asks for the access code, starts the VM, waits, opens the call page
    GET  /status  {"state": "<EC2 state>", "ready": bool}
    POST /start   {"access_code": "..."}: starts the VM if it is stopped

"ready" means the call page's GET /api/ready answers 200, i.e. the agent is registered with
LiveKit (which it does only after the model server has loaded). The page then forwards to the
call page with #code=<access code> so it does not have to be typed twice.

Environment (set by scripts/deploy_wake.sh): INSTANCE_ID, SITE_URL (https://...), and
ACCESS_CODE_SHA256 (hex SHA-256 of web.access_code). Standard library + boto3 (in the runtime).
"""

import base64
import hashlib
import hmac
import json
import logging
import os
import urllib.error
import urllib.request

log = logging.getLogger()
log.setLevel(logging.INFO)

_ec2 = None


def ec2():
    global _ec2
    if _ec2 is None:
        import boto3  # in the Lambda runtime; imported lazily so the tests don't need it

        _ec2 = boto3.client("ec2")
    return _ec2


def instance_state() -> str:
    reply = ec2().describe_instances(InstanceIds=[os.environ["INSTANCE_ID"]])
    return reply["Reservations"][0]["Instances"][0]["State"]["Name"]


def site_ready() -> bool:
    url = os.environ["SITE_URL"].rstrip("/") + "/api/ready"
    try:
        with urllib.request.urlopen(url, timeout=3) as response:
            return response.status == 200
    except (urllib.error.URLError, OSError, ValueError):
        return False


def code_ok(code: str) -> bool:
    expected = os.environ.get("ACCESS_CODE_SHA256", "").lower()
    given = hashlib.sha256(code.encode()).hexdigest()
    # No configured hash means nobody can start the VM, not everybody.
    return bool(expected) and hmac.compare_digest(given, expected)


def _json(status: int, body: dict) -> dict:
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
        "body": json.dumps(body),
    }


def _body(event: dict) -> dict:
    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode()
    try:
        data = json.loads(raw or "{}")
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def status() -> dict:
    state = instance_state()
    return _json(200, {"state": state, "ready": state == "running" and site_ready()})


def start(event: dict) -> dict:
    code = _body(event).get("access_code")
    if not isinstance(code, str) or not code_ok(code):
        return _json(401, {"error": "bad_access_code", "detail": "wrong access code"})
    state = instance_state()
    if state == "stopped":
        ec2().start_instances(InstanceIds=[os.environ["INSTANCE_ID"]])
        log.info("starting %s", os.environ["INSTANCE_ID"])
        state = "pending"
    # "stopping": the page calls /start again until the VM has stopped and can be started.
    return _json(200, {"state": state})


def page() -> dict:
    html = PAGE.replace("__SITE_URL__", json.dumps(os.environ["SITE_URL"].rstrip("/")))
    return {
        "statusCode": 200,
        "headers": {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"},
        "body": html,
    }


def lambda_handler(event: dict, context: object = None) -> dict:
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("rawPath") or "/"
    try:
        if method == "GET" and path == "/":
            return page()
        if method == "GET" and path == "/status":
            return status()
        if method == "POST" and path == "/start":
            return start(event)
    except Exception as exc:  # AWS API errors: report them to the page instead of a bare 502
        log.exception("request failed")
        return _json(500, {"error": "aws_error", "detail": str(exc)})
    return _json(404, {"error": "not_found", "detail": f"{method} {path}"})


PAGE = """<!doctype html>
<html lang="ne">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Nepali Voice</title>
<style>
  :root { --bg: #f6f5f2; --card: #fff; --fg: #1d1d1f; --muted: #6b6b70; --accent: #c2410c;
          --border: #e4e2dc; --bad: #b91c1c; }
  @media (prefers-color-scheme: dark) {
    :root { --bg: #141416; --card: #1e1e21; --fg: #f2f2f3; --muted: #a0a0a8; --accent: #fb923c;
            --border: #2e2e33; --bad: #f87171; }
  }
  * { box-sizing: border-box; }
  body { margin: 0; min-height: 100vh; display: grid; place-items: center; padding: 16px;
         background: var(--bg); color: var(--fg);
         font: 16px/1.5 system-ui, -apple-system, "Segoe UI", "Noto Sans Devanagari", sans-serif; }
  main { width: 100%; max-width: 380px; background: var(--card); border: 1px solid var(--border);
         border-radius: 16px; padding: 28px 24px; text-align: center; }
  h1 { margin: 0 0 4px; font-size: 1.5rem; }
  p { margin: 0; color: var(--muted); }
  form { display: grid; gap: 10px; margin-top: 22px; }
  input, button { font: inherit; border-radius: 10px; padding: 12px 14px; width: 100%; }
  input { border: 1px solid var(--border); background: var(--bg); color: var(--fg); }
  button { border: 0; background: var(--accent); color: #fff; font-weight: 600; cursor: pointer; }
  button:disabled { opacity: .6; cursor: default; }
  #status { margin-top: 18px; min-height: 3em; }
  #status.bad { color: var(--bad); }
  .spin { display: inline-block; width: 14px; height: 14px; margin-right: 6px;
          vertical-align: -2px; border: 2px solid currentColor; border-right-color: transparent;
          border-radius: 50%; animation: s 0.8s linear infinite; }
  @keyframes s { to { transform: rotate(360deg); } }
</style>
</head>
<body>
<main>
  <h1>नेपाली भ्वाइस</h1>
  <p>Nepali Voice</p>
  <form id="form">
    <input id="code" type="password" autocomplete="current-password" required
           placeholder="पासकोड / Access code" aria-label="Access code">
    <button id="go" type="submit">सुरु गर्नुहोस् / Start</button>
  </form>
  <p id="status" role="status"></p>
</main>
<script>
(() => {
  const SITE = __SITE_URL__;
  const TIMEOUT_MS = 6 * 60 * 1000;
  const form = document.getElementById("form");
  const input = document.getElementById("code");
  const go = document.getElementById("go");
  const out = document.getElementById("status");
  const TEXT = {
    stopped: "सर्भर बन्द छ। / The server is off.",
    pending: "सर्भर सुरु हुँदैछ… / Starting the server…",
    running: "मोडेल लोड हुँदैछ… / Loading the models…",
    stopping: "सर्भर बन्द हुँदैछ, पर्खनुहोस्… / The server is stopping, please wait…",
    ready: "तयार! कल पेज खुल्दैछ… / Ready! Opening the call page…",
  };

  function show(text, { busy = false, bad = false } = {}) {
    out.className = bad ? "bad" : "";
    out.innerHTML = busy ? '<span class="spin"></span>' : "";
    out.append(text);
  }

  try { input.value = localStorage.getItem("wake-code") || ""; } catch {}

  async function api(path, body) {
    const opts = body ? { method: "POST", headers: { "Content-Type": "application/json" },
                          body: JSON.stringify(body) } : {};
    const r = await fetch(path, opts);
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw Object.assign(new Error(data.detail || r.statusText), { status: r.status });
    return data;
  }

  async function wake(code) {
    const deadline = Date.now() + TIMEOUT_MS;
    let first = true;
    while (Date.now() < deadline) {
      const s = await api("status");
      if (s.ready) {
        show(TEXT.ready, { busy: true });
        location.replace(SITE + "/#code=" + encodeURIComponent(code));
        return;
      }
      if (s.state === "stopped" || s.state === "stopping" || first) {
        const r = await api("start", { access_code: code });
        if (first) {
          try { localStorage.setItem("wake-code", code); } catch {}
          first = false;
        }
        show(TEXT[r.state] || r.state, { busy: true });
      } else {
        show(TEXT[s.state] || s.state, { busy: true });
      }
      await new Promise((res) => setTimeout(res, 3000));
    }
    throw new Error("timed out");
  }

  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const code = input.value.trim();
    if (!code) return;
    go.disabled = true;
    show("…", { busy: true });
    try {
      await wake(code);
    } catch (err) {
      go.disabled = false;
      if (err.status === 401) {
        try { localStorage.removeItem("wake-code"); } catch {}
        show("पासकोड मिलेन। / Wrong access code.", { bad: true });
      } else {
        show("सुरु हुन सकेन। फेरि प्रयास गर्नुहोस्। / Could not start: " + err.message,
             { bad: true });
      }
    }
  });

  api("status").then((s) => {
    if (s.ready) show("सर्भर चालू छ। / The server is on.");
    else show(TEXT[s.state] || s.state);
  }).catch(() => {});
})();
</script>
</body>
</html>
"""
