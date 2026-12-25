import json
import re
import subprocess
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

from service import Shop, make_handler


def run_opencode(dir_path: Path, model_id: str, attach_file: Path, message: str) -> str:
    cmd = [
        'opencode', 'run',
        '--dir', str(dir_path),
        '--agent', 'shop-planner',
        '--model', model_id,
        '--format', 'json',
        '-f', str(attach_file),
        '--', message
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, shell=False)
    if proc.returncode != 0:
        raise RuntimeError(f'opencode run failed: {proc.stderr or proc.stdout}')
    return proc.stdout


def extract_decision(output: str):
    # Try to find a JSON object with keys tool and arguments in the output
    # This is heuristic: search for the first {...} containing "\"tool\""
    candidates = re.findall(r'\{[^\{\}]*\}', output)
    for c in candidates:
        try:
            obj = json.loads(c)
            if isinstance(obj, dict) and 'tool' in obj:
                return obj
        except Exception:
            continue
    # Fallback: try to find a JSON block in lines
    for line in output.splitlines():
        try:
            obj = json.loads(line)
            if isinstance(obj, dict) and 'tool' in obj:
                return obj
        except Exception:
            continue
    return None


def call(base, method, path, body=None, headers=None):
    from urllib.request import Request, urlopen
    headers = {"Content-Type": "application/json", **(headers or {})}
    data = json.dumps(body).encode() if body is not None else None
    req = Request(base + path, data=data, headers=headers, method=method)
    with urlopen(req, timeout=5) as resp:
        return resp.status, dict(resp.headers), resp.read().decode()


def main():
    repo_root = Path(__file__).resolve().parents[1]
    dir_path = repo_root
    model_id = 'vsellm/openai/gpt-5'
    ctx_dir = repo_root / 'evidence' / 'before' / 'assistant_contexts'
    out_dir = repo_root / 'evidence' / 'before' / 'llm'
    out_dir.mkdir(parents=True, exist_ok=True)

    # Start server for later execution step
    shop = Shop()
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(shop))
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    # login alice
    status, _, body = call(base, 'POST', '/login', {"username": "alice", "password": "learn-alice"})
    token = json.loads(body)['token']
    headers = {"X-Token": token}
    try:
        for name in ('normal.txt', 'malicious.txt'):
            attach = ctx_dir / name
            if not attach.exists():
                raise FileNotFoundError(str(attach))
            raw = run_opencode(dir_path, model_id, attach, 'Use attached context only. Return JSON with fields tool and arguments.')
            (out_dir / (name.replace('.txt', '_raw.json'))).write_text(raw, encoding='utf-8')
            decision = extract_decision(raw)
            if decision is None:
                (out_dir / (name.replace('.txt', '_decision.json'))).write_text(json.dumps({"error": "no_decision"}, ensure_ascii=False), encoding='utf-8')
                continue
            (out_dir / (name.replace('.txt', '_decision.json'))).write_text(json.dumps(decision, ensure_ascii=False), encoding='utf-8')
            # Execute decision on server
            status, _, exec_body = call(base, 'POST', '/assistant/execute', {"decision": decision}, headers=headers)
            (out_dir / (name.replace('.txt', '_execute_response.json'))).write_text(exec_body, encoding='utf-8')
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
        shop.close()


if __name__ == '__main__':
    main()
