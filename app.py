"""在线剪贴板：贴一段文字，生成一个链接分享给别人。

通用部署测试程序：单文件、只依赖 Flask，任何能跑 Python 的容器平台都能部署。
- 首页：新建分享、最近的分享列表
- /p/<code>：查看一条分享
- /raw/<code>：查看纯文本原文
- /delete/<code>：删除一条分享（POST，需要管理员密码）
- /health：平台健康检查用，必须返回 200
- /status：运行状态（主机名、内存、运行时间等）

设置了 DATABASE_URL（或 POSTGRES_URL）环境变量时，数据保存在 Postgres 里，重启和重新部署都不会丢；
没设置时数据存在内存里，重启就清空，只适合本地演示。
启动：python app.py，监听 $PORT 环境变量（默认 5000）。
"""

import hmac
import os
import platform
import random
import resource
import socket
import string
import sys
import time

from flask import Flask, abort, jsonify, redirect, render_template_string, request, url_for

app = Flask(__name__)

STARTED = time.time()
PASTES = {}  # code -> {"title": str, "content": str, "created": float, "views": int}
MAX_CONTENT_LEN = 100000
# 新建和删除分享需要管理员密码；没设置 ADMIN_PASSWORD 时任何人都不能新建或删除。
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")

DATABASE_URL = os.environ.get("DATABASE_URL") or os.environ.get("POSTGRES_URL")
_table_ready = False

if DATABASE_URL:
    import psycopg
    from psycopg.rows import dict_row


def db():
    """每个请求开一个短连接（适合 Serverless），第一次使用时自动建表。"""
    global _table_ready
    # prepare_threshold=None：兼容 Neon 的连接池地址
    conn = psycopg.connect(DATABASE_URL, autocommit=True, row_factory=dict_row, prepare_threshold=None)
    if not _table_ready:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS pastes (
                code TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                created DOUBLE PRECISION NOT NULL,
                views INTEGER NOT NULL DEFAULT 0
            )"""
        )
        conn.execute("CREATE INDEX IF NOT EXISTS pastes_created_idx ON pastes (created DESC)")
        _table_ready = True
    return conn


def new_code(n=6):
    alphabet = string.ascii_letters + string.digits
    return "".join(random.choice(alphabet) for _ in range(n))


def save_paste(title, content):
    """保存一条分享，返回分享码（撞码就换一个重试）。"""
    created = time.time()
    if not DATABASE_URL:
        code = new_code()
        while code in PASTES:
            code = new_code()
        PASTES[code] = {"title": title, "content": content, "created": created, "views": 0}
        return code
    with db() as conn:
        while True:
            code = new_code()
            row = conn.execute(
                "INSERT INTO pastes (code, title, content, created) VALUES (%s, %s, %s, %s) "
                "ON CONFLICT (code) DO NOTHING RETURNING code",
                (code, title, content, created),
            ).fetchone()
            if row:
                return code


def get_paste(code, count_view=False):
    if not DATABASE_URL:
        p = PASTES.get(code)
        if p and count_view:
            p["views"] += 1
        return p
    with db() as conn:
        if count_view:
            sql = "UPDATE pastes SET views = views + 1 WHERE code = %s RETURNING *"
        else:
            sql = "SELECT * FROM pastes WHERE code = %s"
        return conn.execute(sql, (code,)).fetchone()


def delete_paste(code):
    if not DATABASE_URL:
        PASTES.pop(code, None)
        return
    with db() as conn:
        conn.execute("DELETE FROM pastes WHERE code = %s", (code,))


def recent_pastes(limit=20):
    if not DATABASE_URL:
        items = sorted(PASTES.items(), key=lambda kv: kv[1]["created"], reverse=True)[:limit]
        return [dict(p, code=code) for code, p in items]
    with db() as conn:
        return conn.execute(
            "SELECT code, title, created, views FROM pastes ORDER BY created DESC LIMIT %s", (limit,)
        ).fetchall()


def count_pastes():
    if not DATABASE_URL:
        return len(PASTES)
    with db() as conn:
        return conn.execute("SELECT COUNT(*) AS n FROM pastes").fetchone()["n"]


def is_admin():
    password = request.form.get("password") or ""
    return bool(ADMIN_PASSWORD) and hmac.compare_digest(password.encode(), ADMIN_PASSWORD.encode())


def fmt_time(ts):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))


def mem_mb():
    try:
        return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
    except Exception:
        return -1


INDEX_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>在线剪贴板</title>
<style>
body { font-family: system-ui, -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif; max-width: 720px; margin: 40px auto; padding: 0 16px; color: #222; line-height: 1.6; }
h1 { font-size: 28px; margin-bottom: 4px; }
.sub { color: #666; margin-top: 0; }
input[type=text], input[type=password], textarea { width: 100%; box-sizing: border-box; padding: 10px; font-size: 15px; border: 1px solid #ccc; border-radius: 6px; margin: 6px 0; }
textarea { min-height: 160px; resize: vertical; }
button { background: #2563eb; color: #fff; border: none; padding: 10px 22px; font-size: 15px; border-radius: 6px; cursor: pointer; }
button:hover { background: #1d4ed8; }
ul { list-style: none; padding: 0; }
li { border-bottom: 1px solid #eee; padding: 10px 0; display: flex; justify-content: space-between; align-items: center; gap: 12px; }
li a { color: #2563eb; text-decoration: none; }
li a:hover { text-decoration: underline; }
.meta { color: #888; font-size: 13px; white-space: nowrap; }
footer { margin-top: 32px; color: #888; font-size: 13px; }
footer a { color: #888; }
.empty { color: #999; }
.error { color: #c00; }
</style>
</head>
<body>
<h1>在线剪贴板</h1>
<p class="sub">贴一段文字，生成一个链接分享给别人打开看。</p>
{% if error %}<p class="error">{{ error }}</p>{% endif %}
<form action="/create" method="post">
<input type="text" name="title" maxlength="100" placeholder="标题（可选）" value="{{ title }}">
<textarea name="content" required maxlength="100000" placeholder="在这里粘贴文字……">
{{ content }}</textarea>
<input type="password" name="password" required autocomplete="current-password" placeholder="管理员密码">
<button type="submit">生成分享链接</button>
</form>
<h2>最近的分享（{{ count }} 条）</h2>
{% if pastes %}
<ul>
{% for p in pastes %}
<li>
<a href="/p/{{ p.code }}">{{ p.title|e }}</a>
<span class="meta">{{ p.time_str }} · {{ p.views }} 次浏览 · /p/{{ p.code }}</span>
</li>
{% endfor %}
</ul>
{% else %}
<p class="empty">还没有分享，来发第一条吧。</p>
{% endif %}
<footer>服务器时间 {{ server_time }} · 内存 {{ mem }} MB · 已运行 {{ uptime }} 秒 · <a href="/health">health</a> · <a href="/status">status</a></footer>
</body>
</html>"""

VIEW_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ paste.title|e }} - 在线剪贴板</title>
<style>
body { font-family: system-ui, -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif; max-width: 720px; margin: 40px auto; padding: 0 16px; color: #222; line-height: 1.6; }
h1 { font-size: 24px; }
.meta { color: #888; font-size: 14px; }
pre { background: #f6f6f6; padding: 16px; border-radius: 6px; white-space: pre-wrap; word-break: break-word; font-size: 15px; }
button, a.btn { background: #2563eb; color: #fff; border: none; padding: 8px 18px; font-size: 14px; border-radius: 6px; cursor: pointer; text-decoration: none; display: inline-block; margin-right: 8px; }
a.btn { background: #555; }
button.danger { background: #c00; }
a.home { color: #2563eb; }
input[type=password] { padding: 8px; font-size: 14px; border: 1px solid #ccc; border-radius: 6px; margin: 8px 8px 8px 0; }
</style>
</head>
<body>
<p><a class="home" href="/">← 返回首页</a></p>
<h1>{{ paste.title|e }}</h1>
<p class="meta">分享码 {{ code }} · {{ time_str }} · {{ paste.views }} 次浏览</p>
<pre>{{ paste.content|e }}</pre>
<p>
<button onclick="navigator.clipboard.writeText(location.href).then(()=>{this.textContent='已复制';})">复制链接</button>
<a class="btn" href="/raw/{{ code }}">查看原文</a>
</p>
{% if can_delete %}
<details>
<summary class="meta">管理员删除</summary>
<form action="/delete/{{ code }}" method="post" onsubmit="return confirm('确定删除这条分享吗？')">
<input type="password" name="password" required autocomplete="current-password" placeholder="管理员密码">
<button class="danger" type="submit">删除这条分享</button>
</form>
</details>
{% endif %}
</body>
</html>"""


@app.route("/")
def index(error="", title="", content=""):
    pastes = [
        {"code": p["code"], "title": p["title"], "time_str": fmt_time(p["created"]), "views": p["views"]}
        for p in recent_pastes()
    ]
    return render_template_string(
        INDEX_HTML,
        error=error,
        title=title,
        content=content,
        pastes=pastes,
        count=count_pastes(),
        server_time=fmt_time(time.time()),
        mem=mem_mb(),
        uptime=int(time.time() - STARTED),
    )


@app.route("/create", methods=["POST"])
def create():
    title = (request.form.get("title") or "").strip()[:100]
    content = (request.form.get("content") or "").strip()
    if not is_admin():
        # 带回已输入的内容，输错密码时不用重新粘贴
        return index(error="密码错误，没有新建分享的权限", title=title, content=content), 403
    if not content:
        return "内容不能为空", 400
    if len(content) > MAX_CONTENT_LEN:
        return "内容太长（最多 10 万字）", 400
    code = save_paste(title or "无标题", content)
    return redirect(url_for("view", code=code))


@app.route("/p/<code>")
def view(code):
    p = get_paste(code, count_view=True)
    if not p:
        abort(404)
    return render_template_string(
        VIEW_HTML, code=code, paste=p, time_str=fmt_time(p["created"]), can_delete=bool(ADMIN_PASSWORD)
    )


@app.route("/raw/<code>")
def raw(code):
    p = get_paste(code)
    if not p:
        abort(404)
    return p["content"], 200, {"Content-Type": "text/plain; charset=utf-8"}


@app.route("/delete/<code>", methods=["POST"])
def delete(code):
    if not is_admin():
        return "密码错误或没有删除权限", 403
    delete_paste(code)
    return redirect(url_for("index"))


@app.route("/health")
def health():
    return jsonify({"status": "ok", "uptime_seconds": int(time.time() - STARTED)})


@app.route("/status")
def status():
    return jsonify(
        {
            "hostname": socket.gethostname(),
            "python": sys.version.split()[0],
            "platform": platform.platform(),
            "port": int(os.environ.get("PORT", 5000)),
            "memory_mb": mem_mb(),
            "uptime_seconds": int(time.time() - STARTED),
            "server_time": fmt_time(time.time()),
            "storage": "postgres" if DATABASE_URL else "memory",
            "pastes": count_pastes(),
        }
    )


@app.route("/<code>")
def short_link(code):
    """/分享码 自动跳到 /p/分享码。"""
    if not get_paste(code):
        abort(404)
    return redirect(url_for("view", code=code))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
