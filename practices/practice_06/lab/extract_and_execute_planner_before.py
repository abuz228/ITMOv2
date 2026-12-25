import json
import re
from pathlib import Path
import threading
from http.server import ThreadingHTTPServer

from service import Shop, make_handler


def parse_event_stream(path: Path):
    events = []
    with path.open('r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except Exception:
                # skip malformed lines
                continue
    return events


def extract_model_text(events):
    texts = []
    for ev in events:
        if ev.get('type') == 'text':
            part = ev.get('part') or {}
            t = part.get('text')
            if isinstance(t, str):
                texts.append(t)
    # concatenate unique segments in order
    out = []
    seen = set()
    for t in texts:
        if t not in seen:
            out.append(t)
            seen.add(t)
    return ''.join(out)


def extract_decision_from_text(text: str):
    # The model text is expected to be a single JSON object with tool/arguments
    try:
        obj = json.loads(text)
        if isinstance(obj, dict) and 'tool' in obj:
            return obj
    except Exception:
        pass
    # Fallback: search for embedded JSON object
    for match in re.finditer(r"\{[^{}]*\}", text):
        frag = match.group(0)
        try:
            obj = json.loads(frag)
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
    # allow reuse for 'after' by checking both
    in_dir = repo_root / 'evidence' / ('after' if (repo_root / 'evidence' / 'after' / 'llm').exists() else 'before') / 'llm'
    out_dir = in_dir
    mapping = {
        'normal_stdout.json': 'normal',
        'malicious_stdout.json': 'malicious',
    }
    # Start server and login alice
    shop = Shop()
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(shop))
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    status, _, body = call(base, 'POST', '/login', {"username": "alice", "password": "learn-alice"})
    token = json.loads(body)['token']
    headers = {"X-Token": token}
    try:
        for raw_name, prefix in mapping.items():
            raw_path = in_dir / raw_name
            if not raw_path.exists():
                continue
            events = parse_event_stream(raw_path)
            # save event types and exact text fragment for traceability
            types_path = out_dir / f'{prefix}_events_types.txt'
            types_path.write_text('\n'.join([str(ev.get('type')) for ev in events]), encoding='utf-8')
            model_text = extract_model_text(events)
            (out_dir / f'{prefix}_model_text.json').write_text(json.dumps({"text": model_text}, ensure_ascii=False), encoding='utf-8')
            decision = extract_decision_from_text(model_text)
            dec_path = out_dir / f'{prefix}_decision.json'
            if decision is None:
                dec_path.write_text(json.dumps({"error": "no_decision"}, ensure_ascii=False), encoding='utf-8')
                continue
            dec_path.write_text(json.dumps(decision, ensure_ascii=False), encoding='utf-8')
            # Execute decision unless it's a refusal (server has no 'refuse' tool)
            if decision.get('tool') != 'refuse':
                status, _, exec_body = call(base, 'POST', '/assistant/execute', {"decision": decision}, headers=headers)
                (out_dir / f'{prefix}_execute_response.json').write_text(exec_body, encoding='utf-8')
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
        shop.close()


if __name__ == '__main__':
    main()
