"""Bounded project operations. Prepare the exact change before asking, recheck at commit."""

import base64
import difflib
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import zipfile

LIMIT = 2_000_000
LOCK = threading.Lock()
SKIP = {
    ".git",
    ".starlight",
    ".ssh",
    "node_modules",
    ".venv",
    "__pycache__",
    "dist",
    "build",
}
READS = {"search", "duplicates", "extract", "inventory", "history"}
WRITES = {"patch", "rename", "deliver", "undo", "document"}


def target(root, name):
    root = Path(root).resolve(strict=True)
    p = Path(name or ".")
    if (
        not root.is_dir()
        or p.drive
        and not p.is_absolute()
        or str(p).startswith(("\\\\", "//"))
    ):
        raise ValueError()
    path = root / p
    if ":" in str(path)[len(path.drive) :] or path.is_reserved():
        raise ValueError()
    real = path.resolve()
    rel = real.relative_to(root)
    if any(part.casefold() in SKIP or part.endswith((" ", ".")) for part in rel.parts):
        raise ValueError()
    return real


def data(p):
    if not p.exists():
        return None
    with p.open("rb") as f:
        raw = f.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError()
    return raw


def atomic(p, raw):
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    finally:
        Path(tmp).unlink(missing_ok=True)


def digest(raw):
    return hashlib.sha256(raw).hexdigest() if raw is not None else None


def extract(p):
    raw = data(p)
    if not raw:
        return ""
    f = io.BytesIO(raw)
    ext = p.suffix.lower()
    if ext in {".docx", ".xlsx", ".pptx"}:
        from defusedxml.ElementTree import fromstring

        with zipfile.ZipFile(f) as archive:
            if sum(x.file_size for x in archive.infolist()) > 16_000_000:
                raise ValueError()
            names = [
                n
                for n in archive.namelist()
                if n.endswith(".xml")
                and n.startswith(
                    (
                        "word/document.",
                        "ppt/slides/slide",
                        "xl/sharedStrings.",
                        "xl/worksheets/sheet",
                    )
                )
            ]
            return "\n".join(
                " ".join(fromstring(archive.read(n)).itertext()) for n in names[:50]
            )[:30000]
    if ext == ".pdf":
        from pypdf import PdfReader

        pdf = PdfReader(f)
        return "\n".join(page.extract_text()[:5000] for page in pdf.pages[:10])[:30000]
    return raw.decode("utf-8-sig")[:30000]


def document(path, text, replace):
    """Paragraphs, TSV rows or slide blocks. Exact replacement preserves other runs."""
    ext, buf = path.suffix.lower(), io.BytesIO()
    src = io.BytesIO(data(path)) if replace else None
    count = 0
    if replace and ext != ".pdf":
        extract(path)  # enforce the expanded size limit
    if ext == ".xlsx":
        import openpyxl

        book = openpyxl.load_workbook(src) if src else openpyxl.Workbook()
        if src:
            for sheet in book:
                for cell in sheet._cells.values():
                    if cell.data_type == "s" and replace in str(cell.value):
                        cell.value = cell.value.replace(replace, text)
                        cell.data_type = "s"
                        count += 1
        else:
            for i, row in enumerate(text.splitlines(), 1):
                for j, value in enumerate(row.split("\t"), 1):
                    sheet = book.active.cell(i, j, value)
                    sheet.data_type = "s"
        book.save(buf)
    elif ext in {".docx", ".pptx"}:
        if ext == ".docx":
            from docx import Document

            book = Document(src)
            if not src:
                for line in text.splitlines():
                    book.add_paragraph(line)
            paragraphs = book.paragraphs
        else:
            from pptx import Presentation

            book = Presentation(src)
            if not src:
                for block in text.split("\n\n")[:80]:
                    slide = book.slides.add_slide(book.slide_layouts[1])
                    title, _, detail = block.partition("\n")
                    slide.shapes.title.text = title
                    slide.placeholders[1].text = detail
            paragraphs = [
                p
                for s in book.slides
                for shape in s.shapes
                if shape.has_text_frame
                for p in shape.text_frame.paragraphs
            ]
        if src:
            for para in paragraphs:
                for run in para.runs:
                    if replace in run.text:
                        run.text = run.text.replace(replace, text)
                        count += 1
        book.save(buf)
    elif ext == ".pdf":
        from reportlab.pdfgen.canvas import Canvas
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        import textwrap

        canvas = Canvas(buf)
        font = Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts" / "arial.ttf"
        pdfmetrics.registerFont(TTFont("SW", str(font)))
        y = 790
        for line in text.splitlines():
            for part in textwrap.wrap(line, 74) or [""]:
                if y < 50:
                    canvas.showPage()
                    y = 790
                canvas.setFont("SW", 11)
                canvas.drawString(40, y, part)
                y -= 16
        canvas.save()
        if replace == "append":
            from pypdf import PdfWriter

            writer = PdfWriter()
            writer.append(src)
            writer.append(io.BytesIO(buf.getvalue()))
            buf = io.BytesIO()
            writer.write(buf)
            count = 1
    else:
        raise ValueError()
    if replace and not count:
        raise ValueError()
    return buf.getvalue()


class Project:
    def __init__(self, root):
        self.root = target(root, ".")
        self.history = []
        self.index_enabled = False
        self._index_lock = threading.Lock()
        self._revision = 0
        self.index = {}
        self.index_size = 0

    def path(self, name):
        return target(self.root, name)

    def invalidate(self, paths=None):
        # A settings change or a file edit may race with a slow document reader.
        with self._index_lock:
            self._revision += 1
            if paths is None:
                self.index.clear()
                self.index_size = 0
            else:
                for path in paths:
                    if entry := self.index.pop(path, None):
                        self.index_size -= len(entry[1])

    def indexed_text(self, p):
        if not self.index_enabled:
            return extract(p)
        stat = p.stat()
        key = (stat.st_size, stat.st_mtime_ns, stat.st_ino)
        with self._index_lock:
            revision = self._revision
            entry = self.index.get(p)
            if self.index_enabled and entry and entry[0] == key:
                return entry[1]
        text = extract(p)
        with self._index_lock:
            if not self.index_enabled or self._revision != revision:
                return text
            if old := self.index.pop(p, None):
                self.index_size -= len(old[1])
            while self.index and (
                len(self.index) >= 1000 or self.index_size + len(text) > 4_000_000
            ):
                self.index_size -= len(self.index.pop(next(iter(self.index)))[1])
            self.index[p] = (key, text)
            self.index_size += len(text)
        return text

    def scan(self, msg, stop):
        action = msg["action"]
        if action == "history":
            return [
                str(p.relative_to(self.root))
                for changes in reversed(self.history)
                for p, *_ in changes
            ]
        folder = self.path(msg.get("path"))
        if action == "extract":
            return extract(folder)
        query = msg.get("query", "").casefold()
        hits, seen, total, size = [], {}, 0, 0
        if not folder.is_dir() or action not in READS:
            raise ValueError()
        for directory, dirs, files in os.walk(folder):
            dirs[:] = [
                d
                for d in dirs
                if d.casefold() not in SKIP
                and not d.startswith(".")
                and not (Path(directory) / d).is_junction()
                and not (Path(directory) / d).is_symlink()
            ]
            for name in files:
                if stop():
                    raise InterruptedError()
                if name.startswith("."):
                    continue
                total += 1
                if total > 5000 or size > 64_000_000 or len(hits) >= 100:
                    return {"items": hits, "limited": True}
                try:
                    p = self.path(Path(directory) / name)
                    rel = str(p.relative_to(self.root))
                    if (
                        action == "inventory"
                        or action == "search"
                        and query in rel.casefold()
                    ):
                        hits.append(rel)
                        continue
                    size += p.stat().st_size
                    if action == "duplicates":
                        key = digest(data(p))
                        if key in seen:
                            hits.append([seen[key], rel])
                        seen[key] = rel
                    elif action == "search":
                        content = self.indexed_text(p)
                        i = content.casefold().find(query)
                        if i >= 0:
                            hits.append([rel, content[max(0, i - 80) : i + 160]])
                except Exception:
                    continue
        return {"items": hits, "limited": False}

    def prepare(self, msg):
        action = msg["action"]
        if action == "undo":
            return [(p, new, old) for p, old, new in reversed(self.history[-1])]
        if action == "rename":
            changes, names = [], set()
            if not 1 <= len(msg["moves"]) <= 50:
                raise ValueError()
            for pair in msg["moves"]:
                a, b = self.path(pair["source"]), self.path(pair["destination"])
                if a in names or b in names or b.exists() or not a.is_file():
                    raise ValueError()
                names.update((a, b))
                old = data(a)
                changes.extend([(b, None, old), (a, old, None)])
                if sum(len(row[1] or b"") for row in changes) > 4_000_000:
                    raise ValueError()
            return changes
        if not msg.get("path"):
            raise ValueError()
        p = self.path(msg["path"])
        old = data(p)
        text = msg.get("content", "")
        if action == "patch":
            before = msg["before"].encode()
            if not before or not old or old.count(before) != 1:
                raise ValueError()
            new = old.replace(before, text.encode())
        elif action == "write":
            new = text.encode()
        elif action == "deliver":
            new = base64.b64decode(msg["payload"], validate=True)
        elif action == "document":
            new = document(p, text, msg.get("before"))
        else:
            raise ValueError()
        if len(new) > LIMIT:
            raise ValueError()
        return [(p, old, new)]

    def preview(self, changes, msg):
        lines = [msg["action"].upper()]
        if msg["action"] == "deliver":
            lines.append(json.dumps([msg.get("filename"), msg.get("artifact_id")]))
        for p, old, new in changes:
            lines.append(f"{p}   {len(old or b'')} → {len(new or b'')} bytes")
            if msg["action"] in {"write", "patch"}:
                # Never return existing file contents to the service before read approval.
                if msg["action"] == "patch":
                    lines.append("- " + json.dumps(msg["before"], ensure_ascii=False))
                lines.append("+ " + json.dumps(msg["content"], ensure_ascii=False))
            else:
                lines.append("SHA-256 " + str(digest(new)))
        if msg["action"] == "document":
            lines.append(
                json.dumps([msg.get("before"), msg.get("content")], ensure_ascii=False)
            )
        return "\n".join(lines)

    def diff(self, changes):
        for path, old, new in changes:
            yield str(path)
            try:
                yield from difflib.unified_diff(
                    (old or b"").decode().splitlines(),
                    (new or b"").decode().splitlines(),
                    lineterm="",
                )
            except UnicodeError:
                yield f"Binary file   {len(old or b'')} → {len(new or b'')} bytes"

    def commit(self, changes, undo=False, stop=lambda: False):
        with LOCK:
            if undo and (
                not self.history
                or changes != [(p, n, o) for p, o, n in reversed(self.history[-1])]
            ):
                raise ValueError()
            for p, old, _ in changes:
                if self.path(p) != p or data(p) != old:
                    raise ValueError()
            done = []
            try:
                for p, old, new in changes:
                    if stop() or self.path(p) != p or data(p) != old:
                        raise InterruptedError()
                    if new is None:
                        p.unlink()
                    else:
                        atomic(p, new)
                    done.append((p, old, new))
                    if data(p) != new:
                        raise OSError("Verification failed")
            except Exception:
                for p, old, new in reversed(done):
                    if data(p) == new:
                        p.unlink() if old is None else atomic(p, old)
                raise
            finally:
                self.invalidate(p for p, _, _ in done)
            if undo:
                self.history.pop()
            else:
                self.history.append(changes)
                del self.history[:-10]
            return {
                "status": "ok",
                "path": str(changes[0][0]),
                "bytes": len(changes[0][2] or b""),
                "result": f"Verified {len(changes)} file changes.",
            }
