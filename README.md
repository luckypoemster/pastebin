# 在线剪贴板

贴一段文字，生成一个链接分享给别人打开看。

## 功能

- 首页新建分享（仅管理员）：标题（可选）+ 内容 + 管理员密码（`ADMIN_PASSWORD`），提交后生成 `/p/xxxxxx` 链接
- 打开分享链接查看内容（直接访问 `/xxxxxx` 也会自动跳到 `/p/xxxxxx`），可复制链接、查看纯文本原文（`/raw/xxxxxx`）
- 打开分享链接不需要密码；没设置 `ADMIN_PASSWORD` 时任何人都不能新建分享
- 删除受限：只有管理员能删。在分享页点「管理员删除」，输入环境变量 `ADMIN_PASSWORD` 的值；没设置这个变量时任何人都不能删除
- 首页列出最近 20 条分享，带浏览次数
- `/health`：健康检查接口，返回 `{"status": "ok"}`，供平台健康检查用
- `/status`：运行状态，显示主机名、Python 版本、内存占用、运行时间、服务器时间

## 技术

单文件 Python Flask 应用，依赖 Flask 和 psycopg（Postgres 驱动）。

- 启动：`python app.py`
- 监听 `$PORT` 环境变量，默认 5000
- 数据持久化：设置环境变量 `DATABASE_URL`（或 `POSTGRES_URL`）后，分享保存在 Postgres（例如 Neon 免费版），重启、重新部署都不会丢；表会自动创建
- 没设置数据库时数据存在内存里，重启就清空，只适合本地演示
- `/status` 里的 `storage` 字段显示当前用的是 `postgres` 或是 `memory`。访问https://pastebin-dusky.vercel.app/status，即可看到。

## 本地运行

```bash
pip install -r requirements.txt
python app.py
```

打开 http://localhost:5000

## 部署到容器平台

通用流程：把这个仓库连到平台，平台自动识别 Flask，启动命令填 `python app.py`，端口用平台给的 `$PORT`。部署完成后会给一个在线地址。

各平台细节（启动命令、端口、域名）以平台控制台为准。

## 实测记录

每测完一个平台加一行：

| 平台 | 地址 | 结果 | 备注 |
|---|---|---|---|
| Orkestr | 待填 | 待填 | |
| Vercel | https://pastebin-dusky.vercel.app | 通过 | 接 Neon Postgres 免费版（`DATABASE_URL`），分享链接重新部署后仍可打开 |
| | | | |
