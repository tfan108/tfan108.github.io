#!/usr/bin/env python3
"""Read Scholar on the owner's PC, update the metrics branch and verify deployment.

Uses the existing Git credential manager. No tokens are written to files or logs.
The Windows task is installed by the knowledge library's maintenance tool.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import requests
from bs4 import BeautifulSoup
import yaml

try:
    from . import update_metrics as metrics_tool
except ImportError:
    import update_metrics as metrics_tool

REPO = "tfan108/tfan108.github.io"
ROOT = Path(__file__).resolve().parents[1]
LOG = logging.getLogger("homepage-scholar")


def save_json(path: Path, value: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


class GitHub:
    def __init__(self):
        git = shutil.which("git") or r"C:\Program Files\Git\cmd\git.exe"
        result = subprocess.run(
            [git, "credential", "fill"], input="protocol=https\nhost=github.com\n\n",
            capture_output=True, text=True, timeout=30, cwd=ROOT,
            env=dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="Never"),
        )
        credential = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
        if not credential.get("password"):
            raise RuntimeError("本机 GitHub 登录不可用，请重新登录 Git 凭据管理器后重试")
        self.session = requests.Session()
        self.session.auth = (credential.get("username") or "x-access-token", credential["password"])
        self.session.headers.update({"Accept": "application/vnd.github+json",
                                     "User-Agent": "FanTang-homepage-local-scholar"})

    def request(self, method: str, path: str, *, expected=(200,), **kwargs):
        response = self.session.request(method, f"https://api.github.com/repos/{REPO}/{path}",
                                        timeout=35, **kwargs)
        if response.status_code not in expected:
            # Do not print request headers, credentials or entire request/response objects.
            raise RuntimeError(f"GitHub {method} {path.split('?')[0]} 返回 HTTP {response.status_code}")
        return response

    def read_metrics(self):
        response = self.request("GET", "contents/metrics.json", params={"ref": "metrics"}).json()
        data = json.loads(base64.b64decode(response["content"]).decode("utf-8"))
        return response["sha"], data

    def upload_scholar(self, scholar: dict):
        for _ in range(3):
            sha, current = self.read_metrics()
            remote_scholar = current.get("scholar") or {}
            if remote_scholar.get("fetched_at", "") > scholar["fetched_at"]:
                return remote_scholar, None
            # Only replace Scholar; keep current GitHub stars and any other sections.
            current["scholar"] = scholar
            encoded = base64.b64encode((json.dumps(current, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
            response = self.request("PUT", "contents/metrics.json", expected=(200, 201, 409), json={
                "branch": "metrics", "sha": sha, "content": encoded.decode("ascii"),
                "message": f"Refresh Scholar from local PC ({scholar['updated']})",
            })
            if response.status_code != 409:
                return scholar, response.json()["commit"]["sha"]
        raise RuntimeError("metrics 分支同时被其他更新修改，连续重试后仍冲突；等待下次任务重试")

    def dispatch_and_wait(self):
        started = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=5)
        self.request("POST", "actions/workflows/deploy.yml/dispatches", expected=(204,), json={"ref": "master"})
        deadline, run_id, run_url = time.monotonic() + 600, None, None
        while time.monotonic() < deadline:
            if run_id is None:
                runs = self.request("GET", "actions/workflows/deploy.yml/runs", params={
                    "event": "workflow_dispatch", "per_page": 5,
                }).json().get("workflow_runs", [])
                candidates = [r for r in runs if
                              dt.datetime.fromisoformat(r["created_at"].replace("Z", "+00:00")) >= started]
                if candidates:
                    run_id, run_url = candidates[0]["id"], candidates[0]["html_url"]
                    LOG.info("已触发网站发布：%s", run_url)
            else:
                run = self.request("GET", f"actions/runs/{run_id}").json()
                if run["status"] == "completed":
                    if run["conclusion"] != "success":
                        raise RuntimeError(f"GitHub 发布未成功（{run['conclusion']}）：{run_url}")
                    return run_url
            time.sleep(10)
        raise RuntimeError(f"等待网站发布超过 10 分钟：{run_url or '尚未找到运行记录'}")


def verify_live(scholar: dict) -> None:
    deadline = time.monotonic() + 120
    session = requests.Session()
    session.headers.update({"User-Agent": "FanTang-homepage-verification", "Cache-Control": "no-cache"})
    while time.monotonic() < deadline:
        response = session.get("https://tfan108.github.io/publications/", timeout=30)
        if response.status_code == 200:
            soup = BeautifulSoup(response.text, "html.parser")
            count = soup.select_one(".profile-stats strong")
            note = soup.select_one(".data-note")
            if (count and note and count.get_text(strip=True).replace(",", "") == str(scholar["citations"])
                    and scholar["updated"] in note.get_text()):
                return
        time.sleep(10)
    raise RuntimeError("部署已完成，但线上引用数或日期尚未匹配；等待下次任务重试")


def run(state_dir: Path, force: bool = False, min_interval_hours: int = 12) -> int:
    state_path = state_dir / "state.json"
    previous = metrics_tool.load_json(state_path)
    if not force and metrics_tool.scholar_is_fresh(
            {"scholar": {"fetched_at": previous.get("last_success_at")}}, min_interval_hours):
        LOG.info("最近 %s 小时内已完成更新与线上核验，本次跳过重复运行", min_interval_hours)
        return 0
    client = GitHub()
    _, current = client.read_metrics()
    site = yaml.safe_load((ROOT / "data/site.yml").read_text(encoding="utf-8"))
    profile_id = site.get("scholar_id")
    if not profile_id:
        raise RuntimeError("data/site.yml 未配置 scholar_id")
    ok, message = metrics_tool.update_scholar(current, profile_id)
    if not ok:
        raise RuntimeError(message)
    LOG.info("Google Scholar：%s", message)
    scholar, commit = client.upload_scholar(current["scholar"])
    LOG.info("引用数据已同步 metrics 分支：%s", commit or "已存在更近的数据")
    run_url = client.dispatch_and_wait()
    verify_live(scholar)
    save_json(state_path, {
        "last_success_at": metrics_tool.now_iso(), "source_fetched_at": scholar["fetched_at"],
        "updated": scholar["updated"], "citations": scholar["citations"],
        "h_index": scholar["h_index"], "i10_index": scholar["i10_index"],
        "metrics_commit": commit, "workflow_url": run_url,
        "live_verified": True,
    })
    LOG.info("完成线上核验：引用 %s，h-index %s，更新日期 %s", scholar["citations"], scholar["h_index"], scholar["updated"])
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    args.state_dir.mkdir(parents=True, exist_ok=True)
    handlers = [RotatingFileHandler(args.state_dir / "scholar-sync.log", maxBytes=262144,
                                   backupCount=2, encoding="utf-8")]
    if sys.stdout is not None:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers)
    try:
        return run(args.state_dir, args.force)
    except Exception as error:
        LOG.error("%s：%s", type(error).__name__, metrics_tool.safe_error(error))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
