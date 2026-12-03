# -*- coding: utf-8 -*-
"""平台数据库自动备份：sqlite3 在线备份 API（服务运行中也可做一致性备份）
→ gzip → 保留最近 14 份。用 python3 直接运行，无第三方依赖。

用法： python3 scripts/backup_db.py [DB路径] [备份目录]
缺省： DB=<项目>/data/platform.db（或 $WORKBENCH_DB），目录=<项目>/backups（或 $WORKBENCH_BACKUP_DIR）
"""
import gzip
import os
import shutil
import sqlite3
import sys
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = sys.argv[1] if len(sys.argv) > 1 else os.environ.get(
    "WORKBENCH_DB", os.path.join(BASE, "data", "platform.db"))
BACKUP_DIR = sys.argv[2] if len(sys.argv) > 2 else os.environ.get(
    "WORKBENCH_BACKUP_DIR", os.path.join(BASE, "backups"))
KEEP = 14


def main():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    tmp_path = os.path.join(BACKUP_DIR, f".tmp-{stamp}.db")
    out_path = os.path.join(BACKUP_DIR, f"platform-{stamp}.db.gz")
    src = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    try:
        dst = sqlite3.connect(tmp_path)
        try:
            src.backup(dst)  # 在线备份 API：一致性快照，不阻塞写入方太久
        finally:
            dst.close()
    finally:
        src.close()
    with open(tmp_path, "rb") as f_in, gzip.open(out_path, "wb") as f_out:
        shutil.copyfileobj(f_in, f_out)
    os.remove(tmp_path)
    files = sorted(f for f in os.listdir(BACKUP_DIR)
                   if f.startswith("platform-") and f.endswith(".db.gz"))
    for old in files[:-KEEP]:
        os.remove(os.path.join(BACKUP_DIR, old))
    print(f"backup ok: {out_path} ({os.path.getsize(out_path)} bytes), "
          f"kept {min(len(files), KEEP)}")


if __name__ == "__main__":
    main()
