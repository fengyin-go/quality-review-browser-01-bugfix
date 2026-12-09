"""审查台与 18 个通用业务模块的编号对齐同步。

审查台的 review_no / issue_no / improvement_no 是主编号；
这里把关键记录幂等镜像到通用模块（cr_review_log / issue_mark / fix_suggest），
使「审查结果列表」「问题标注」「修复建议」各处的原编号保持一致。
所有镜像失败都不应影响审查台主流程。
"""
from __future__ import annotations

from typing import Any

from app.store import store

SEVERITY_IMPACT = {
    "阻断": "阻断上线，必须立即修复",
    "严重": "可能导致线上故障，影响服务可用性",
    "警告": "降低代码可维护性，可能引入技术债务",
    "建议": "代码风格改进，不影响功能但影响可读性",
}


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(r.get("id", 0)) for r in rows), default=0) + 1


def mirror_review(review: dict[str, Any]) -> None:
    """把一次审查提交镜像到「审查记录」模块，审查编号即原编号。"""
    try:
        with store.edit("cr_review_log"):
            rows = store.rows("cr_review_log")
            if any(str(r.get("审查编号")) == review["review_no"] for r in rows):
                return
            rows.append({
                "id": _next_id(rows),
                "status": "已确认",
                "pending": False,
                "abnormal": False,
                "审查编号": review["review_no"],
                "审查人员": "生产审查台",
                "审查日期": str(review.get("created_at", ""))[:10],
                "登记编号": review["review_no"],
                "负责人": "AI 审查引擎",
                "生效版本": review.get("version_label", ""),
                "附注": (
                    f"{review.get('file_path')} {review.get('version_label')}；"
                    f"发现 {review.get('total_violations', 0)} 个问题，"
                    f"实际行号按提交内容保存"
                ),
            })
    except Exception:
        # 镜像仅为跨模块编号对照，不能阻断审查主链路。
        pass


def mirror_issue_mark(todo: dict[str, Any]) -> None:
    """把待办问题镜像到「问题标注」模块，登记编号=问题原编号。"""
    try:
        with store.edit("issue_mark"):
            rows = store.rows("issue_mark")
            existing = next(
                (r for r in rows if str(r.get("登记编号")) == todo["issue_no"]), None
            )
            status_map = {
                "pending": "草稿",
                "line_verified": "待确认",
                "confirmed": "已确认",
            }
            line = todo.get("verified_line") or todo.get("engine_line") or todo.get("line")
            if existing is None:
                rows.append({
                    "id": _next_id(rows),
                    "status": status_map.get(todo.get("status"), "草稿"),
                    "pending": todo.get("status") != "confirmed",
                    "abnormal": False,
                    "文件路径": todo.get("file_path", ""),
                    "行号范围": str(line),
                    "问题类型": todo.get("rule_name", "代码规范问题"),
                    "登记编号": todo["issue_no"],
                    "负责人": "标注人员",
                    "生效版本": todo.get("version_label", ""),
                    "附注": (
                        f"审查编号 {todo.get('review_no')}；"
                        f"规则 {todo.get('rule_id')}；"
                        f"原编号 {todo['issue_no']}；{todo.get('message', '')}"
                    ),
                })
            else:
                existing["文件路径"] = todo.get("file_path", existing.get("文件路径"))
                existing["行号范围"] = str(line)
                existing["问题类型"] = todo.get("rule_name", existing.get("问题类型"))
                existing["生效版本"] = todo.get("version_label", existing.get("生效版本"))
                existing["status"] = status_map.get(todo.get("status"), existing.get("status", "草稿"))
                existing["pending"] = todo.get("status") != "confirmed"
                existing["附注"] = (
                    f"审查编号 {todo.get('review_no')}；"
                    f"规则 {todo.get('rule_id')}；"
                    f"原编号 {todo['issue_no']}；{todo.get('message', '')}"
                )
    except Exception:
        pass


def mirror_improvement(improvement: dict[str, Any]) -> None:
    """确认标注后把改进项镜像到「修复建议」模块，问题编号保持原编号。"""
    try:
        with store.edit("fix_suggest"):
            rows = store.rows("fix_suggest")
            if any(str(r.get("问题编号")) == improvement["issue_no"] for r in rows):
                return
            rows.append({
                "id": _next_id(rows),
                "status": "已确认",
                "pending": False,
                "abnormal": False,
                "问题编号": improvement["issue_no"],
                "修复方案": improvement.get("fix_suggestion", ""),
                "预计影响": SEVERITY_IMPACT.get(improvement.get("severity", ""), "按规范修复"),
                "登记编号": improvement.get("improvement_no", ""),
                "负责人": "标注人员",
                "生效版本": improvement.get("version_label", ""),
                "附注": (
                    f"来源审查 {improvement.get('review_no')}；"
                    f"{improvement.get('file_path')} 第 {improvement.get('line')} 行；"
                    f"改进清单编号 {improvement.get('improvement_no')}"
                ),
            })
    except Exception:
        pass
