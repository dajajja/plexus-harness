# -*- coding: utf-8 -*-
"""attachments.py —— 通用附件 -> 多模态内容块

上传的附件不再要求模型先调 read_file 才能看到：
  - 图片：压缩后转成 OpenAI 兼容的 image_url(data URL) 内容块，直达模型；
  - 文本/代码：直接内联到用户消息里，省掉一次工具往返；
  - 其他二进制：只给出真实路径，提示模型按需 read_file / run_shell。

设计约束：
  - 不把 base64 写进会话日志或 checkpoint（只传路径元数据）；
  - 图片按 (路径, mtime, 尺寸, 质量) 做进程内缓存，多步循环里不重复编码；
  - 路径必须在允许的根目录内（workspace / uploads / PLEXUS_ALLOWED_ROOTS），
    避免前端伪造任意绝对路径读取本机文件。
"""
from __future__ import annotations

import base64
import io
import os
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
TEXT_EXTS = {
    ".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".jsonl",
    ".yaml", ".yml", ".xml", ".html", ".htm", ".css", ".scss",
    ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".vue", ".svelte",
    ".py", ".go", ".java", ".kt", ".rs", ".c", ".h", ".hpp", ".cc",
    ".cpp", ".cs", ".rb", ".php", ".swift", ".sh", ".bash", ".ps1",
    ".sql", ".log", ".ini", ".toml", ".cfg", ".conf", ".env", ".gitignore",
}

# (realpath, mtime_ns, max_side, quality) -> data URL
_IMAGE_CACHE: Dict[Tuple[str, int, int, int], str] = {}


def attachment_kind(path: str | Path) -> str:
    """按扩展名判断附件类型：image / text / binary。"""
    suffix = Path(str(path)).suffix.lower()
    if suffix in IMAGE_EXTS:
        return "image"
    if suffix in TEXT_EXTS:
        return "text"
    return "binary"


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def allowed_attachment_roots(workspace: str | Path) -> List[Path]:
    """附件允许的根目录：会话工作目录 + workspace/uploads + 显式白名单。"""
    roots: List[Path] = [Path(workspace).resolve()]
    ws = Path(os.getenv("PLEXUS_WORKSPACE", ".")).resolve()
    for candidate in (ws, ws / "uploads"):
        if candidate not in roots:
            roots.append(candidate)
    for raw in (os.getenv("PLEXUS_ALLOWED_ROOTS") or "").split(os.pathsep):
        raw = raw.strip()
        if raw:
            p = Path(raw).expanduser().resolve()
            if p not in roots:
                roots.append(p)
    return roots


def validate_attachments(
    attachments: Iterable[Dict[str, Any]] | None,
    workspace: str | Path,
) -> List[Dict[str, Any]]:
    """清洗前端传来的附件列表：只保留允许根目录内、真实存在的文件。"""
    roots = allowed_attachment_roots(workspace)
    out: List[Dict[str, Any]] = []
    for item in attachments or []:
        if not isinstance(item, dict):
            continue
        raw_path = str(item.get("path") or "").strip()
        if not raw_path:
            continue
        path = Path(raw_path).expanduser()
        if not path.is_absolute():
            path = Path(workspace) / path
        try:
            path = path.resolve()
        except OSError:
            continue
        if not path.is_file():
            continue
        if not any(_is_within(path, root) for root in roots):
            print(f"   ⚠️ 附件越界，已忽略: {path}")
            continue
        kind = str(item.get("kind") or attachment_kind(path))
        if kind not in ("image", "text", "binary"):
            kind = attachment_kind(path)
        out.append({
            "path": str(path),
            "name": str(item.get("name") or path.name),
            "kind": kind,
            "size": int(item.get("size") or path.stat().st_size),
        })
    return out


def image_to_data_url(path: str | Path, *, max_side: int = 1024,
                      quality: int = 80) -> str:
    """把图片压缩成 JPEG data URL（带进程内缓存）。"""
    p = Path(path).resolve()
    mtime = p.stat().st_mtime_ns
    cache_key = (str(p), mtime, int(max_side), int(quality))
    cached = _IMAGE_CACHE.get(cache_key)
    if cached:
        return cached

    from PIL import Image

    im = Image.open(p)
    im.thumbnail((max_side, max_side))
    if im.mode in ("RGBA", "P", "LA"):
        im = im.convert("RGB")
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=quality)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    url = f"data:image/jpeg;base64,{b64}"
    # 简单上限，避免长会话里缓存无限增长
    if len(_IMAGE_CACHE) >= 32:
        _IMAGE_CACHE.clear()
    _IMAGE_CACHE[cache_key] = url
    return url


def build_attachment_parts(
    attachments: Iterable[Dict[str, Any]] | None,
    *,
    max_image_side: int = 1024,
    max_text_chars: int = 20000,
) -> List[Dict[str, Any]]:
    """把附件列表转成 OpenAI 兼容的 content 数组片段。"""
    parts: List[Dict[str, Any]] = []
    for idx, att in enumerate(attachments or [], start=1):
        path = Path(str(att.get("path") or ""))
        name = str(att.get("name") or path.name)
        kind = str(att.get("kind") or attachment_kind(path))
        if kind == "image":
            try:
                url = image_to_data_url(path, max_side=max_image_side)
                parts.append({
                    "type": "text",
                    "text": f"[附件 {idx}: {name}（图片，已随本条消息附带，可直接观察）]",
                })
                parts.append({"type": "image_url", "image_url": {"url": url}})
            except Exception as exc:  # noqa: BLE001 - 单张图失败不影响其他附件
                parts.append({
                    "type": "text",
                    "text": f"[附件 {idx}: {name} 图片加载失败：{exc}]",
                })
        elif kind == "text":
            try:
                content = path.read_text(encoding="utf-8", errors="replace")
                if len(content) > max_text_chars:
                    content = content[:max_text_chars] + (
                        f"\n...(内容已截断，原文件共 {len(content)} 字符)"
                    )
                parts.append({
                    "type": "text",
                    "text": f"[附件 {idx}: {name}]\n{content}",
                })
            except Exception as exc:  # noqa: BLE001
                parts.append({
                    "type": "text",
                    "text": f"[附件 {idx}: {name} 读取失败：{exc}]",
                })
        else:
            parts.append({
                "type": "text",
                "text": (
                    f"[附件 {idx}: {name}（二进制，路径 `{path}`）。"
                    "如需处理，请调用 read_file 或 run_shell]"
                ),
            })
    return parts


def build_user_content(
    text: str,
    attachments: Iterable[Dict[str, Any]] | None,
    **kwargs: Any,
) -> Any:
    """构造用户消息内容：无附件时仍是纯字符串，保持向后兼容。"""
    atts = list(attachments or [])
    if not atts:
        return text
    parts: List[Dict[str, Any]] = [{"type": "text", "text": text or ""}]
    parts.extend(build_attachment_parts(atts, **kwargs))
    return parts


__all__ = [
    "IMAGE_EXTS",
    "TEXT_EXTS",
    "attachment_kind",
    "allowed_attachment_roots",
    "validate_attachments",
    "image_to_data_url",
    "build_attachment_parts",
    "build_user_content",
]
