"""生产审查台接口：提交审查（带编号/版次）、审查记录复查、采纳回写、
标注待办提取（幂等重试）、行号核对确认、改进清单与优先级排序。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.desk_sync import mirror_improvement, mirror_issue_mark, mirror_review
from app.review_desk import desk_store

desk_router = APIRouter(prefix="/api/review-desk", tags=["生产审查台"])


class SubmitDeskRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=100000)
    file_path: str = Field(default="review.py")
    language: str = Field(default="python")
    version_label: str | None = Field(default=None, description="文件版次标签，留空按文件自动 v1/v2")
    priority: int | None = Field(default=None, ge=1, le=3, description="优先级：1 高 / 2 中 / 3 低")
    client_submit_id: str | None = Field(default=None, description="前端每次提交生成的幂等 ID")


class PriorityRequest(BaseModel):
    priority: int = Field(..., ge=1, le=3)


class AdoptRequest(BaseModel):
    issue_nos: list[str] | None = None


class ExtractRequest(BaseModel):
    review_no: str
    issue_nos: list[str] | None = None
    idempotency_key: str | None = None
    source: str = "manual"


class VerifyLineRequest(BaseModel):
    line: int | None = Field(default=None, ge=1)


def _not_found(review_no: str) -> HTTPException:
    return HTTPException(status_code=404, detail=f"审查编号 {review_no} 不存在")


@desk_router.post("/submit")
def submit_desk(req: SubmitDeskRequest) -> dict[str, Any]:
    record = desk_store.submit(
        code=req.code,
        file_path=req.file_path,
        language=req.language,
        version_label=req.version_label,
        priority=req.priority,
        client_submit_id=req.client_submit_id,
    )
    mirror_review(record)
    return record


@desk_router.get("/state")
def desk_state() -> dict[str, Any]:
    return desk_store.state()


@desk_router.get("/reviews")
def list_reviews(file: str | None = None) -> dict[str, Any]:
    return {"items": desk_store.list_reviews(file_path=file), "total": len(desk_store.list_reviews(file_path=file))}


@desk_router.get("/reviews/{review_no}")
def get_review(review_no: str) -> dict[str, Any]:
    record = desk_store.get_review(review_no)
    if record is None:
        raise _not_found(review_no)
    return record


@desk_router.post("/reviews/{review_no}/priority")
def update_priority(review_no: str, req: PriorityRequest) -> dict[str, Any]:
    try:
        record = desk_store.set_priority(review_no, req.priority)
    except KeyError:
        raise _not_found(review_no)
    return {"ok": True, "review": record}


@desk_router.post("/reviews/{review_no}/adopt")
def adopt_review(review_no: str, req: AdoptRequest) -> dict[str, Any]:
    try:
        result = desk_store.adopt_review(review_no, req.issue_nos)
    except KeyError:
        raise _not_found(review_no)
    mirror_review(result["review"])
    for item in result["extraction"]["items"]:
        mirror_issue_mark(item)
    return result


@desk_router.post("/extract")
def extract(req: ExtractRequest) -> dict[str, Any]:
    try:
        result = desk_store.extract(
            req.review_no,
            issue_nos=req.issue_nos,
            idempotency_key=req.idempotency_key,
            source=req.source,
        )
    except KeyError:
        raise _not_found(req.review_no)
    for item in result.get("items", []):
        mirror_issue_mark(item)
    return result


@desk_router.get("/todo")
def list_todo(file: str | None = None, status: str | None = None) -> dict[str, Any]:
    items = desk_store.list_todo(file_path=file, status=status)
    return {"items": items, "total": len(items), "next": desk_store.next_todo(file_path=file)}


@desk_router.post("/todo/{issue_no}/verify-line")
def verify_line(issue_no: str, req: VerifyLineRequest) -> dict[str, Any]:
    try:
        item = desk_store.verify_line(issue_no, req.line)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"待办问题 {issue_no} 不存在")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    mirror_issue_mark(item)
    return {"ok": True, "item": item}


@desk_router.post("/todo/{issue_no}/confirm")
def confirm_mark(issue_no: str) -> dict[str, Any]:
    try:
        result = desk_store.confirm_mark(issue_no)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"待办问题 {issue_no} 不存在")
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    mirror_issue_mark(result["todo"])
    if result.get("improvement"):
        mirror_improvement(result["improvement"])
    return {"ok": True, **result}


@desk_router.get("/improvements")
def list_improvements() -> dict[str, Any]:
    items = desk_store.list_improvements()
    return {"items": items, "total": len(items)}


@desk_router.get("/files")
def list_files() -> dict[str, Any]:
    items = desk_store.list_files()
    return {"items": items, "total": len(items)}
