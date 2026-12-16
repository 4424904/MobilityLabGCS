"""파일·문서 업무 — 허용된 폴더 안에서만 검색·읽기·요약·정리·초안 저장.

안전 장치
- 모든 경로는 실제 경로(심볼릭 링크 해석 후)가 허용 폴더 안에 있어야 함 → 그 밖은 PermissionError
- 삭제 기능 없음. 정리는 같은 폴더 안 하위 폴더로 '이동'만, 되돌리기 기록(undo)을 남김
- 저장 시 같은 이름이 있으면 덮어쓰지 않고 '이름 (2).확장자'로 저장
- 읽기 크기 제한 (문서당 글자 수·PDF 쪽수·엑셀 행 수) — 큰 파일 때문에 멈추지 않게
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time
import zipfile
from pathlib import Path

TEXT_EXT = {".txt", ".md", ".csv", ".log", ".json", ".yaml", ".yml", ".ini", ".py", ".xml", ".html", ".htm"}
DOC_EXT = {".docx", ".xlsx", ".xlsm", ".pdf", ".hwpx", ".pptx"} | TEXT_EXT
TYPE_GROUPS = {"문서": {".doc", ".docx", ".hwp", ".hwpx", ".txt", ".md", ".rtf", ".odt"}, "PDF": {".pdf"},
               "표·데이터": {".xls", ".xlsx", ".xlsm", ".csv", ".json", ".ods"}, "발표자료": {".ppt", ".pptx", ".key", ".odp"},
               "이미지": {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".heic", ".tif", ".tiff", ".svg"},
               "영상": {".mp4", ".mov", ".avi", ".mkv", ".wmv"}, "음성": {".mp3", ".wav", ".m4a", ".flac", ".aac"},
               "압축": {".zip", ".7z", ".rar", ".tar", ".gz"}, "비행로그": {".ulg", ".tlog", ".bin", ".log"},
               "설치파일": {".exe", ".msi", ".deb", ".appimage"}}
MAX_CHARS = 60000


def default_roots() -> list[str]:
    home = Path.home()
    out = []
    for name in ("Documents", "문서", "Desktop", "바탕 화면", "바탕화면", "Downloads", "다운로드"):
        p = home / name
        if p.is_dir():
            out.append(str(p))
    return out or [str(home)]


def output_dir(settings) -> Path:
    d = (settings.get("work") or {}).get("output_dir") or ""
    p = Path(d) if d else (Path.home() / ("Documents" if (Path.home() / "Documents").is_dir() else "") / "EVE 업무자료")
    p.mkdir(parents=True, exist_ok=True)
    return p


class Files:
    def __init__(self, settings, undo_dir: Path):
        self.settings = settings
        self.undo_dir = Path(undo_dir)
        self.undo_dir.mkdir(parents=True, exist_ok=True)

    # ---------- 허용 폴더 ----------
    def roots(self) -> list[Path]:
        w = self.settings.get("work") or {}
        rs = [Path(x) for x in (w.get("roots") or default_roots())]
        rs.append(output_dir(self.settings))
        out = []
        for r in rs:
            try:
                rp = r.expanduser().resolve()
                if rp.is_dir() and rp not in out:
                    out.append(rp)
            except OSError:
                pass
        # 다른 허용 폴더 안에 들어 있는 폴더는 빼서 같은 파일이 두 번 나오지 않게
        return [r for r in out if not any(o != r and o in r.parents for o in out)]

    def guard(self, path: str | Path) -> Path:
        p = Path(path).expanduser()
        try:
            rp = p.resolve()
        except OSError as e:
            raise PermissionError(f"경로를 확인할 수 없습니다: {p}") from e
        for r in self.roots():
            if rp == r or r in rp.parents:
                return rp
        raise PermissionError(f"허용된 업무 폴더 밖이라 접근하지 않습니다: {p}")

    def resolve_folder(self, name: str) -> Path | None:
        """'다운로드 폴더', '바탕화면', '문서', '업무자료' 또는 허용 폴더 안의 하위 폴더 이름"""
        n = (name or "").strip().replace("폴더", "").strip()
        alias = {"다운로드": ("Downloads", "다운로드"), "바탕화면": ("Desktop", "바탕 화면", "바탕화면"),
                 "바탕 화면": ("Desktop", "바탕 화면"), "문서": ("Documents", "문서"), "내 문서": ("Documents", "문서")}
        for k, cands in alias.items():
            if n == k:
                for c in cands:
                    p = Path.home() / c
                    if p.is_dir():
                        try:
                            return self.guard(p)
                        except PermissionError:
                            return None
        if n in ("업무자료", "eve 업무자료", "EVE 업무자료", "결과물"):
            return output_dir(self.settings)
        if n and Path(n).is_absolute():
            try:
                return self.guard(n) if Path(n).is_dir() else None
            except PermissionError:
                return None
        for r in self.roots():
            for d in self._walk_dirs(r, 3):
                if d.name == n:
                    return d
        return None

    @staticmethod
    def _walk_dirs(root: Path, depth: int):
        stack = [(root, 0)]
        while stack:
            d, k = stack.pop()
            yield d
            if k >= depth:
                continue
            try:
                for c in d.iterdir():
                    if c.is_dir() and not c.name.startswith("."):
                        stack.append((c, k + 1))
            except OSError:
                pass

    # ---------- 검색 ----------
    def search(self, query: str, exts: set[str] | None = None, folder: Path | None = None, limit: int = 20,
               content: bool = False, cancel=None, budget_s: float = 6.0) -> list[dict]:
        """이름(및 원하면 내용)으로 찾기. 최근 수정한 것 우선"""
        words = [w for w in re.split(r"\s+", query.lower()) if w]
        roots = [self.guard(folder)] if folder else self.roots()
        t0, scanned, hits = time.time(), 0, []
        for r in roots:
            for dirpath, dirnames, filenames in os.walk(r):
                dirnames[:] = [d for d in dirnames if not d.startswith((".", "$")) and d not in ("node_modules", "__pycache__")]
                for fn in filenames:
                    scanned += 1
                    if scanned % 500 == 0 and ((cancel and cancel()) or time.time() - t0 > budget_s):
                        return self._rank(hits, limit)
                    ext = os.path.splitext(fn)[1].lower()
                    if exts and ext not in exts:
                        continue
                    low = fn.lower()
                    sc = _name_score(low, words)
                    p = Path(dirpath) / fn
                    if sc == 0 and content and ext in TEXT_EXT | {".docx", ".hwpx"} and words:
                        try:
                            txt = self.read(p, max_chars=20000)["text"].lower()
                            sc = 0.5 if all(w in txt for w in words) else 0
                        except Exception:  # noqa: BLE001
                            sc = 0
                    if sc > 0 or not words:
                        try:
                            st = p.stat()
                        except OSError:
                            continue
                        hits.append({"path": str(p), "name": fn, "folder": dirpath, "size": st.st_size, "mtime": st.st_mtime,
                                     "score": sc})
        return self._rank(hits, limit)

    @staticmethod
    def _rank(hits, limit):
        seen, out = set(), []
        for h in sorted(hits, key=lambda h: (-h.get("score", 0), -h["mtime"])):
            if h["path"] not in seen:
                seen.add(h["path"])
                out.append(h)
        return out[:limit]

    # ---------- 읽기 ----------
    def read(self, path: str | Path, max_chars: int = MAX_CHARS) -> dict:
        p = self.guard(path)
        ext = p.suffix.lower()
        meta = {"path": str(p), "name": p.name, "ext": ext, "size": p.stat().st_size}
        if ext in TEXT_EXT:
            raw = p.read_bytes()[: max_chars * 4]
            for enc in ("utf-8", "cp949", "utf-16"):
                try:
                    text = raw.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            else:
                text = raw.decode("utf-8", "replace")
            return {**meta, "kind": "텍스트", "text": text[:max_chars]}
        if ext == ".docx":
            import docx
            d = docx.Document(str(p))
            lines = [x.text for x in d.paragraphs if x.text.strip()]
            for t in d.tables[:10]:
                for row in t.rows[:30]:
                    lines.append(" | ".join(c.text.strip() for c in row.cells))
            return {**meta, "kind": "Word 문서", "text": "\n".join(lines)[:max_chars]}
        if ext in (".xlsx", ".xlsm"):
            import openpyxl
            wb = openpyxl.load_workbook(str(p), read_only=True, data_only=True)
            out, sheets = [], []
            for ws in wb.worksheets[:8]:
                rows = 0
                out.append(f"[시트: {ws.title}]")
                for row in ws.iter_rows(values_only=True):
                    vals = ["" if v is None else str(v) for v in row]
                    if any(vals):
                        out.append(" | ".join(vals)[:400])
                        rows += 1
                    if rows >= 200:
                        out.append("…(이하 생략)")
                        break
                sheets.append({"name": ws.title, "rows_read": rows})
            wb.close()
            return {**meta, "kind": "Excel 표", "sheets": sheets, "text": "\n".join(out)[:max_chars]}
        if ext == ".pdf":
            from pypdf import PdfReader
            r = PdfReader(str(p))
            pages = []
            for i, pg in enumerate(r.pages[:40]):
                pages.append(pg.extract_text() or "")
            text = "\n".join(pages)
            note = "" if text.strip() else "글자를 추출할 수 없는 PDF(스캔 이미지일 가능성)"
            return {**meta, "kind": "PDF", "pages": len(r.pages), "text": text[:max_chars], "note": note}
        if ext in (".hwpx", ".pptx"):
            texts = []
            with zipfile.ZipFile(p) as z:
                names = sorted(n for n in z.namelist() if (n.startswith("Contents/section") or n.startswith("ppt/slides/slide"))
                               and n.endswith(".xml"))
                for n in names[:60]:
                    xml = z.read(n).decode("utf-8", "replace")
                    t = re.sub(r"<[^>]+>", " ", re.sub(r"</(hp:p|a:p)>", "\n", xml))
                    texts.append(re.sub(r"[ \t]+", " ", t))
            return {**meta, "kind": "한글(hwpx)" if ext == ".hwpx" else "PowerPoint", "text": "\n".join(texts)[:max_chars]}
        if ext in (".hwp", ".doc", ".xls", ".ppt"):
            raise ValueError(f"{ext} 형식(구버전·한글 hwp)은 아직 내용을 읽을 수 없어요. docx·xlsx·pdf·hwpx 로 저장하면 읽을 수 있어요.")
        raise ValueError(f"{ext or '확장자 없는'} 파일은 내용을 읽을 수 없어요")

    # ---------- 정리 (이동만, 되돌리기 가능) ----------
    def plan_organize(self, folder: Path, by: str = "type") -> list[dict]:
        folder = self.guard(folder)
        moves = []
        for f in sorted(folder.iterdir()):
            if not f.is_file() or f.name.startswith(".") or f.name.lower() in ("desktop.ini", "thumbs.db"):
                continue
            if by == "date":
                sub = time.strftime("%Y-%m", time.localtime(f.stat().st_mtime))
            else:
                ext = f.suffix.lower()
                sub = next((g for g, es in TYPE_GROUPS.items() if ext in es), "기타")
            moves.append({"src": str(f), "dst": str(folder / sub / f.name), "group": sub})
        return moves

    def apply_moves(self, moves: list[dict], job_id: str, cancel=None, progress=None) -> dict:
        done = []
        for i, m in enumerate(moves):
            if cancel and cancel():
                break
            src, dst = self.guard(m["src"]), Path(m["dst"])
            self.guard(dst.parent if dst.parent.exists() else dst.parent.parent)
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst = unique_path(dst)
            shutil.move(str(src), str(dst))
            done.append({"src": str(src), "dst": str(dst)})
            if progress:
                progress(i + 1, len(moves))
        (self.undo_dir / f"{job_id}.json").write_text(json.dumps({"t": time.time(), "moves": done}, ensure_ascii=False, indent=1),
                                                     encoding="utf-8")
        return {"moved": len(done), "total": len(moves), "undo": job_id}

    def undo(self, job_id: str) -> dict:
        f = self.undo_dir / f"{job_id}.json"
        if not f.exists():
            raise FileNotFoundError("되돌릴 기록이 없습니다")
        moves = json.loads(f.read_text(encoding="utf-8"))["moves"]
        back = 0
        for m in reversed(moves):
            d, s = Path(m["dst"]), Path(m["src"])
            if d.exists() and not s.exists():
                self.guard(d)
                shutil.move(str(d), str(s))
                back += 1
                try:
                    d.parent.rmdir()            # 비었으면 정리 때 만든 하위 폴더 제거 (비어 있지 않으면 그대로)
                except OSError:
                    pass
        f.rename(f.with_suffix(".undone.json"))
        return {"restored": back, "total": len(moves)}

    # ---------- 저장 (덮어쓰기 없음) ----------
    def save_draft(self, title: str, body: str, fmt: str = "docx") -> Path:
        safe = re.sub(r'[\\/:*?"<>|]+', " ", title).strip()[:60] or "EVE 문서"
        p = unique_path(output_dir(self.settings) / f"{time.strftime('%Y%m%d')} {safe}.{fmt}")
        if fmt == "docx":
            import docx
            d = docx.Document()
            d.add_heading(safe, level=1)
            for block in body.split("\n"):
                b = block.strip()
                if not b:
                    continue
                if re.match(r"^#{1,3}\s", b):
                    d.add_heading(b.lstrip("# ").strip(), level=2)
                elif re.match(r"^[-•]\s", b):
                    d.add_paragraph(b[2:].strip(), style="List Bullet")
                else:
                    d.add_paragraph(b)
            d.add_paragraph(f"작성: MOBILITY LAB EVE · {time.strftime('%Y-%m-%d %H:%M')} (초안 — 검토 후 사용)")
            d.save(str(p))
        else:
            p.write_text(f"# {safe}\n\n{body}\n\n— 작성: MOBILITY LAB EVE · {time.strftime('%Y-%m-%d %H:%M')} (초안)\n", encoding="utf-8")
        return p


def _name_score(name: str, words: list[str]) -> float:
    """파일 이름이 검색어와 얼마나 맞는지: 단어 그대로 2점, 끝 한 글자 뺀 형태(보고서→보고) 1점. 하나라도 없으면 0"""
    if not words:
        return 1.0
    norm = re.sub(r"[_\-.()\[\]]+", " ", name)
    total = 0.0
    for w in words:
        if w in name or w in norm:
            total += 2
        elif len(w) >= 3 and w[:-1] in name:
            total += 1
        else:
            return 0.0
    return total


def unique_path(p: Path) -> Path:
    if not p.exists():
        return p
    for i in range(2, 1000):
        q = p.with_name(f"{p.stem} ({i}){p.suffix}")
        if not q.exists():
            return q
    raise FileExistsError(str(p))


def extractive_summary(text: str, n: int = 4) -> str:
    """AI 없이 요약: 제목·숫자·핵심어가 많은 문장 위주로 n개"""
    sents = [s.strip() for s in re.split(r"(?<=[.!?。])\s+|\n+", text) if 12 <= len(s.strip()) <= 220]
    if not sents:
        return text.strip()[:300]
    words: dict[str, int] = {}
    for s in sents:
        for w in re.findall(r"[가-힣A-Za-z]{2,}", s):
            words[w] = words.get(w, 0) + 1
    def score(i, s):
        ws = re.findall(r"[가-힣A-Za-z]{2,}", s)
        return sum(words.get(w, 0) for w in ws) / (len(ws) + 3) + (0.6 if re.search(r"\d", s) else 0) + (1.0 if i < 2 else 0)
    top = sorted(range(len(sents)), key=lambda i: -score(i, sents[i]))[:n]
    return " ".join(sents[i] for i in sorted(top))
