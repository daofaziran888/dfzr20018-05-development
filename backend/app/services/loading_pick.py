"""装车拣货单领域服务：仓管按发运批次+垛位领取拣货，交接进度由交接箱实时汇总。

关键规则：
- 只能从已确认的发运批次领取，且该垛位必须已有分配的交接箱；
- 同一发运批次+垛位只允许一张进行中的拣货单，计划箱数须等于垛位已分配箱数；
- 领取时把该垛位未领取的交接箱绑定到拣货单（关联发运批次和垛位）；
- 完成交接前，该拣货单名下所有箱子必须已交付离库。
"""
from __future__ import annotations

import re
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

ACTIVE_STATUSES = ("拣货中", "待交接")


def _next_pick_no() -> str:
    """按现有拣货单号递增生成 PICK-YYYY-NNN。"""
    best = 0
    for row in store.rows("loading_pick"):
        match = re.fullmatch(r"PICK-(\d+)-(\d+)", str(row.get("登记编号", "")))
        if match:
            best = max(best, int(match.group(2)))
    return f"PICK-2026-{best + 1:03d}"


class LoadingPickService(BaseModuleService):
    MODULE = "loading_pick"
    ENTITY = "装车拣货单"
    OPERATION_TERM = "领取拣货"
    LIST_FIELDS = ["关联发运批次", "垛位", "计划箱数", "承运车辆", "司机",
                   "登记编号", "负责人", "生效版本", "备注说明"]
    REQUIRED_FIELDS = ["关联发运批次", "垛位", "计划箱数"]
    STATUS_ORDER = ["拣货中", "待交接", "已完成", "已撤回"]
    ACTION_RULES = {"开始交接": "待交接", "完成交接": "已完成", "撤回拣货单": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回拣货单"]
    ACTION_HOLD = None

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        # 领取拣货要同时写拣货单和交接箱两个模块，包在一个事务里。
        with store.edit_many([self.MODULE, "loading_box"]):
            return self._create_entry(values)

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        values = dict(values)
        if not str(values.get("登记编号") or "").strip():
            values["登记编号"] = _next_pick_no()
        entry, errors = super()._create_entry(values)
        if entry is None:
            return entry, errors
        claimed = 0
        for box in store.rows("loading_box"):
            if (box.get("关联发运批次") == entry["关联发运批次"]
                    and box.get("垛位") == entry["垛位"]
                    and not box.get("关联拣货单")):
                box["关联拣货单"] = entry["登记编号"]
                box.setdefault("留痕", []).append({
                    "时间": _now(),
                    "事件": "领取拣货",
                    "说明": f"仓管凭拣货单 {entry['登记编号']} 领取，关联发运批次 {entry['关联发运批次']} 垛位 {entry['垛位']}",
                })
                claimed += 1
        entry["备注说明"] = (entry.get("备注说明") or "") + f"（领取时绑定{claimed}箱）"
        return entry, []

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        with store.edit_many([self.MODULE, "loading_box"]):
            return self._run_action(entry_id, action)

    def _run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry, message = super()._run_action(entry_id, action)
        if entry is None:
            return entry, message
        entry["pending"] = entry["status"] not in ("已完成", "已撤回")
        if action == "撤回拣货单":
            for box in store.rows("loading_box"):
                if box.get("关联拣货单") == entry.get("登记编号"):
                    box["关联拣货单"] = ""
                    box.setdefault("留痕", []).append({
                        "时间": _now(),
                        "事件": "拣货单撤回",
                        "说明": f"拣货单 {entry['登记编号']} 已撤回，箱子退回待领取",
                    })
        return entry, message

    def _validate_entry(self, values: dict[str, Any]) -> list[str]:
        errors = []
        batch = str(values.get("关联发运批次") or "").strip()
        stack = str(values.get("垛位") or "").strip()
        shipment = store.find_by_field("shipment", "登记编号", batch)
        if shipment is None:
            errors.append(f"发运批次 {batch} 不存在")
            return errors
        if shipment.get("status") != "已确认":
            errors.append(f"发运批次 {batch} 状态为 {shipment.get('status')}，需先确认发运单")
        boxes = [box for box in store.rows("loading_box")
                 if box.get("关联发运批次") == batch and box.get("垛位") == stack]
        if not boxes:
            errors.append(f"发运批次 {batch} 在垛位 {stack} 没有已分配的交接箱")
            return errors
        plan_raw = str(values.get("计划箱数") or "").strip()
        try:
            plan = int(plan_raw)
        except ValueError:
            errors.append(f"计划箱数 {plan_raw} 须为数字")
            return errors
        if plan != len(boxes):
            errors.append(f"计划箱数须等于垛位已分配箱数 {len(boxes)}，不能用合并箱数代替该垛位")
        busy = [row for row in store.rows("loading_pick")
                if row.get("关联发运批次") == batch and row.get("垛位") == stack
                and row.get("status") in ACTIVE_STATUSES]
        if busy:
            errors.append(f"垛位 {stack} 已有进行中的拣货单 {busy[0].get('登记编号')}")
        return errors

    def _validate_action(self, entry: dict[str, Any], action: str) -> str | None:
        status = entry.get("status")
        if action == "开始交接" and status != "拣货中":
            return f"拣货单当前状态为 {status}，不能开始交接"
        if action == "完成交接":
            if status != "待交接":
                return f"拣货单当前状态为 {status}，需先开始交接"
            boxes = [box for box in store.rows("loading_box")
                     if box.get("关联拣货单") == entry.get("登记编号")]
            undelivered = [box for box in boxes if box.get("status") != "已交付"]
            if undelivered:
                detail = "、".join(
                    f"{box.get('箱号')}({box.get('status')})" for box in undelivered)
                return (f"垛位 {entry.get('垛位')} 尚有 {len(undelivered)} 箱未完成交接："
                        f"{detail}，不能完成交接")
        if action == "撤回拣货单":
            delivered = [box for box in store.rows("loading_box")
                         if box.get("关联拣货单") == entry.get("登记编号")
                         and box.get("status") == "已交付"]
            if delivered:
                return f"已有 {len(delivered)} 箱完成交接离库，不能撤回拣货单"
        return None


def _now() -> str:
    from datetime import datetime
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
