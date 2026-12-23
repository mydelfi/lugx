"""WSGI entry point (PythonAnywhere and other WSGI hosts).

On PythonAnywhere, edit the WSGI configuration file to contain:

    import sys
    sys.path.insert(0, "/home/USERNAME/lugx")
    from wsgi import application

Same routes as server.py: /api/* plus the static site.
"""

import json
import urllib.parse

import server

server.init_db()

STATUS_TEXT = {
    200: "OK",
    201: "Created",
    400: "Bad Request",
    401: "Unauthorized",
    403: "Forbidden",
    404: "Not Found",
    405: "Method Not Allowed",
    409: "Conflict",
    500: "Internal Server Error",
}


def _status_line(code):
    return f"{code} {STATUS_TEXT.get(code, 'OK')}"


def _json_response(start_response, status, payload, cookie=None):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = [
        ("Content-Type", "application/json; charset=utf-8"),
        ("Content-Length", str(len(body))),
        ("Cache-Control", "no-store"),
    ]
    if cookie:
        headers.append(("Set-Cookie", cookie))
    start_response(_status_line(status), headers)
    return [body]


def _text_response(start_response, status, text):
    body = text.encode("utf-8")
    start_response(
        _status_line(status),
        [("Content-Type", "text/plain; charset=utf-8"), ("Content-Length", str(len(body)))],
    )
    return [body]


def _read_json(environ):
    try:
        length = int(environ.get("CONTENT_LENGTH") or 0)
    except ValueError:
        return None
    if length <= 0 or length > server.MAX_JSON_BODY:
        return None
    try:
        return json.loads(environ["wsgi.input"].read(length).decode("utf-8"))
    except Exception:
        return None


def application(environ, start_response):
    method = (environ.get("REQUEST_METHOD") or "GET").upper()
    path = environ.get("PATH_INFO") or "/"
    query = urllib.parse.parse_qs(environ.get("QUERY_STRING") or "")
    cookie = environ.get("HTTP_COOKIE") or ""
    secure = (
        environ.get("HTTP_X_FORWARDED_PROTO") == "https"
        or environ.get("wsgi.url_scheme") == "https"
    )

    if path.startswith("/api/"):
        if method not in ("GET", "POST"):
            return _json_response(start_response, 405, {"error": "Method not allowed."})
        conn = server.db()
        try:
            if method == "GET":
                status, payload, set_cookie = server.api_get_route(conn, path, query, cookie)
            else:
                body = _read_json(environ)
                status, payload, set_cookie = server.api_post_route(
                    conn, path, body, cookie, secure=secure
                )
        except Exception:
            return _json_response(start_response, 500, {"error": "Server error."})
        finally:
            conn.close()
        return _json_response(start_response, status, payload, set_cookie)

    if method not in ("GET", "HEAD"):
        return _text_response(start_response, 405, "Method not allowed")

    target, info = server.static_file(path)
    if target is None:
        code = info if isinstance(info, int) else 404
        return _text_response(start_response, code, "Forbidden" if code == 403 else "Not found")
    try:
        with open(target, "rb") as f:
            data = f.read()
    except OSError:
        return _text_response(start_response, 404, "Not found")

    start_response(
        "200 OK",
        [
            ("Content-Type", info),
            ("Content-Length", str(len(data))),
            ("Cache-Control", "no-cache"),
        ],
    )
    return [b""] if method == "HEAD" else [data]
