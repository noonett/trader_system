#!/usr/bin/env python3
"""σ 企业微信群机器人推送（单向播报）

对应 research/design_phase3bc_notifications_webui.md 的「触发通知通道」。
由 Makefile 的 `make notify` / `make notify-latest` 调用。

为什么不复用 tools/sigma-relay/notify.py：
  那份依赖 httpx，是 relay 服务专用依赖；scripts/ 下的脚本一律只用标准库，
  所以这里用 urllib 重写了发送逻辑，但沿用同一套配置约定。

配置优先级（从高到低）：
  1. --webhook 命令行参数
  2. 环境变量 SIGMA_WECHAT_WORK_WEBHOOK_URL
  3. ~/.sigma/notify.yaml 里的 wechat_work_webhook_url
密钥不写入仓库；~/.sigma/ 在仓库之外，天然不进 git。

用法：
  python3 scripts/notify_wecom.py --text "内容"
  python3 scripts/notify_wecom.py --title "σ 周报" --file traders/default/reviews/weekly/2026-W45-auto.md
  python3 scripts/notify_wecom.py --text "测一下" --dry-run
  python3 scripts/notify_wecom.py --latest            # 推最新一期告警/周报
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

# 企业微信群机器人限制（官方文档「消息推送配置说明」）：
#   text.content     ≤ 2048 字节
#   markdown.content ≤ 4096 字节
# 诚实标记：这两个数字来自官方文档，我没有逐字节实测边界；
# 因此发送时留了余量（下面 -48 / -96），宁可多切一条也不要被服务端拒。
TEXT_LIMIT = 2048 - 48
MARKDOWN_LIMIT = 4096 - 96

ENDPOINT = "https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key="

# errcode → 人话。只列实际会撞上的那几个。
ERRCODE_HINT = {
    93000: "webhook 地址无效：key 抄错、机器人被移除，或这个地址不是群机器人地址",
    45009: "发送频率超限：群机器人每分钟最多 20 条",
    40008: "msgtype 不合法：服务端不认这个类型",
    40058: "参数不合法：内容为空或字段缺失",
}


def _mask_webhook(url: str) -> str:
    """只露 key 的末 4 位，其余打码。日志、报错、dry-run 全部走这里。"""
    if "key=" not in url:
        return url
    head, _, key = url.partition("key=")
    shown = key[-4:] if len(key) > 4 else ""
    return f"{head}key=****{shown}"


def _utf8_len(text: str) -> int:
    return len(text.encode("utf-8"))


def _chunk(text: str, limit: int) -> list[str]:
    """按 UTF-8 字节数切块，尽量在换行处断开。

    中文一个字 3 字节，按字符切会超限，所以逐字符累加字节数。
    """
    chunks: list[str] = []
    current: list[str] = []
    current_bytes = 0
    for ch in text:
        ch_bytes = len(ch.encode("utf-8"))
        if current_bytes + ch_bytes > limit and current:
            # 尽量回退到最近的换行，避免把一句话/一行表格劈开
            joined = "".join(current)
            cut = joined.rfind("\n")
            if cut > len(joined) * 0.6:
                head, tail = joined[: cut + 1], joined[cut + 1 :]
                chunks.append(head)
                current = list(tail)
                current_bytes = _utf8_len(tail)
            else:
                chunks.append(joined)
                current = []
                current_bytes = 0
        current.append(ch)
        current_bytes += ch_bytes
    if current:
        chunks.append("".join(current))
    return chunks or [""]


def _is_table_sep(line: str) -> bool:
    """判断是否 Markdown 表格的分隔行，如 |---|---| 。"""
    return re.match(r"^\s*\|?[\s:|-]+\|[\s:|-]*$", line) is not None


def _md_tables_to_text(md: str) -> str:
    """把 Markdown 表格压成「行首: 值」的列表。

    企业微信 markdown 不支持表格语法——不转换的话，报告里的表格会原样
    显示成一堆竖线，手机上完全没法读。所以这里主动降级成列表。

    识别方式：当前行含 ≥2 个竖线，且**下一行**是分隔行，才算表格开头。
    （早先这里误判了当前行，导致表头被当成数据、分隔行被当成表头。）
    """
    lines = md.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.count("|") >= 2 and i + 1 < len(lines) and _is_table_sep(lines[i + 1]):
            header = [c.strip() for c in line.strip().strip("|").split("|")]
            i += 2  # 跳过表头与分隔行
            while i < len(lines) and lines[i].count("|") >= 2:
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if len(cells) == len(header):
                    pairs = [
                        f"{h}: {v}" for h, v in zip(header, cells) if v and h
                    ]
                    out.append("- " + " · ".join(pairs))
                else:
                    out.append("- " + " | ".join(cells))
                i += 1
            out.append("")
            continue
        out.append(line)
        i += 1
    # 表格降级后可能留下连续空行，微信里会显示成大片空白
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out))


def load_simple_yaml(path: Path) -> dict[str, str]:
    """只解析扁平的 `key: value`，不引 PyYAML。

    诚实标记：这不是完整 YAML 解析器，嵌套结构会被忽略。
    notify.yaml 只需要放 webhook 一个标量，够用。
    """
    data: dict[str, str] = {}
    if not path.exists():
        return data
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, _, value = line.partition(":")
        value = value.strip().strip('"').strip("'")
        if value:
            data[key.strip()] = value
    return data


def resolve_webhook(cli_value: str | None) -> tuple[str | None, str]:
    """返回 (webhook, 来源说明)。找不到就返回 (None, 说明)。"""
    if cli_value:
        return cli_value, "--webhook"
    env = os.environ.get("SIGMA_WECHAT_WORK_WEBHOOK_URL", "").strip()
    if env:
        return env, "环境变量 SIGMA_WECHAT_WORK_WEBHOOK_URL"
    cfg_path = Path.home() / ".sigma" / "notify.yaml"
    cfg = load_simple_yaml(cfg_path)
    value = cfg.get("wechat_work_webhook_url", "").strip()
    if value:
        return value, str(cfg_path)
    return None, f"未找到（已查 --webhook / 环境变量 / {cfg_path}）"


def send_once(webhook: str, payload: dict, timeout: int = 10) -> tuple[bool, str]:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        webhook,
        data=body,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return False, f"HTTP {e.code}: {e.reason}"
    except urllib.error.URLError as e:
        return False, f"网络不可达：{e.reason}"
    except TimeoutError:
        return False, f"超时（>{timeout}s）"

    try:
        result = json.loads(raw)
    except json.JSONDecodeError:
        return False, f"响应不是 JSON：{raw[:200]}"

    errcode = result.get("errcode", -1)
    if errcode == 0:
        return True, "ok"
    hint = ERRCODE_HINT.get(errcode, "")
    msg = f"errcode={errcode} errmsg={result.get('errmsg', '')}"
    return False, f"{msg}（{hint}）" if hint else msg


def resolve_latest(trader_id: str | None, kind: str) -> Path | None:
    """找最新一期报告/告警文件。"""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from paths import get_paths  # noqa: E402  (路径依赖脚本目录)

    p = get_paths(trader_id)
    if kind == "alert":
        dirs = [p["alerts"]]
    elif kind == "weekly":
        dirs = [p["weekly"]]
    elif kind == "monthly":
        dirs = [p["monthly"]]
    else:  # auto：三类按修改时间取最新
        dirs = [p["alerts"], p["weekly"], p["monthly"]]

    candidates: list[Path] = []
    for d in dirs:
        if d.exists():
            candidates.extend(f for f in d.glob("*.md") if f.is_file())
    if not candidates:
        return None
    return max(candidates, key=lambda f: f.stat().st_mtime)


def main() -> int:
    # Windows 控制台默认 cp936，输出中文 + emoji 会炸
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass

    ap = argparse.ArgumentParser(
        description="推送到企业微信群机器人（单向）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--text", help="按纯文本发送")
    ap.add_argument("--markdown", action="store_true", help="按 markdown 发送（自动把表格降级成列表）")
    ap.add_argument("--file", help="从文件读取内容（- 表示 stdin）")
    ap.add_argument("--latest", nargs="?", const="auto",
                    choices=["auto", "alert", "weekly", "monthly"],
                    help="推送最新报告：auto(默认)/alert/weekly/monthly")
    ap.add_argument("--title", default="", help="标题行，会加在内容最前面")
    ap.add_argument("--trader", default=None, help="交易员 id（--latest 用）")
    ap.add_argument("--webhook", default=None, help="Webhook URL（覆盖环境变量与配置文件）")
    ap.add_argument("--dry-run", action="store_true", help="只打印将要发送的 JSON，不真的发")
    ap.add_argument("--max-bytes", type=int, default=0, help="覆盖单条字节上限")
    args = ap.parse_args()

    # ─── 取内容 ───
    content = ""
    if args.file:
        if args.file == "-":
            content = sys.stdin.read()
        else:
            content = Path(args.file).read_text(encoding="utf-8")
    elif args.latest:
        path = resolve_latest(args.trader, args.latest)
        if not path:
            print(f"[notify] 没找到任何报告文件（kind={args.latest}, trader={args.trader or 'default'}）",
                  file=sys.stderr)
            return 3
        content = path.read_text(encoding="utf-8").lstrip("\ufeff")
        if not args.title:
            # 标题从首个一级标题取，同时把那一行从正文里删掉——
            # 否则微群里会出现「## 标题」紧跟「# 标题」的重复。
            lines = content.splitlines()
            idx = next((k for k, ln in enumerate(lines) if ln.startswith("#")), None)
            if idx is not None:
                args.title = lines[idx].lstrip("#").strip() or path.stem
                del lines[idx]
                if idx < len(lines) and not lines[idx].strip():
                    del lines[idx]
                content = "\n".join(lines)
            else:
                args.title = path.stem
        print(f"[notify] 选中 {path}")
    elif args.text:
        content = args.text
    else:
        ap.error("需要 --text / --file / --latest 之一")

    # Windows 编辑器（尤其 PowerShell Set-Content）常给 UTF-8 文件加 BOM，
    # 直接发出去会在微信首行显示成一个方块，这里统一剥掉。
    content = content.lstrip("\ufeff")

    if not content.strip():
        print("[notify] 内容为空，不发送", file=sys.stderr)
        return 2

    # ─── 决定 msgtype ───
    is_markdown = args.markdown or bool(args.latest) or bool(
        args.file and args.file != "-" and args.file.lower().endswith(".md")
    )
    msgtype = "markdown" if is_markdown else "text"

    if args.title:
        prefix = f"## {args.title}\n\n" if msgtype == "markdown" else f"【{args.title}】\n"
        content = prefix + content

    if msgtype == "markdown":
        content = _md_tables_to_text(content)

    limit = args.max_bytes or (MARKDOWN_LIMIT if msgtype == "markdown" else TEXT_LIMIT)

    # ─── 解析 webhook ───
    webhook, source = resolve_webhook(args.webhook)
    if not webhook:
        print(f"[notify] 未配置企业微信 Webhook：{source}", file=sys.stderr)
        print(_setup_hint(), file=sys.stderr)
        return 1

    field = "markdown" if msgtype == "markdown" else "text"
    chunks = _chunk(content, limit)

    print(f"[notify] {msgtype} · {len(chunks)} 条 · 单条上限 {limit}B · webhook 来源：{source}")
    print(f"[notify] {_mask_webhook(webhook)}")

    if args.dry_run:
        for idx, chunk in enumerate(chunks, 1):
            payload = {"msgtype": msgtype, field: {"content": chunk}}
            preview = json.dumps(payload, ensure_ascii=False)
            print(f"--- chunk {idx}/{len(chunks)} ({_utf8_len(chunk)}B) ---")
            print(preview[:400] + ("…" if len(preview) > 400 else ""))
        print("[notify] dry-run，未发送")
        return 0

    failures = 0
    for idx, chunk in enumerate(chunks, 1):
        payload = {"msgtype": msgtype, field: {"content": chunk}}
        ok, detail = send_once(webhook, payload)
        status = "OK" if ok else "FAIL"
        print(f"[notify] {idx}/{len(chunks)} {status} {detail}")
        if not ok:
            failures += 1
            # 频率限制是唯一值得重试的失败；其余（key 错、参数错）重试也没用
            if "45009" in detail:
                time.sleep(20)
                ok2, detail2 = send_once(webhook, payload)
                print(f"[notify] {idx}/{len(chunks)} retry {'OK' if ok2 else 'FAIL'} {detail2}")
                if ok2:
                    failures -= 1
        if idx < len(chunks):
            time.sleep(0.2)  # 别贴着 20 条/分钟的墙

    if failures:
        print(f"[notify] 失败 {failures}/{len(chunks)}", file=sys.stderr)
        return 3
    print(f"[notify] 全部发送成功（{len(chunks)} 条）")
    return 0


def _setup_hint() -> str:
    return (
        "如何配置：\n"
        "  1. 在企业微信里打开目标群 → 右上角 … → 群机器人 → 添加机器人\n"
        "  2. 复制 Webhook 地址（形如 https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=xxx）\n"
        "  3. 二选一：\n"
        '     - 写进 ~/.sigma/notify.yaml：wechat_work_webhook_url: "https://..."\n'
        '     - 或设环境变量 SIGMA_WECHAT_WORK_WEBHOOK_URL="https://..."\n'
        "  注意：这个地址等于群的发言权，不要提交进 git。\n"
    )


if __name__ == "__main__":
    sys.exit(main())
