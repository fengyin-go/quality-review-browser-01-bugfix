"""生产审查台领域服务：审查提交编号、文件版次、问题原编号、标注待办与改进清单。

设计要点（对应验收场景）：
- 每次提交都生成稳定的「审查编号」(review_no) 并原样保存提交内容，
  同一文件的不同内容分别生成不同版次 (version_no/version_label)，
  旧版与修订版的问题永远按各自提交内容的实际行号保存。
- 每条审查问题拥有与审查列表一致的「原编号」issue_no = ``{review_no}-I{seq}``，
  审查结果列表与问题标注待办通过该编号一一对应。
- 采纳审查结果会把问题幂等回写到标注待办；提取/重试以
  (review_no, issue_no) 唯一约束 + 幂等键去重，浏览器中断后重试只记一次。
- 标注人员按审查编号 + 文件版次核对实际行号，确认后才写入改进清单。
- 优先级决定待办下一件办理的文件版次；文件当前实际采用版次单独记录。

数据落在独立 sqlite 文件（默认 runtime/review_desk.sqlite3），
与 18 个通用模块的 workbench.sqlite3 互不影响。
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any

from app.code_review_engine import (
    MatchResult,
    generate_fix_suggestions,
    match_rules,
)

PRIORITY_LABELS = {1: "高", 2: "中", 3: "低"}
PRIORITY_RANK = {1: 0, 2: 1, 3: 2}

TODO_PENDING = "pending"        # 已提取，待核对行号
TODO_VERIFIED = "line_verified"  # 行号已核对，待确认标注
TODO_CONFIRMED = "confirmed"    # 已确认，进入改进清单

_LOCK = threading.Lock()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _today() -> str:
    return datetime.now().strftime("%Y%m%d")


def file_basename(file_path: str) -> str:
    return str(file_path or "").replace("\\", "/").rstrip("/").split("/")[-1] or file_path


class ReviewDeskStore:
    """审查台持久化与领域操作。所有写操作在一个 sqlite 事务内完成。"""

    def __init__(self) -> None:
        self.path = Path(os.environ.get("REVIEW_DESK_DB", "runtime/review_desk.sqlite3"))
        if not self.path.is_absolute():
            # 相对路径以后端工作目录（run.sh 所在的 backend/）为基准。
            self.path = Path.cwd() / self.path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    def _init_schema(self) -> None:
        with closing(self.connect()) as db, db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS review_seq (
                    day TEXT PRIMARY KEY,
                    seq INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS reviews (
                    review_no TEXT PRIMARY KEY,
                    file_path TEXT NOT NULL,
                    file_name TEXT NOT NULL,
                    version_no INTEGER NOT NULL,
                    version_label TEXT NOT NULL,
                    language TEXT NOT NULL DEFAULT 'python',
                    priority INTEGER NOT NULL DEFAULT 2,
                    adopted INTEGER NOT NULL DEFAULT 0,
                    adopted_at TEXT,
                    client_submit_id TEXT UNIQUE,
                    created_at TEXT NOT NULL,
                    content TEXT NOT NULL,
                    line_count INTEGER NOT NULL DEFAULT 0,
                    total_violations INTEGER NOT NULL DEFAULT 0,
                    by_severity TEXT NOT NULL DEFAULT '{}',
                    result_json TEXT NOT NULL DEFAULT '{}'
                );
                CREATE TABLE IF NOT EXISTS review_issues (
                    issue_no TEXT PRIMARY KEY,
                    review_no TEXT NOT NULL,
                    seq INTEGER NOT NULL,
                    rule_id TEXT NOT NULL,
                    rule_name TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    line INTEGER NOT NULL,
                    code_snippet TEXT NOT NULL DEFAULT '',
                    message TEXT NOT NULL DEFAULT '',
                    fix_suggestion TEXT NOT NULL DEFAULT '',
                    category TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY(review_no) REFERENCES reviews(review_no)
                );
                CREATE INDEX IF NOT EXISTS idx_issues_review ON review_issues(review_no, seq);
                CREATE TABLE IF NOT EXISTS todo_items (
                    issue_no TEXT PRIMARY KEY,
                    review_no TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    version_no INTEGER NOT NULL,
                    version_label TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    priority INTEGER NOT NULL DEFAULT 2,
                    engine_line INTEGER NOT NULL,
                    verified_line INTEGER,
                    idem_key TEXT,
                    extracted_at TEXT NOT NULL,
                    verified_at TEXT,
                    confirmed_at TEXT,
                    improvement_no TEXT,
                    extract_runs INTEGER NOT NULL DEFAULT 1,
                    FOREIGN KEY(issue_no) REFERENCES review_issues(issue_no)
                );
                CREATE INDEX IF NOT EXISTS idx_todo_status ON todo_items(status);
                CREATE INDEX IF NOT EXISTS idx_todo_review ON todo_items(review_no);
                CREATE TABLE IF NOT EXISTS improvements (
                    improvement_no TEXT PRIMARY KEY,
                    issue_no TEXT UNIQUE NOT NULL,
                    review_no TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    version_label TEXT NOT NULL,
                    line INTEGER NOT NULL,
                    rule_id TEXT NOT NULL,
                    rule_name TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    problem TEXT NOT NULL DEFAULT '',
                    fix_suggestion TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS file_adoptions (
                    file_path TEXT PRIMARY KEY,
                    adopted_review_no TEXT NOT NULL,
                    adopted_version_label TEXT NOT NULL,
                    adopted_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS extraction_runs (
                    idem_key TEXT PRIMARY KEY,
                    review_no TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    result_json TEXT NOT NULL
                );
                """
            )

    # ------------------------------------------------------------------
    # 编号生成
    # ------------------------------------------------------------------
    def _next_review_no(self, db: sqlite3.Connection) -> str:
        day = _today()
        row = db.execute("SELECT seq FROM review_seq WHERE day=?", (day,)).fetchone()
        seq = (row["seq"] + 1) if row else 1
        db.execute(
            "INSERT INTO review_seq(day, seq) VALUES(?,?) "
            "ON CONFLICT(day) DO UPDATE SET seq=excluded.seq",
            (day, seq),
        )
        return f"CR-{day}-{seq:03d}"

    def _next_improvement_no(self, db: sqlite3.Connection) -> str:
        row = db.execute("SELECT COUNT(*) AS c FROM improvements").fetchone()
        return f"IMP-{int(row['c']) + 1:04d}"

    def _next_version(self, db: sqlite3.Connection, file_path: str, client_label: str | None) -> tuple[int, str]:
        row = db.execute(
            "SELECT COALESCE(MAX(version_no), 0) AS v FROM reviews WHERE file_path=?",
            (file_path,),
        ).fetchone()
        version_no = int(row["v"]) + 1
        label = (client_label or "").strip() or f"v{version_no}"
        return version_no, label

    # ------------------------------------------------------------------
    # 提交审查
    # ------------------------------------------------------------------
    def submit(
        self,
        *,
        code: str,
        file_path: str,
        language: str = "python",
        version_label: str | None = None,
        priority: int | None = None,
        client_submit_id: str | None = None,
    ) -> dict[str, Any]:
        """执行引擎并持久化一次审查提交，返回带原编号的完整审查记录。"""
        results = match_rules(code, file_path, None, language)
        suggestions = generate_fix_suggestions(results, code, file_path)
        return self.record_from_engine(
            code=code,
            file_path=file_path,
            language=language,
            results=results,
            suggestions=suggestions,
            version_label=version_label,
            priority=priority,
            client_submit_id=client_submit_id,
        )

    def record_from_engine(
        self,
        *,
        code: str,
        file_path: str,
        language: str,
        results: list[MatchResult],
        suggestions: list[dict[str, Any]],
        version_label: str | None = None,
        priority: int | None = None,
        client_submit_id: str | None = None,
    ) -> dict[str, Any]:
        """把已由路由/服务执行的引擎结果落库并分配审查编号与问题原编号。"""
        priority = self._normalize_priority(priority)
        now = _now()
        lines = code.splitlines()
        by_severity: dict[str, int] = {}
        for r in results:
            sev = r.severity.value
            by_severity[sev] = by_severity.get(sev, 0) + 1

        with _LOCK, closing(self.connect()) as db, db:
            # 同一客户端提交幂等：网络重试/双击不会生成第二条审查。
            if client_submit_id:
                existing = db.execute(
                    "SELECT review_no FROM reviews WHERE client_submit_id=?",
                    (client_submit_id,),
                ).fetchone()
                if existing:
                    return self.get_review(existing["review_no"])  # type: ignore[return-value]

            review_no = self._next_review_no(db)
            version_no, label = self._next_version(db, file_path, version_label)
            issues: list[dict[str, Any]] = []
            for seq, r in enumerate(results, start=1):
                issue_no = f"{review_no}-I{seq:02d}"
                issues.append({
                    "issue_no": issue_no,
                    "seq": seq,
                    "rule_id": r.rule.rule_id,
                    "rule_name": r.rule.name,
                    "severity": r.severity.value,
                    "line": int(r.line),
                    "code_snippet": r.code_snippet or "",
                    "message": r.message,
                    "fix_suggestion": r.fix_suggestion or r.rule.fix_template or "",
                    "category": r.rule.category,
                })

            # 修复建议在生成后按严重度重排，不能按下标对齐；
            # 用 (规则, 实际行号, 问题描述) 找回对应的问题原编号。
            issue_index = {
                (i["rule_id"], int(i["line"]), i["message"]): i["issue_no"]
                for i in issues
            }
            enriched_suggestions: list[dict[str, Any]] = []
            for s in suggestions:
                key = (str(s.get("rule_id")), int(s.get("line", 0)), str(s.get("issue", "")))
                issue_no = issue_index.get(key)
                if issue_no is None:
                    # 兜底：同规则同行的唯一问题。
                    candidates = [
                        i["issue_no"] for i in issues
                        if i["rule_id"] == s.get("rule_id") and int(i["line"]) == int(s.get("line", 0))
                    ]
                    issue_no = candidates[0] if len(candidates) == 1 else (candidates[0] if candidates else "")
                enriched_suggestions.append({**s, "issue_no": issue_no})

            result_payload = {
                "total_violations": len(results),
                "by_severity": by_severity,
                "violations": [
                    {
                        "issue_no": i["issue_no"],
                        "seq": i["seq"],
                        "rule_id": i["rule_id"],
                        "rule_name": i["rule_name"],
                        "severity": i["severity"],
                        "line": i["line"],
                        "code_snippet": i["code_snippet"],
                        "message": i["message"],
                    }
                    for i in issues
                ],
                "fix_suggestions": enriched_suggestions,
            }
            # 先落父记录 reviews，再落子记录 review_issues（外键约束）。
            db.execute(
                """INSERT INTO reviews
                   (review_no, file_path, file_name, version_no, version_label, language,
                    priority, adopted, client_submit_id, created_at, content, line_count,
                    total_violations, by_severity, result_json)
                   VALUES (?,?,?,?,?,?,?,0,?,?,?,?,?,?,?)""",
                (review_no, file_path, file_basename(file_path), version_no, label,
                 language, priority, client_submit_id, now, code, len(lines),
                 len(results), json.dumps(by_severity, ensure_ascii=False),
                 json.dumps(result_payload, ensure_ascii=False)),
            )
            for issue in issues:
                db.execute(
                    """INSERT INTO review_issues
                       (issue_no, review_no, seq, rule_id, rule_name, severity, line,
                        code_snippet, message, fix_suggestion, category)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (issue["issue_no"], review_no, issue["seq"], issue["rule_id"],
                     issue["rule_name"], issue["severity"], issue["line"],
                     issue["code_snippet"], issue["message"], issue["fix_suggestion"],
                     issue["category"]),
                )
        return self.get_review(review_no)  # type: ignore[return-value]

    @staticmethod
    def _normalize_priority(priority: int | str | None) -> int:
        try:
            p = int(priority) if priority is not None else 2
        except (TypeError, ValueError):
            return 2
        return max(1, min(3, p))

    # ------------------------------------------------------------------
    # 查询
    # ------------------------------------------------------------------
    def _review_row_to_summary(self, row: sqlite3.Row) -> dict[str, Any]:
        extracted = db_count(self.connect(), "todo_items", "review_no=?", (row["review_no"],))
        confirmed = db_count(
            self.connect(), "todo_items", "review_no=? AND status='confirmed'", (row["review_no"],)
        )
        return {
            "review_no": row["review_no"],
            "review_id": row["review_no"],
            "file_path": row["file_path"],
            "file_name": row["file_name"],
            "version_no": row["version_no"],
            "version_label": row["version_label"],
            "language": row["language"],
            "priority": row["priority"],
            "priority_label": PRIORITY_LABELS.get(row["priority"], "中"),
            "adopted": bool(row["adopted"]),
            "adopted_at": row["adopted_at"],
            "created_at": row["created_at"],
            "line_count": row["line_count"],
            "total_violations": row["total_violations"],
            "by_severity": json.loads(row["by_severity"] or "{}"),
            "extracted_count": extracted,
            "confirmed_count": confirmed,
        }

    def list_reviews(self, file_path: str | None = None) -> list[dict[str, Any]]:
        with closing(self.connect()) as db:
            if file_path:
                rows = db.execute(
                    "SELECT * FROM reviews WHERE file_path=? ORDER BY created_at DESC, review_no DESC",
                    (file_path,),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT * FROM reviews ORDER BY created_at DESC, review_no DESC"
                ).fetchall()
            return [self._review_row_to_summary(r) for r in rows]

    def get_review(self, review_no: str) -> dict[str, Any] | None:
        with closing(self.connect()) as db:
            row = db.execute("SELECT * FROM reviews WHERE review_no=?", (review_no,)).fetchone()
            if row is None:
                return None
            issue_rows = db.execute(
                "SELECT * FROM review_issues WHERE review_no=? ORDER BY seq", (review_no,)
            ).fetchall()
            todo_rows = {
                r["issue_no"]: r
                for r in db.execute(
                    "SELECT * FROM todo_items WHERE review_no=?", (review_no,)
                ).fetchall()
            }
            issues = []
            for ir in issue_rows:
                todo = todo_rows.get(ir["issue_no"])
                issues.append({
                    "issue_no": ir["issue_no"],
                    "seq": ir["seq"],
                    "rule_id": ir["rule_id"],
                    "rule_name": ir["rule_name"],
                    "severity": ir["severity"],
                    "line": ir["line"],
                    "code_snippet": ir["code_snippet"],
                    "message": ir["message"],
                    "fix_suggestion": ir["fix_suggestion"],
                    "category": ir["category"],
                    "todo_status": todo["status"] if todo else None,
                    "verified_line": todo["verified_line"] if todo else None,
                })
            payload = json.loads(row["result_json"] or "{}")
            summary = self._review_row_to_summary(row)
            summary.update({
                "content": row["content"],
                "issues": issues,
                "violations": payload.get("violations", [
                    {k: i[k] for k in ("issue_no", "seq", "rule_id", "rule_name",
                                       "severity", "line", "code_snippet", "message")}
                    for i in issues
                ]),
                "fix_suggestions": payload.get("fix_suggestions", []),
            })
            adoption = db.execute(
                "SELECT adopted_review_no FROM file_adoptions WHERE file_path=?",
                (row["file_path"],),
            ).fetchone()
            summary["file_adopted_review_no"] = adoption["adopted_review_no"] if adoption else None
            summary["is_file_adopted_version"] = bool(adoption and adoption["adopted_review_no"] == review_no)
            return summary

    def list_files(self) -> list[dict[str, Any]]:
        reviews = self.list_reviews()
        groups: dict[str, dict[str, Any]] = {}
        with closing(self.connect()) as db:
            adoptions = {
                r["file_path"]: r
                for r in db.execute("SELECT * FROM file_adoptions").fetchall()
            }
        for rv in reviews:
            g = groups.setdefault(rv["file_path"], {
                "file_path": rv["file_path"],
                "file_name": rv["file_name"],
                "versions": [],
                "adopted_review_no": None,
                "adopted_version_label": None,
            })
            g["versions"].append({
                "review_no": rv["review_no"],
                "version_no": rv["version_no"],
                "version_label": rv["version_label"],
                "priority": rv["priority"],
                "priority_label": rv["priority_label"],
                "adopted": rv["adopted"],
                "total_violations": rv["total_violations"],
                "created_at": rv["created_at"],
            })
        for path, g in groups.items():
            ad = adoptions.get(path)
            if ad:
                g["adopted_review_no"] = ad["adopted_review_no"]
                g["adopted_version_label"] = ad["adopted_version_label"]
        # 版次按 version_no 升序，便于按原编号复查新旧两版。
        for g in groups.values():
            g["versions"].sort(key=lambda v: v["version_no"])
        return sorted(groups.values(), key=lambda g: g["file_path"])

    # ------------------------------------------------------------------
    # 优先级
    # ------------------------------------------------------------------
    def set_priority(self, review_no: str, priority: int | str) -> dict[str, Any]:
        priority = self._normalize_priority(priority)
        with _LOCK, closing(self.connect()) as db, db:
            row = db.execute("SELECT review_no FROM reviews WHERE review_no=?", (review_no,)).fetchone()
            if row is None:
                raise KeyError(review_no)
            db.execute("UPDATE reviews SET priority=? WHERE review_no=?", (priority, review_no))
            db.execute("UPDATE todo_items SET priority=? WHERE review_no=?", (priority, review_no))
        return self.get_review(review_no)  # type: ignore[return-value]

    # ------------------------------------------------------------------
    # 采纳 + 提取标注（幂等）
    # ------------------------------------------------------------------
    def adopt_review(
        self,
        review_no: str,
        issue_nos: list[str] | None = None,
    ) -> dict[str, Any]:
        """实质采纳某版审查结果：登记文件实际采用版次，并把问题回写待办。"""
        with _LOCK, closing(self.connect()) as db, db:
            review = db.execute("SELECT * FROM reviews WHERE review_no=?", (review_no,)).fetchone()
            if review is None:
                raise KeyError(review_no)
            now = _now()
            db.execute(
                "UPDATE reviews SET adopted=1, adopted_at=? WHERE review_no=?",
                (now, review_no),
            )
            db.execute(
                """INSERT INTO file_adoptions(file_path, adopted_review_no, adopted_version_label, adopted_at)
                   VALUES (?,?,?,?)
                   ON CONFLICT(file_path) DO UPDATE SET
                     adopted_review_no=excluded.adopted_review_no,
                     adopted_version_label=excluded.adopted_version_label,
                     adopted_at=excluded.adopted_at""",
                (review["file_path"], review_no, review["version_label"], now),
            )
            extraction = self._extract_locked(
                db, review_no, issue_nos, idem_key=f"adopt:{review_no}", source="adopt"
            )
        return {
            "ok": True,
            "review": self.get_review(review_no),
            "extraction": extraction,
            "todo": self.list_todo(),
        }

    def extract(
        self,
        review_no: str,
        issue_nos: list[str] | None = None,
        idempotency_key: str | None = None,
        source: str = "manual",
    ) -> dict[str, Any]:
        """把审查问题提取到问题标注待办。

        幂等保证：
        - todo_items.issue_no 为主键，同一原编号永远只有一条待办；
        - 相同 idempotency_key 的重试直接返回首次结果（中断后重试只记一次）；
        - 无键重试按 (review_no, issue_no) upsert，仍不会重复。
        """
        key = (idempotency_key or "").strip() or f"extract:{review_no}:{_now()}:{threading.get_ident()}"
        with _LOCK, closing(self.connect()) as db, db:
            cached = db.execute(
                "SELECT result_json FROM extraction_runs WHERE idem_key=?", (key,)
            ).fetchone()
            if cached is not None:
                result = json.loads(cached["result_json"])
                result["replayed"] = True
                return result
            if db.execute("SELECT 1 FROM reviews WHERE review_no=?", (review_no,)).fetchone() is None:
                raise KeyError(review_no)
            extraction = self._extract_locked(db, review_no, issue_nos, idem_key=key, source=source)
            result = {"ok": True, "idempotency_key": key, **extraction}
            db.execute(
                "INSERT INTO extraction_runs(idem_key, review_no, created_at, result_json) VALUES (?,?,?,?)",
                (key, review_no, _now(), json.dumps(result, ensure_ascii=False)),
            )
            return result

    def _extract_locked(
        self,
        db: sqlite3.Connection,
        review_no: str,
        issue_nos: list[str] | None,
        idem_key: str,
        source: str,
    ) -> dict[str, Any]:
        review = db.execute("SELECT * FROM reviews WHERE review_no=?", (review_no,)).fetchone()
        if review is None:
            raise KeyError(review_no)
        if issue_nos:
            placeholders = ",".join("?" for _ in issue_nos)
            issue_rows = db.execute(
                f"SELECT * FROM review_issues WHERE review_no=? AND issue_no IN ({placeholders}) ORDER BY seq",
                (review_no, *issue_nos),
            ).fetchall()
        else:
            issue_rows = db.execute(
                "SELECT * FROM review_issues WHERE review_no=? ORDER BY seq", (review_no,)
            ).fetchall()

        now = _now()
        created = 0
        existing = 0
        items: list[dict[str, Any]] = []
        for ir in issue_rows:
            old = db.execute(
                "SELECT issue_no FROM todo_items WHERE issue_no=?", (ir["issue_no"],)
            ).fetchone()
            if old is None:
                db.execute(
                    """INSERT INTO todo_items
                       (issue_no, review_no, file_path, version_no, version_label, status,
                        priority, engine_line, verified_line, idem_key, extracted_at, extract_runs)
                       VALUES (?,?,?,?,?, 'pending', ?, ?, NULL, ?, ?, 1)""",
                    (ir["issue_no"], review_no, review["file_path"], review["version_no"],
                     review["version_label"], review["priority"], ir["line"], idem_key, now),
                )
                created += 1
            else:
                existing += 1
                # 重试/重复提取：保持已经标注的状态与核对行号，只刷新版次/优先级关联。
                db.execute(
                    """UPDATE todo_items SET file_path=?, version_no=?, version_label=?,
                       priority=?, engine_line=?, idem_key=? WHERE issue_no=?""",
                    (review["file_path"], review["version_no"], review["version_label"],
                     review["priority"], ir["line"], idem_key, ir["issue_no"]),
                )
            items.append(self._todo_row_to_dict(db, ir["issue_no"]))
        return {
            "review_no": review_no,
            "source": source,
            "created": created,
            "existing": existing,
            "total": len(issue_rows),
            "items": items,
        }

    # ------------------------------------------------------------------
    # 待办：行号核对 + 确认标注
    # ------------------------------------------------------------------
    def verify_line(self, issue_no: str, line: int | None = None) -> dict[str, Any]:
        with _LOCK, closing(self.connect()) as db, db:
            todo = db.execute("SELECT * FROM todo_items WHERE issue_no=?", (issue_no,)).fetchone()
            if todo is None:
                raise KeyError(issue_no)
            review = db.execute(
                "SELECT content, line_count FROM reviews WHERE review_no=?", (todo["review_no"],)
            ).fetchone()
            total_lines = int(review["line_count"]) if review else 0
            if line is None:
                line = int(todo["engine_line"])
            line = int(line)
            if line < 1 or (total_lines and line > total_lines):
                raise ValueError(f"行号 {line} 超出该版次提交内容范围（共 {total_lines} 行）")
            db.execute(
                "UPDATE todo_items SET verified_line=?, status=?, verified_at=? WHERE issue_no=?",
                (line, TODO_VERIFIED, _now(), issue_no),
            )
            return self._todo_row_to_dict(db, issue_no)

    def confirm_mark(self, issue_no: str, marker: str = "标注人员") -> dict[str, Any]:
        """核对确认后把标注写入改进清单；已确认的幂等返回原改进项。"""
        with _LOCK, closing(self.connect()) as db, db:
            todo = db.execute("SELECT * FROM todo_items WHERE issue_no=?", (issue_no,)).fetchone()
            if todo is None:
                raise KeyError(issue_no)
            if todo["status"] == TODO_CONFIRMED and todo["improvement_no"]:
                imp = db.execute(
                    "SELECT * FROM improvements WHERE improvement_no=?", (todo["improvement_no"],)
                ).fetchone()
                return {"ok": True, "todo": self._todo_row_to_dict(db, issue_no),
                        "improvement": dict(imp) if imp else None, "replayed": True}
            if todo["status"] != TODO_VERIFIED:
                raise PermissionError("请先按审查编号和文件版次核对实际行号，再确认标注")
            issue = db.execute(
                "SELECT * FROM review_issues WHERE issue_no=?", (issue_no,)
            ).fetchone()
            improvement_no = self._next_improvement_no(db)
            line = int(todo["verified_line"] or todo["engine_line"])
            now = _now()
            db.execute(
                """INSERT INTO improvements
                   (improvement_no, issue_no, review_no, file_path, version_label, line,
                    rule_id, rule_name, severity, problem, fix_suggestion, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (improvement_no, issue_no, todo["review_no"], todo["file_path"],
                 todo["version_label"], line, issue["rule_id"], issue["rule_name"],
                 issue["severity"], issue["message"], issue["fix_suggestion"], now),
            )
            db.execute(
                "UPDATE todo_items SET status=?, confirmed_at=?, improvement_no=? WHERE issue_no=?",
                (TODO_CONFIRMED, now, improvement_no, issue_no),
            )
            imp = db.execute(
                "SELECT * FROM improvements WHERE improvement_no=?", (improvement_no,)
            ).fetchone()
            return {"ok": True, "todo": self._todo_row_to_dict(db, issue_no), "improvement": dict(imp)}

    # ------------------------------------------------------------------
    # 查询待办 / 改进清单 / 总状态
    # ------------------------------------------------------------------
    def _todo_row_to_dict(self, db: sqlite3.Connection, issue_no: str) -> dict[str, Any]:
        row = db.execute(
            """SELECT t.*, i.rule_id, i.rule_name, i.severity, i.code_snippet,
                      i.message, i.fix_suggestion, i.seq,
                      r.content, r.file_name, r.created_at AS review_created_at
               FROM todo_items t
               JOIN review_issues i ON i.issue_no=t.issue_no
               JOIN reviews r ON r.review_no=t.review_no
               WHERE t.issue_no=?""",
            (issue_no,),
        ).fetchone()
        return self._todo_dict(row)

    def _todo_dict(self, row: sqlite3.Row) -> dict[str, Any]:
        content = row["content"] or ""
        lines = content.splitlines()
        engine_line = int(row["engine_line"])
        verified_line = row["verified_line"]
        adopted = db_adopted(self.connect(), row["file_path"], row["review_no"])
        return {
            "issue_no": row["issue_no"],
            "review_no": row["review_no"],
            "file_path": row["file_path"],
            "file_name": row["file_name"],
            "version_no": row["version_no"],
            "version_label": row["version_label"],
            "priority": row["priority"],
            "priority_label": PRIORITY_LABELS.get(row["priority"], "中"),
            "status": row["status"],
            "seq": row["seq"],
            "rule_id": row["rule_id"],
            "rule_name": row["rule_name"],
            "severity": row["severity"],
            "line": engine_line,
            "engine_line": engine_line,
            "verified_line": verified_line,
            "engine_line_text": lines[engine_line - 1] if 1 <= engine_line <= len(lines) else "",
            "verified_line_text": (
                lines[int(verified_line) - 1]
                if verified_line and 1 <= int(verified_line) <= len(lines)
                else (lines[engine_line - 1] if 1 <= engine_line <= len(lines) else "")
            ),
            "code_snippet": row["code_snippet"],
            "message": row["message"],
            "fix_suggestion": row["fix_suggestion"],
            "idem_key": row["idem_key"],
            "extract_runs": row["extract_runs"],
            "extracted_at": row["extracted_at"],
            "verified_at": row["verified_at"],
            "confirmed_at": row["confirmed_at"],
            "improvement_no": row["improvement_no"],
            "adopted_version": adopted,
            "review_created_at": row["review_created_at"],
        }

    def list_todo(self, file_path: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
        sql = """
            SELECT t.*, i.rule_id, i.rule_name, i.severity, i.code_snippet,
                   i.message, i.fix_suggestion, i.seq,
                   r.content, r.file_name, r.created_at AS review_created_at
            FROM todo_items t
            JOIN review_issues i ON i.issue_no=t.issue_no
            JOIN reviews r ON r.review_no=t.review_no
            WHERE 1=1
        """
        params: list[Any] = []
        if file_path:
            sql += " AND t.file_path=?"
            params.append(file_path)
        if status:
            sql += " AND t.status=?"
            params.append(status)
        with closing(self.connect()) as db:
            rows = db.execute(sql, params).fetchall()
            items = [self._todo_dict(r) for r in rows]
        items.sort(key=self._todo_sort_key)
        return items

    @staticmethod
    def _todo_sort_key(item: dict[str, Any]) -> tuple:
        # 已确认项沉底；待核对与已核对（流程中）保持队列位置，
        # 这样标注人员在同一张卡片上完成「核对行号 → 确认标注」时卡片不会跳走。
        status_rank = 1 if item["status"] == TODO_CONFIRMED else 0
        # 排序主序：未完成/流程中优先；优先级（高在前）；该文件实际采用版次优先；
        # 审查提交时间早的版次在前；版次号；问题原编号顺序。
        return (
            status_rank,
            PRIORITY_RANK.get(int(item["priority"]), 2),
            0 if item.get("adopted_version") else 1,
            item.get("review_created_at", ""),
            int(item["version_no"]),
            int(item["seq"]),
        )

    def next_todo(self, file_path: str | None = None) -> dict[str, Any] | None:
        items = [i for i in self.list_todo(file_path=file_path) if i["status"] != TODO_CONFIRMED]
        return items[0] if items else None

    def list_improvements(self) -> list[dict[str, Any]]:
        with closing(self.connect()) as db:
            rows = db.execute("SELECT * FROM improvements ORDER BY created_at DESC, improvement_no DESC").fetchall()
            return [dict(r) for r in rows]

    def state(self) -> dict[str, Any]:
        return {
            "reviews": self.list_reviews(),
            "todo": self.list_todo(),
            "improvements": self.list_improvements(),
            "files": self.list_files(),
            "next_todo": self.next_todo(),
        }


def db_count(db: sqlite3.Connection, table: str, where: str, params: tuple) -> int:
    return int(db.execute(f"SELECT COUNT(*) AS c FROM {table} WHERE {where}", params).fetchone()["c"])


def db_adopted(db: sqlite3.Connection, file_path: str, review_no: str) -> bool:
    row = db.execute(
        "SELECT adopted_review_no FROM file_adoptions WHERE file_path=?", (file_path,)
    ).fetchone()
    return bool(row and row["adopted_review_no"] == review_no)


desk_store = ReviewDeskStore()
