"""Bounded in-memory text extraction. Never unpack an archive onto the host."""

from io import BytesIO
from pathlib import PurePosixPath
from zipfile import ZipFile
import re

from defusedxml import ElementTree
from fastapi import HTTPException, UploadFile
from pypdf import PdfReader

MAX_BYTES = 16 * 1024 * 1024
MAX_CHARS = 1_000_000
TEXT_TYPES = {
    ".txt",
    ".md",
    ".mdx",
    ".markdown",
    ".json",
    ".jsonl",
    ".csv",
    ".tsv",
    ".log",
    ".rst",
    ".yaml",
    ".yml",
    ".xml",
    ".tex",
    ".toml",
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".sql",
    ".java",
    ".rs",
    ".go",
    ".css",
    ".srt",
    ".vtt",
}


def validate_relative_path(path: str, filename: str | None = None) -> str:
    """Keep a display-only path. It is never resolved or read on the server."""
    parts = path.split("/")
    if (
        not path
        or len(path) > 1024
        or re.search(r"[:\\\x00-\x1f\x7f]", path)
        or any(
            not p.strip()
            or p != p.strip()
            or len(p) > 260
            or p.startswith(".")
            or p.casefold() in {"dist", "node_modules", "__pycache__"}
            for p in parts
        )
        or (filename is not None and (len(parts) < 2 or parts[-1] != filename))
    ):
        raise HTTPException(422, "目录路径无效，请重新选择文件夹")
    return path


async def read_file(file: UploadFile, limit: int = MAX_BYTES) -> tuple[str, bytes]:
    name = PurePosixPath((file.filename or "").replace("\\", "/")).name
    if not name.strip() or len(name) > 260 or re.search(r"[\x00-\x1f]", name):
        raise HTTPException(422, "文件名无效或过长")
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"单个文件不能超过 {limit // 1024 // 1024} MiB")
    return name.strip(), data


def zip_member(raw: bytes, member: str, limit: int) -> bytes:
    with ZipFile(BytesIO(raw)) as archive:
        entries = [i for i in archive.infolist() if i.filename == member]
        if len(entries) != 1 or entries[0].flag_bits & 1:
            raise ValueError("Expected a single, unencrypted member")
        if entries[0].file_size > limit:
            raise HTTPException(413, "压缩包中的目标文件过大")
        with archive.open(entries[0]) as source:
            result = source.read(limit + 1)
        if len(result) > limit:
            raise HTTPException(413, "解压后文件过大")
        return result


def extract_document(filename: str, raw: bytes) -> tuple[str, str]:
    suffix = PurePosixPath(filename).suffix.lower()
    try:
        if suffix == ".docx":
            xml = zip_member(raw, "word/document.xml", MAX_BYTES)
            root = ElementTree.fromstring(xml, forbid_dtd=True)
            ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
            content = "\n".join(
                "".join(node.text or "" for node in paragraph.iter(ns + "t"))
                for paragraph in root.iter(ns + "p")
            )
        elif suffix == ".pdf":
            reader = PdfReader(BytesIO(raw))
            if reader.is_encrypted or len(reader.pages) > 500:
                raise HTTPException(422, "请选择未加密、500 页以内的文字 PDF")
            pages, length = [], 0
            for page in reader.pages:
                text = page.extract_text() or ""
                length += len(text)
                if length > MAX_CHARS:
                    raise HTTPException(413, "提取的文本超过 100 万字")
                pages.append(text)
            content = "\n".join(pages)
        elif suffix in TEXT_TYPES:
            content = raw.decode("utf-8-sig")
        else:
            raise HTTPException(415, "暂不支持此格式，请选择 UTF-8 文本、DOCX 或文字 PDF")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, "无法解析文件，请检查文件完整性或文本编码") from exc
    if not content.strip() or "\0" in content:
        raise HTTPException(422, "未找到有效文字。扫描件请先进行文字识别。")
    if len(content) > MAX_CHARS:
        raise HTTPException(413, "提取的文本超过 100 万字")
    return content, {".md": "markdown", ".txt": "text"}.get(suffix, suffix[1:])
