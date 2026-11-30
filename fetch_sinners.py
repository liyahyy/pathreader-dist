# -*- coding: utf-8 -*-
"""
云端角色表抓取（GitHub Actions 每日定时运行，也支持本地手动跑）

抓 bilibili wiki https://wiki.biligame.com/wqmt/禁闭者 → 生成仓库根目录 sinners.json。
APP 端（v0.3.33+）启动/点检查更新时自动拉这个 raw 文件，实现「我们不动、新角色自动到景羽手机」。

合并策略（增量，不删数据）：
  - wiki 命中的角色：更新 rarity/cls（UI 只消费这两个字段）
  - wiki 没有的本地条目（NPC 无卡等）原样保留
  - wiki 独有的新角色：新增，五语言名从仓库已有 sinners.json 找，找不到填「—」
登录 token 由 GitHub Actions 的 GITHUB_TOKEN 提供（本地跑需环境变量 GH_TOKEN）。
"""
import json
import os
import re
import urllib.request
from datetime import date, datetime, timezone, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SINNERS = ROOT / "sinners.json"
WIKI = "https://wiki.biligame.com/wqmt/%E7%A6%81%E9%97%AD%E8%80%85"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36"
RMAP = {"狂": "S", "危": "A", "普": "B"}
REPO = os.environ.get("GITHUB_REPOSITORY", "liyahyy/pathreader-dist")


def fetch_wiki():
    req = urllib.request.Request(WIKI, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        html = r.read().decode("utf-8", "replace")
    out = {}
    for tr in re.findall(r'<tr\b[^>]*class="divsort mtr"[^>]*>.*?</tr>', html, re.S):
        def attr(k):
            m = re.search(r'data-param%d="([^"]*)"' % k, tr)
            return m.group(1) if m else ""
        rarity = attr(1)
        if rarity not in RMAP:
            continue
        m = re.search(r'title="禁闭者:([^"]*)"', tr)
        if not m:
            continue
        out[m.group(1)] = {
            "rarity": RMAP[rarity], "cls": attr(2),
            "faction": attr(3), "role": attr(9).split(",")[0].strip(),
        }
    if len(out) < 100:
        raise RuntimeError("wiki 解析仅 %d 个角色（预期 160+），页面结构可能变了，拒绝写回" % len(out))
    return out


def load_old():
    if not SINNERS.exists():
        return []
    try:
        return json.loads(SINNERS.read_text(encoding="utf-8")).get("sinners", [])
    except Exception:
        return []


def merge(wikidata, old):
    names = {s.get("hans"): s for s in old if s.get("hans")}
    result, notes, seen = [], [], set()
    for s in old:
        nm = s.get("hans", "")
        w = wikidata.get(nm)
        if w:
            for k in ("rarity", "cls"):
                if s.get(k) != w[k]:
                    notes.append("%s: %s %r→%r" % (nm, k, s.get(k), w[k]))
                    s[k] = w[k]
        result.append(s)
        seen.add(nm)
    for nm, w in wikidata.items():
        if nm in seen:
            continue
        result.append({
            "hans": nm, "hant": "—", "ja": "—", "en": "—", "ko": "—",
            "rarity": w["rarity"], "cls": w["cls"],
            "faction": w["faction"], "role": w["role"],
        })
        notes.append("新增角色: %s (%s/%s)" % (nm, w["rarity"], w["cls"]))
    return result, notes


def git_commit(token, message):
    """用 GitHub Contents API 更新 sinners.json（无需本地 git 配置）。"""
    import base64
    import urllib.error

    api = "https://api.github.com/repos/%s/contents/sinners.json" % REPO
    headers = {"User-Agent": "pathreader-sinners-bot/1.0",
               "Authorization": "token " + token,
               "Accept": "application/vnd.github+json"}
    data = SINNERS.read_bytes()
    payload = {"message": message, "content": base64.b64encode(data).decode("ascii")}
    # 已有文件时需带 sha
    try:
        cur = json.loads(urllib.request.urlopen(
            urllib.request.Request(api, headers=headers), timeout=30).read())
        payload["sha"] = cur["sha"]
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
    req = urllib.request.Request(api, data=json.dumps(payload).encode("utf-8"),
                                 headers=dict(headers, **{"Content-Type": "application/json"}),
                                 method="PUT")
    with urllib.request.urlopen(req, timeout=60) as r:
        print("[提交] sinners.json 已更新到", REPO, r.status)


def main():
    wiki = fetch_wiki()
    old = load_old()
    new, notes = merge(wiki, old)
    tz = timezone(timedelta(hours=8))
    payload = {
        "updated": datetime.now(tz).strftime("%Y-%m-%d %H:%M CST"),
        "source": "bilibili wiki (auto)",
        "count": len(new),
        "sinners": new,
    }
    print("[抓取] wiki %d 个 / 本地 %d 条 → 合并 %d 条" % (len(wiki), len(old), len(new)))
    for n in notes:
        print("  · " + n)
    if not notes and SINNERS.exists():
        print("[跳过] 无变更")
        return
    SINNERS.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        git_commit(token, "auto: 更新角色品质表（%s）" % date.today().isoformat())
    else:
        print("[本地] 无 token，只写本地 sinners.json（未提交）")


if __name__ == "__main__":
    main()
