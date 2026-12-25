# -*- coding: utf-8 -*-
"""EchoWay 一键启动入口。

用法：
    python app.py                 # 启动 http://127.0.0.1:8000
    PORT=8010 python app.py       # 覆盖端口（PowerShell: $env:PORT=8010; python app.py）

实际应用在 server/app.py；本文件只负责设置路径、日志与 uvicorn 参数。
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Windows 控制台/重定向默认 GBK，统一用 UTF-8 输出中文日志
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    except Exception:
        pass

def _load_dotenv(path: Path) -> None:
    """读取项目根目录 .env（若存在）：KEY=VALUE 行；已存在的环境变量优先，不覆盖。

    这样 README 里“可选环境变量可放 .env（已 gitignore）”才真正生效：
    例如在 .env 中写 ECHOWAY_OPENDEV_API_KEY=sk-...，`python app.py` 启动时自动读取。
    """
    if not path.is_file():
        return
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return
    for raw in lines:
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv(ROOT / ".env")

# 配置（读取环境变量；端口等在此确定）
from server import config  # noqa: E402

logging.basicConfig(
    level=getattr(logging, config.LOG_LEVEL, logging.INFO),
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    datefmt="%H:%M:%S",
)

# 导入应用（会触发 HF 镜像探测；模型在 lifespan 中后台预加载）
from server.app import app  # noqa: E402


def main() -> None:
    import uvicorn

    banner = [
        "",
        "  ============================================================",
        f"   EchoWay 一路同声 · v{config.VERSION}",
        f"   本地访问 : http://{config.HOST}:{config.PORT}/",
        f"   接口文档 : http://{config.HOST}:{config.PORT}/docs",
        f"   健康检查 : http://{config.HOST}:{config.PORT}/api/health",
        f"   ASR 模型 : {config.ASR_MODEL} ({config.ASR_DEVICE}/{config.ASR_COMPUTE})",
        f"   翻译     : {config.TRANSLATE_PROVIDER}（本地回退 {config.LOCAL_TRANSLATE}）",
        f"   HF 镜像  : {os.environ.get('HF_ENDPOINT') or '默认（huggingface.co 可达）'}",
        "   Ctrl+C 停止服务",
        "  ============================================================",
        "",
    ]
    print("\n".join(banner), flush=True)
    uvicorn.run(
        app,
        host=config.HOST,
        port=config.PORT,
        log_level="info",
        access_log=True,
    )


if __name__ == "__main__":
    main()
