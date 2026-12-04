"""装车准备接口：看板按垛位分行，预扫/签领/标签更正/回执核验各有留痕。

注意：本路由必须先于通用资源路由注册，否则 /api/loading/board 会被
/api/{module}/{entry_id} 抢占并因 entry_id 非数字而 422。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.schemas import ActionResult
from app.services import loading_ops

router = APIRouter(prefix="/api/loading", tags=["装车准备"])


class PrescanPayload(BaseModel):
    箱号: str
    拣货单号: str
    操作人: str = "车队"


class DeliverPayload(BaseModel):
    箱号: str
    回执号: str
    签收人: str
    拣货单号: str = ""


class RecheckPayload(BaseModel):
    箱号: str
    仓管人: str


class LabelCorrectPayload(BaseModel):
    发运批次: str
    垛位: str
    新标签版本: str
    操作人: str
    原因: str = ""


@router.get("/board")
def loading_board() -> dict[str, Any]:
    """装车准备看板：一行一个 发运批次×垛位，分别列出各垛位的待交接箱。"""
    return {"rows": loading_ops.board()}


@router.get("/boxes")
def loading_boxes(
    发运批次: str | None = Query(default=None),
    垛位: str | None = Query(default=None),
    箱号: str | None = Query(default=None),
    状态: str | None = Query(default=None),
) -> dict[str, Any]:
    """交接箱查询：含已交付离库的成功交接留痕。"""
    filters = {key: value for key, value in {
        "发运批次": 发运批次, "垛位": 垛位, "箱号": 箱号, "状态": 状态,
    }.items() if value}
    items = loading_ops.list_boxes(filters)
    return {"items": items, "total": len(items)}


@router.get("/receipts/{receipt_no}")
def receipt_check(receipt_no: str) -> dict[str, Any]:
    """回执核验：司机恢复后查询预扫回执是否仍可兑现为原计划交接。"""
    payload, verdict = loading_ops.receipt_status(receipt_no)
    if payload is None:
        raise HTTPException(status_code=404, detail=verdict)
    return payload


@router.post("/prescan", response_model=ActionResult)
def prescan_box(payload: PrescanPayload) -> ActionResult:
    """车队预扫：生成可办理回执；预扫不等于实际交付。"""
    entry, message = loading_ops.prescan(payload.箱号, payload.拣货单号, payload.操作人)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/deliver", response_model=ActionResult)
def deliver_box(payload: DeliverPayload) -> ActionResult:
    """凭回执签领：记录实际垛位和箱号，标签已更正的回执不能兑现。"""
    entry, message = loading_ops.deliver(payload.箱号, payload.回执号, payload.签收人, payload.拣货单号)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/recheck", response_model=ActionResult)
def recheck_box(payload: RecheckPayload) -> ActionResult:
    """仓管重新核对：确认更正后的标签仍对应原计划交接。"""
    entry, message = loading_ops.recheck(payload.箱号, payload.仓管人)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/label-corrections", response_model=ActionResult)
def correct_label(payload: LabelCorrectPayload) -> ActionResult:
    """仓管更正标签：在库未交付箱换版本，已预扫箱转待复核。"""
    entry, message = loading_ops.correct_label(
        payload.发运批次, payload.垛位, payload.新标签版本, payload.操作人, payload.原因)
    return ActionResult(ok=entry is not None, message=message, entry=entry)
