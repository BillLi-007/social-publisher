"""Wiki3D 外置资产缓存管理与目录检索模块。

遵循零侵入原则：不将 Wiki3D 外部仓库拷贝入 social-publisher 代码树，而是统一缓存至
`~/.social-publisher/wiki3d`（支持通过环境变量 `WIKI3D_HOME` 覆写），借助 Node.js ESM
原生加载上游 `docs/topics.js`、`docs/locales/en/index.js`、`docs/locales/en/discover.js`
与 `docs/journeys.js` 构建本地 JSON 检索索引。

协议边界：
- 622 个程序化 Three.js 场景与代码：MIT License；
- 英文词条与导览文案：CC BY 4.0（需保留来源署名，自媒体创作推荐中文二次原创改写）；
- 人体解剖主题 `human`（model.bin / female.bin）：CC BY-SA 4.0 且涉及医疗/生理画面审核风险，
  默认归入受限名单拦截，仅在显式声明 `allow_restricted=True` 时放行。
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

DEFAULT_WIKI3D_REPO_URL = "https://github.com/pshenok/Wiki3D.git"
DEFAULT_WIKI3D_ARCHIVE_URL = "https://codeload.github.com/pshenok/Wiki3D/zip/refs/heads/main"
DEFAULT_WIKI3D_DIR = Path.home() / ".social-publisher" / "wiki3d"
CATALOG_CACHE_SCHEMA_VERSION = 1

# 受限主题列表：默认禁止在常规自媒体流程中使用，防止 CC BY-SA 4.0 传染与医疗解剖审核风险
RESTRICTED_TOPICS: dict[str, str] = {
    "human": (
        "人体解剖模型基于 BodyParts3D / HuBMAP / Z-Anatomy（CC BY-SA 4.0 同协议共享），"
        "且人体解剖画面在抖音/小红书易触发医疗健康资质或生理画面审核限流"
    ),
}

# 17 个学科 ID -> 中文名称映射
SUBJECT_ZH: dict[str, str] = {
    "life": "生命科学",
    "space": "航空航天",
    "earth": "地球科学",
    "tech": "工程与机械",
    "physics": "物理力学",
    "chem": "化学分子",
    "math": "数学几何",
    "arch": "建筑结构",
    "digital": "计算机与数字",
    "electronics": "电子电路",
    "music": "乐器声学",
    "objects": "发明与器物",
    "wildlife": "野生动物",
    "paleo": "史前生物",
    "prehistoric": "史前生物",
    "fossil": "史前生物",
    "tools": "手工工具",
    "weather": "天气气象",
    "transport": "交通运输",
}

# 用于通过 Node.js 原生 ESM 解析 Wiki3D 目录、词条与导览路线的提取脚本
_NODE_CATALOG_EXTRACT_JS = r"""
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { pathToFileURL } from 'node:url';

const docsDir = path.resolve(process.argv[1]);

const topicsMod = await import(pathToFileURL(path.join(docsDir, 'topics.js')).href);
const enBase = await import(pathToFileURL(path.join(docsDir, 'locales', 'en', 'index.js')).href);
const discoverMod = await import(pathToFileURL(path.join(docsDir, 'locales', 'en', 'discover.js')).href);
const journeysLocaleMod = await import(pathToFileURL(path.join(docsDir, 'locales', 'en', 'journeys.js')).href);

// 从 docs/journeys.js 安全提取 const itineraries = { ... }（不执行浏览器 DOM 代码）
const journeysSrc = fs.readFileSync(path.join(docsDir, 'journeys.js'), 'utf8');
const itinMatch = journeysSrc.match(/const\s+itineraries\s*=\s*(\{[\s\S]*?\n\})/);
let itineraries = {};
if (itinMatch) {
  itineraries = vm.runInNewContext('(' + itinMatch[1] + ')', {});
}

const uiAll = { ...(enBase.ui || {}), ...(discoverMod.newTopics || {}) };
const discoverSubjects = (discoverMod.discover && discoverMod.discover.subjects) || {};
const journeyCopy = journeysLocaleMod.journeys || {};

const topicsOut = {};
const subjectCounts = {};

for (const [topicId, meta] of Object.entries(topicsMod.topics || {})) {
  const [subject, icon, tint] = meta;
  subjectCounts[subject] = (subjectCounts[subject] || 0) + 1;
  const info = uiAll[topicId] || {};
  const rawArticles = enBase[topicId] || {};
  const parts = [];
  for (const [partId, art] of Object.entries(rawArticles)) {
    if (!art || typeof art !== 'object') continue;
    parts.push({
      id: partId,
      name: String(art.name || partId),
      subtitle: String(art.subtitle || ''),
      body: String(art.body || ''),
      source: String(art.source || ''),
      url: String(art.url || ''),
      related: Array.isArray(art.related) ? art.related : [],
    });
  }
  const sceneFile = topicId === 'human' ? 'human.js' : `${topicId}/index.js`;
  topicsOut[topicId] = {
    id: topicId,
    subject,
    icon,
    tint,
    title: String(info.title || topicId),
    field: String(info.field || ''),
    summary: String(info.summary || info.subtitle || ''),
    phases: Array.isArray(info.phases) ? info.phases : [],
    sceneFile,
    hasScene: fs.existsSync(path.join(docsDir, sceneFile)),
    parts,
  };
}

const journeysOut = {};
for (const [jid, stops] of Object.entries(itineraries)) {
  if (!Array.isArray(stops) || stops.length < 2) continue;
  const coverTopic = String(stops[0]);
  const copy = journeyCopy[jid] || {};
  const prompts = Array.isArray(copy.prompts) ? copy.prompts : [];
  const stepList = stops.slice(1).map((raw, idx) => {
    const [tId, pId] = String(raw).split('/');
    const topicRec = topicsOut[tId];
    const partRec = topicRec ? topicRec.parts.find((p) => p.id === pId) : null;
    return {
      index: idx + 1,
      ref: String(raw),
      topic: tId || '',
      part: pId || '',
      partName: partRec ? partRec.name : (pId || ''),
      prompt: String(prompts[idx] || ''),
    };
  });
  const coverRec = topicsOut[coverTopic];
  journeysOut[jid] = {
    id: jid,
    coverTopic,
    subject: coverRec ? coverRec.subject : '',
    title: String(copy.title || jid),
    description: String(copy.description || ''),
    stops: stepList,
    quiz: copy.quiz || null,
  };
}

let pkgVersion = '';
try {
  const pkg = JSON.parse(fs.readFileSync(path.join(docsDir, '..', 'package.json'), 'utf8'));
  pkgVersion = String(pkg.version || '');
} catch {}

const subjectsOut = {};
for (const [sid, count] of Object.entries(subjectCounts)) {
  subjectsOut[sid] = {
    id: sid,
    nameEn: String(discoverSubjects[sid] || sid),
    modelCount: count,
  };
}

const result = {
  wiki3dVersion: pkgVersion,
  subjects: subjectsOut,
  topics: topicsOut,
  journeys: journeysOut,
  bridgesCount: Array.isArray(topicsMod.bridges) ? topicsMod.bridges.length : 0,
};
process.stdout.write(JSON.stringify(result));
"""


def resolve_wiki3d_dir(wiki3d_dir: str | Path | None = None) -> Path:
    """解析 Wiki3D 本地外置缓存目录（显式参数 > WIKI3D_HOME 环境变量 > ~/.social-publisher/wiki3d）。"""
    if wiki3d_dir:
        return Path(wiki3d_dir).expanduser().resolve()
    env_home = os.environ.get("WIKI3D_HOME", "").strip()
    if env_home:
        return Path(env_home).expanduser().resolve()
    return DEFAULT_WIKI3D_DIR.resolve()


def is_wiki3d_ready(wiki3d_dir: str | Path | None = None) -> bool:
    """检查本地 Wiki3D 外置仓库是否已就绪（具备核心目录与 Three.js 模块）。"""
    root = resolve_wiki3d_dir(wiki3d_dir)
    return (root / "docs" / "topics.js").is_file() and (root / "docs" / "lib" / "three.module.min.js").is_file()


def _read_git_head(repo_dir: Path) -> str:
    """读取外置 Wiki3D 仓库的当前短提交哈希（非 Git 目录时返回空串）。"""
    if not (repo_dir / ".git").exists():
        return ""
    git_bin = shutil.which("git")
    if not git_bin:
        return ""
    proc = subprocess.run(
        [git_bin, "-C", str(repo_dir), "rev-parse", "--short", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.stdout.strip() if proc.returncode == 0 else ""


def _cache_signature(repo_dir: Path) -> dict[str, Any]:
    """生成用于校验本地索引缓存有效性的轻量文件指纹。"""
    sig: dict[str, Any] = {"schema": CATALOG_CACHE_SCHEMA_VERSION, "files": {}}
    for rel in ("docs/topics.js", "docs/journeys.js", "docs/locales/en/index.js"):
        p = repo_dir / rel
        if p.is_file():
            st = p.stat()
            sig["files"][rel] = [st.st_size, int(st.st_mtime)]
    return sig


def _force_rmtree(target: Path) -> None:
    """跨平台强力删除目录（自动清除 Windows .git 只读位，避免 WinError 5）。"""
    if not target.exists():
        return

    def _on_error(func: Any, path: str, _exc: Any) -> None:
        try:
            os.chmod(path, stat.S_IWRITE)
            func(path)
        except OSError:
            pass

    shutil.rmtree(target, onerror=_on_error)


def _download_wiki3d_archive(dest: Path, archive_url: str) -> None:
    """通过标准 HTTP(S) 拉取 Wiki3D main 分支归档压缩包并解压（自动继承系统代理，规避无代理 git 超时）。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(archive_url, headers={"User-Agent": "social-publisher-wiki3d-sync"})
    with tempfile.TemporaryDirectory(prefix="wiki3d_zip_") as tmp_str:
        tmp_dir = Path(tmp_str)
        zip_path = tmp_dir / "wiki3d.zip"
        with urllib.request.urlopen(req, timeout=120) as resp, zip_path.open("wb") as out_fh:
            shutil.copyfileobj(resp, out_fh, length=1024 * 256)
        extract_dir = tmp_dir / "extracted"
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(extract_dir)
        roots = [p for p in extract_dir.iterdir() if p.is_dir()]
        if len(roots) != 1 or not (roots[0] / "docs" / "topics.js").is_file():
            raise RuntimeError("解压后的 Wiki3D 归档结构异常，未找到 docs/topics.js")
        if dest.exists():
            _force_rmtree(dest)
        shutil.move(str(roots[0]), str(dest))


def sync_wiki3d_repo(
    wiki3d_dir: str | Path | None = None,
    *,
    update: bool = False,
    repo_url: str = DEFAULT_WIKI3D_REPO_URL,
    archive_url: str = DEFAULT_WIKI3D_ARCHIVE_URL,
    prefer_zip: bool = False,
) -> dict[str, Any]:
    """按需同步或更新 Wiki3D 外部仓库至本地缓存（支持 git 浅克隆与 HTTPS ZIP 自动回退），并刷新索引。"""
    git_bin = shutil.which("git")
    dest = resolve_wiki3d_dir(wiki3d_dir)
    action = "already_synced"

    if not is_wiki3d_ready(dest):
        if dest.exists():
            _force_rmtree(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)

        cloned_ok = False
        if git_bin and not prefer_zip:
            try:
                proc = subprocess.run(
                    [git_bin, "clone", "--depth", "1", repo_url, str(dest)],
                    capture_output=True,
                    text=True,
                    timeout=90,
                    check=False,
                )
                cloned_ok = proc.returncode == 0 and is_wiki3d_ready(dest)
            except subprocess.TimeoutExpired:
                cloned_ok = False

        if cloned_ok:
            action = "cloned"
        else:
            if dest.exists():
                _force_rmtree(dest)
            _download_wiki3d_archive(dest, archive_url)
            action = "downloaded_archive"
    elif update:
        if git_bin and (dest / ".git").exists() and not prefer_zip:
            proc = subprocess.run(
                [git_bin, "-C", str(dest), "pull", "--ff-only"],
                capture_output=True,
                text=True,
                timeout=90,
                check=False,
            )
            if proc.returncode != 0:
                raise RuntimeError(f"更新 Wiki3D 失败：{proc.stderr.strip() or proc.stdout.strip()}")
            action = "updated"
        else:
            _download_wiki3d_archive(dest, archive_url)
            action = "redownloaded_archive"

    catalog = load_catalog(dest, refresh=True)
    return {
        "ok": True,
        "action": action,
        "dir": str(dest),
        "commit": _read_git_head(dest),
        "version": catalog.get("wiki3dVersion", ""),
        "stats": catalog.get("stats", {}),
    }


def load_catalog(wiki3d_dir: str | Path | None = None, *, refresh: bool = False) -> dict[str, Any]:
    """加载 Wiki3D 完整目录索引（命中 mtime 缓存时毫秒返回，未命中时用 Node ESM 重建）。"""
    repo_dir = resolve_wiki3d_dir(wiki3d_dir)
    if not is_wiki3d_ready(repo_dir):
        raise FileNotFoundError(
            f"本地尚未同步 Wiki3D 外置仓库（路径：{repo_dir}）。请先运行：social-pub wiki3d sync"
        )

    cache_path = repo_dir / ".cache" / "catalog_index.json"
    expected_sig = _cache_signature(repo_dir)

    if not refresh and cache_path.is_file():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(cached, dict) and cached.get("signature") == expected_sig:
                return cached
        except (OSError, json.JSONDecodeError):
            pass

    node_bin = shutil.which("node")
    if not node_bin:
        raise RuntimeError("未找到 node 命令（需要 Node.js 18+）以解析 Wiki3D 目录模块")

    docs_dir = repo_dir / "docs"
    proc = subprocess.run(
        [node_bin, "--input-type=module", "-e", _NODE_CATALOG_EXTRACT_JS, str(docs_dir)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        raise RuntimeError(f"解析 Wiki3D 目录失败：{proc.stderr.strip() or proc.stdout.strip()}")

    raw = json.loads(proc.stdout)
    subjects: dict[str, Any] = {}
    for sid, sinfo in (raw.get("subjects") or {}).items():
        subjects[sid] = {
            **sinfo,
            "nameZh": SUBJECT_ZH.get(sid, sinfo.get("nameEn") or sid),
        }

    topics: dict[str, Any] = raw.get("topics") or {}
    journeys: dict[str, Any] = raw.get("journeys") or {}
    total_articles = sum(len(t.get("parts") or []) for t in topics.values())

    for tid, tinfo in topics.items():
        sid = str(tinfo.get("subject") or "")
        tinfo["subjectZh"] = SUBJECT_ZH.get(sid, sid)
        tinfo["restricted"] = tid in RESTRICTED_TOPICS
        tinfo["restrictedReason"] = RESTRICTED_TOPICS.get(tid, "")
        tinfo["license"] = "CC BY-SA 4.0 (Anatomy)" if tid in RESTRICTED_TOPICS else "MIT (3D Scene) + CC BY 4.0 (Text)"

    catalog: dict[str, Any] = {
        "signature": expected_sig,
        "repoDir": str(repo_dir),
        "commit": _read_git_head(repo_dir),
        "wiki3dVersion": str(raw.get("wiki3dVersion") or ""),
        "subjects": subjects,
        "topics": topics,
        "journeys": journeys,
        "stats": {
            "subjects": len(subjects),
            "topics": len(topics),
            "procedural_topics": sum(1 for tid in topics if tid not in RESTRICTED_TOPICS),
            "restricted_topics": sum(1 for tid in topics if tid in RESTRICTED_TOPICS),
            "articles": total_articles,
            "journeys": len(journeys),
            "bridges": int(raw.get("bridgesCount") or 0),
        },
    }

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(catalog, ensure_ascii=False), encoding="utf-8")
    return catalog


def get_wiki3d_status(wiki3d_dir: str | Path | None = None) -> dict[str, Any]:
    """返回供 social-pub assets 使用的轻量健康状态（未同步时不抛异常）。"""
    repo_dir = resolve_wiki3d_dir(wiki3d_dir)
    if not is_wiki3d_ready(repo_dir):
        return {
            "synced": False,
            "dir": str(repo_dir),
            "hint": "运行 social-pub wiki3d sync 即可一键浅克隆 620+ 开源 3D 科普模型",
        }
    try:
        cat = load_catalog(repo_dir)
        return {
            "synced": True,
            "dir": str(repo_dir),
            "version": cat.get("wiki3dVersion", ""),
            "commit": cat.get("commit", ""),
            "stats": cat.get("stats", {}),
            "restricted_topics": sorted(RESTRICTED_TOPICS.keys()),
        }
    except Exception as exc:
        return {
            "synced": True,
            "dir": str(repo_dir),
            "error": str(exc),
        }


def _normalize_subject_filter(raw_subject: str, subjects: dict[str, Any]) -> str:
    """支持英文 subject ID 或中文学科关键字过滤。"""
    needle = raw_subject.strip().lower()
    if not needle:
        return ""
    if needle in subjects:
        return needle
    for sid, info in subjects.items():
        if needle in str(info.get("nameZh") or "").lower() or needle in str(info.get("nameEn") or "").lower():
            return sid
    return needle


def search_topics(
    query: str = "",
    *,
    subject: str = "",
    include_restricted: bool = False,
    limit: int = 20,
    wiki3d_dir: str | Path | None = None,
) -> list[dict[str, Any]]:
    """按关键字与学科检索 Wiki3D 交互式 3D 科普模型（默认排除受限主题）。"""
    cat = load_catalog(wiki3d_dir)
    subjects = cat.get("subjects") or {}
    topics = cat.get("topics") or {}
    subject_key = _normalize_subject_filter(subject, subjects)
    terms = [t.strip().lower() for t in query.split() if t.strip()]

    scored: list[tuple[int, str, dict[str, Any]]] = []
    for tid, tinfo in topics.items():
        if tinfo.get("restricted") and not include_restricted:
            continue
        if subject_key and str(tinfo.get("subject") or "").lower() != subject_key:
            continue

        score = 0
        if not terms:
            score = 10
        else:
            tid_l = tid.lower()
            title_l = str(tinfo.get("title") or "").lower()
            subj_zh_l = str(tinfo.get("subjectZh") or "").lower()
            field_l = str(tinfo.get("field") or "").lower()
            parts = tinfo.get("parts") or []
            part_names_l = " ".join(f"{p.get('id', '')} {p.get('name', '')} {p.get('subtitle', '')}" for p in parts).lower()
            part_bodies_l = " ".join(str(p.get("body") or "") for p in parts).lower()

            matched_all = True
            for term in terms:
                if term == tid_l:
                    score += 100
                elif term in tid_l:
                    score += 60
                elif term in title_l:
                    score += 50
                elif term in subj_zh_l or term in field_l:
                    score += 35
                elif term in part_names_l:
                    score += 25
                elif term in part_bodies_l:
                    score += 10
                else:
                    matched_all = False
                    break
            if not matched_all:
                continue

        scored.append(
            (
                score,
                tid,
                {
                    "id": tid,
                    "title": tinfo.get("title", tid),
                    "subject": tinfo.get("subject", ""),
                    "subjectZh": tinfo.get("subjectZh", ""),
                    "partsCount": len(tinfo.get("parts") or []),
                    "partIds": [str(p.get("id")) for p in (tinfo.get("parts") or [])],
                    "phases": tinfo.get("phases") or [],
                    "restricted": bool(tinfo.get("restricted")),
                    "license": tinfo.get("license", ""),
                },
            )
        )

    scored.sort(key=lambda item: (-item[0], item[1]))
    return [row for _, _, row in scored[: max(1, int(limit))]]


def get_topic_info(
    topic_id: str,
    *,
    allow_restricted: bool = False,
    wiki3d_dir: str | Path | None = None,
) -> dict[str, Any]:
    """获取单个 Wiki3D 主题的完整部件清单、来源引用与关联导览路线。"""
    tid = topic_id.strip().lower()
    if tid in RESTRICTED_TOPICS and not allow_restricted:
        raise PermissionError(
            f"Wiki3D 主题 '{tid}' 属于受限主题（{RESTRICTED_TOPICS[tid]}）。"
            "若确认具备完整署名与合规发布资质，请显式传入 allowRestricted=true / --allow-restricted。"
        )
    cat = load_catalog(wiki3d_dir)
    topics = cat.get("topics") or {}
    tinfo = topics.get(tid)
    if not isinstance(tinfo, dict):
        suggestions = [item["id"] for item in search_topics(tid, limit=5, wiki3d_dir=wiki3d_dir)]
        hint = f"；相近候选：{', '.join(suggestions)}" if suggestions else ""
        raise KeyError(f"未找到 Wiki3D 主题 '{tid}'{hint}")

    related_journeys: list[dict[str, str]] = []
    for jid, jinfo in (cat.get("journeys") or {}).items():
        if jinfo.get("coverTopic") == tid or any(s.get("topic") == tid for s in (jinfo.get("stops") or [])):
            related_journeys.append({"id": jid, "title": str(jinfo.get("title") or jid)})

    return {
        **tinfo,
        "relatedJourneys": related_journeys,
    }


def list_journeys(
    query: str = "",
    *,
    subject: str = "",
    include_restricted: bool = False,
    limit: int = 30,
    wiki3d_dir: str | Path | None = None,
) -> list[dict[str, Any]]:
    """列出或检索 Wiki3D 69 条跨学科导览路线（天然可作系列科普视频大纲）。"""
    cat = load_catalog(wiki3d_dir)
    subjects = cat.get("subjects") or {}
    journeys = cat.get("journeys") or {}
    subject_key = _normalize_subject_filter(subject, subjects)
    terms = [t.strip().lower() for t in query.split() if t.strip()]

    rows: list[dict[str, Any]] = []
    for jid, jinfo in journeys.items():
        stops = jinfo.get("stops") or []
        uses_restricted = (jinfo.get("coverTopic") in RESTRICTED_TOPICS) or any(
            s.get("topic") in RESTRICTED_TOPICS for s in stops
        )
        if uses_restricted and not include_restricted:
            continue
        if subject_key and str(jinfo.get("subject") or "").lower() != subject_key:
            continue

        haystack = " ".join(
            [
                jid,
                str(jinfo.get("title") or ""),
                str(jinfo.get("description") or ""),
                str(jinfo.get("coverTopic") or ""),
                SUBJECT_ZH.get(str(jinfo.get("subject") or ""), ""),
                " ".join(f"{s.get('topic', '')} {s.get('partName', '')}" for s in stops),
            ]
        ).lower()
        if terms and not all(term in haystack for term in terms):
            continue

        rows.append(
            {
                "id": jid,
                "title": jinfo.get("title", jid),
                "description": jinfo.get("description", ""),
                "subject": jinfo.get("subject", ""),
                "subjectZh": SUBJECT_ZH.get(str(jinfo.get("subject") or ""), ""),
                "coverTopic": jinfo.get("coverTopic", ""),
                "stopCount": len(stops),
                "stops": [s.get("ref") for s in stops],
                "usesRestricted": uses_restricted,
            }
        )
    return rows[: max(1, int(limit))]


def get_journey_info(
    journey_id: str,
    *,
    allow_restricted: bool = False,
    wiki3d_dir: str | Path | None = None,
) -> dict[str, Any]:
    """获取单条 Wiki3D 导览路线的完整分站脚本、部件引用与结尾互动问答。"""
    jid = journey_id.strip().lower()
    cat = load_catalog(wiki3d_dir)
    journeys = cat.get("journeys") or {}
    jinfo = journeys.get(jid)
    if not isinstance(jinfo, dict):
        raise KeyError(f"未找到 Wiki3D 导览路线 '{jid}'，可运行 social-pub wiki3d journeys 查看全部路线")

    stops = jinfo.get("stops") or []
    restricted_hits = sorted(
        {
            str(t)
            for t in [jinfo.get("coverTopic"), *(s.get("topic") for s in stops)]
            if str(t) in RESTRICTED_TOPICS
        }
    )
    if restricted_hits and not allow_restricted:
        raise PermissionError(
            f"导览路线 '{jid}' 包含受限主题 {restricted_hits}（CC BY-SA 4.0 / 医疗解剖风控），"
            "请换选其它路线或显式开启 allowRestricted。"
        )

    topics = cat.get("topics") or {}
    enriched_stops: list[dict[str, Any]] = []
    for stop in stops:
        tid = str(stop.get("topic") or "")
        pid = str(stop.get("part") or "")
        tinfo = topics.get(tid) or {}
        part_rec = next((p for p in (tinfo.get("parts") or []) if p.get("id") == pid), None) or {}
        enriched_stops.append(
            {
                **stop,
                "topicTitle": str(tinfo.get("title") or tid),
                "partSubtitle": str(part_rec.get("subtitle") or ""),
                "partBody": str(part_rec.get("body") or ""),
                "source": str(part_rec.get("source") or ""),
                "url": str(part_rec.get("url") or ""),
            }
        )

    return {
        **jinfo,
        "subjectZh": SUBJECT_ZH.get(str(jinfo.get("subject") or ""), ""),
        "stops": enriched_stops,
    }
