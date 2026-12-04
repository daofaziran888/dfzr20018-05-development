"""装车交接领域操作：看板汇总、车队预扫、凭回执签领、标签更正与回执核验。

核心约束：
- 看板按 发运批次 × 垛位 逐行展示，不用箱数相加隐藏待交接的垛位；
- 预扫与实际交付分别留痕，预扫回执不等于已交付；
- 标签更正后，未交付箱的预扫回执转待复核，须仓管重新核对才能兑现；
- 扫到另一发运批次/垛位的箱子不得占用本车箱数；
- 已交付离库的成功交接保留全部留痕，仍可查询。
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from app.store import store

BOX_STATUS = ("在库待交接", "已预扫", "待复核", "已交付")


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _trace(box: dict[str, Any], event: str, detail: str) -> None:
    box.setdefault("留痕", []).append({"时间": _now(), "事件": event, "说明": detail})


def _find_box(box_no: str) -> dict[str, Any] | None:
    return store.find_by_field("loading_box", "箱号", box_no)


def _next_receipt_no() -> str:
    best = 0
    for box in store.rows("loading_box"):
        for key in ("预扫回执号", "交付回执号"):
            match = re.fullmatch(r"RCPT-(\d+)-(\d+)", str(box.get(key) or ""))
            if match:
                best = max(best, int(match.group(2)))
    return f"RCPT-2026-{best + 1:04d}"


def box_view(box: dict[str, Any]) -> dict[str, Any]:
    """交接箱的对外视图：预扫与交付两套留痕分开返回。"""
    return {
        "箱号": box.get("箱号", ""),
        "关联发运批次": box.get("关联发运批次", ""),
        "垛位": box.get("垛位", ""),
        "关联拣货单": box.get("关联拣货单", ""),
        "当前标签版本": box.get("当前标签版本", ""),
        "预扫回执号": box.get("预扫回执号", ""),
        "预扫时间": box.get("预扫时间", ""),
        "预扫标签版本": box.get("预扫标签版本", ""),
        "交付时间": box.get("交付时间", ""),
        "签收人": box.get("签收人", ""),
        "交付回执号": box.get("交付回执号", ""),
        "status": box.get("status", ""),
        "留痕": list(box.get("留痕", [])),
    }


def _receipt_view(box: dict[str, Any]) -> dict[str, Any]:
    return {
        "回执号": box.get("预扫回执号", ""),
        "箱号": box.get("箱号", ""),
        "关联发运批次": box.get("关联发运批次", ""),
        "垛位": box.get("垛位", ""),
        "关联拣货单": box.get("关联拣货单", ""),
        "预扫时间": box.get("预扫时间", ""),
        "预扫标签版本": box.get("预扫标签版本", ""),
        "当前标签版本": box.get("当前标签版本", ""),
        "交付时间": box.get("交付时间", ""),
        "签收人": box.get("签收人", ""),
        "状态": box.get("status", ""),
    }


def board() -> list[dict[str, Any]]:
    """装车准备看板：一行一个 发运批次×垛位，分别列出，绝不跨垛位合并箱数。"""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for box in store.rows("loading_box"):
        key = (str(box.get("关联发运批次", "")), str(box.get("垛位", "")))
        groups.setdefault(key, []).append(box)
    shipments = {row.get("登记编号"): row for row in store.rows("shipment")}
    picks = [row for row in store.rows("loading_pick") if row.get("status") != "已撤回"]
    rows = []
    for (batch, stack), members in sorted(groups.items()):
        ship = shipments.get(batch, {})
        order = next((row for row in picks
                      if row.get("关联发运批次") == batch and row.get("垛位") == stack), None)
        counts = {status: 0 for status in BOX_STATUS}
        for box in members:
            counts[str(box.get("status"))] = counts.get(str(box.get("status")), 0) + 1
        rows.append({
            "发运批次": batch,
            "垛位": stack,
            "承运单位": ship.get("承运单位", ""),
            "发运日期": ship.get("发运日期", ""),
            "收货地址": ship.get("收货地址", ""),
            "发运单状态": ship.get("status", ""),
            "拣货单号": order.get("登记编号", "") if order else "",
            "拣货单状态": order.get("status", "") if order else "待领取",
            "计划箱数": len(members),
            "待交接": counts["在库待交接"],
            "已预扫": counts["已预扫"],
            "待复核": counts["待复核"],
            "已交付": counts["已交付"],
            "boxes": [box_view(box) for box in sorted(members, key=lambda item: str(item.get("箱号")))],
        })
    return rows


def list_boxes(filters: dict[str, str]) -> list[dict[str, Any]]:
    """交接箱查询：已离开库位的成功交接（已交付）同样可查。"""
    boxes = store.rows("loading_box")
    result = []
    for box in boxes:
        if filters.get("发运批次") and filters["发运批次"] not in str(box.get("关联发运批次", "")):
            continue
        if filters.get("垛位") and filters["垛位"] not in str(box.get("垛位", "")):
            continue
        if filters.get("箱号") and filters["箱号"] not in str(box.get("箱号", "")):
            continue
        if filters.get("状态") and str(box.get("status")) != filters["状态"]:
            continue
        result.append(box_view(box))
    return result


def prescan(box_no: str, pick_no: str, operator: str) -> tuple[dict[str, Any] | None, str]:
    """车队预扫：只登记预扫回执，不代表实际交付；外单箱子不得占用本车箱数。"""
    box_no = box_no.strip()
    pick_no = pick_no.strip()
    with store.edit_many(["loading_box"]):
        box = _find_box(box_no)
        if box is None:
            return None, f"箱号 {box_no} 不存在"
        order = store.find_by_field("loading_pick", "登记编号", pick_no)
        if order is None:
            return None, f"装车拣货单 {pick_no} 不存在"
        if order.get("status") not in ("拣货中", "待交接"):
            return None, f"装车拣货单 {pick_no} 状态为 {order.get('status')}，不能预扫"
        if box.get("关联发运批次") != order.get("关联发运批次"):
            return None, (f"箱 {box_no} 属于发运批次 {box.get('关联发运批次')}，"
                          f"与本车拣货单 {pick_no}（{order.get('关联发运批次')}）不符，不得占用本车箱数")
        if box.get("垛位") != order.get("垛位"):
            return None, (f"箱 {box_no} 在垛位 {box.get('垛位')}，"
                          f"不属于拣货单 {pick_no} 的垛位 {order.get('垛位')}")
        if box.get("关联拣货单") != pick_no:
            return None, f"箱 {box_no} 尚未被拣货单 {pick_no} 领取，不能预扫"
        status = box.get("status")
        if status == "已交付":
            return None, f"箱 {box_no} 已于 {box.get('交付时间')} 完成交接离库，不能重复预扫"
        if status == "待复核":
            return None, f"箱 {box_no} 标签已更正，须请仓管重新核对后再办理"
        if status == "已预扫":
            return _receipt_view(box), f"箱 {box_no} 重复预扫，返回原回执 {box.get('预扫回执号')}"
        box["预扫回执号"] = _next_receipt_no()
        box["预扫时间"] = _now()
        box["预扫标签版本"] = box.get("当前标签版本", "")
        box["预扫人"] = operator
        box["status"] = "已预扫"
        _trace(box, "车队预扫",
               f"{operator} 凭拣货单 {pick_no} 预扫，回执 {box['预扫回执号']}，标签版本 {box['预扫标签版本']}（预扫不等于交付）")
        return _receipt_view(box), f"预扫成功，回执 {box['预扫回执号']}（预扫不等于实际交付）"


def deliver(box_no: str, receipt_no: str, signer: str, pick_no: str = "") -> tuple[dict[str, Any] | None, str]:
    """凭回执签领：预扫回执须与箱的预扫留痕一致，且标签版本未被更正。"""
    box_no = box_no.strip()
    receipt_no = receipt_no.strip()
    with store.edit_many(["loading_box"]):
        box = _find_box(box_no)
        if box is None:
            return None, f"箱号 {box_no} 不存在"
        if pick_no and box.get("关联拣货单") != pick_no.strip():
            return None, f"箱 {box_no} 不属于拣货单 {pick_no}，不得计入本车箱数"
        status = box.get("status")
        if status == "已交付":
            if box.get("交付回执号") == receipt_no:
                return _receipt_view(box), f"箱 {box_no} 此前已完成交接，返回原交付留痕"
            return None, f"箱 {box_no} 已于 {box.get('交付时间')} 完成交接，不能重复交付"
        if status == "在库待交接":
            return None, f"箱 {box_no} 尚未预扫，预扫与实际交付须分别留痕，请先预扫"
        if status == "待复核":
            return None, f"箱 {box_no} 标签已更正，预扫回执不能兑现，须请仓管重新核对"
        if not receipt_no or receipt_no != box.get("预扫回执号"):
            return None, f"回执号与箱 {box_no} 的预扫留痕不符，不能签领"
        if box.get("预扫标签版本") != box.get("当前标签版本"):
            box["status"] = "待复核"
            _trace(box, "交付拦截",
                   f"预扫标签版本 {box.get('预扫标签版本')} 与当前标签版本 {box.get('当前标签版本')} 不符，转待复核")
            return None, f"箱 {box_no} 标签已更正，预扫回执不能兑现，须请仓管重新核对"
        box["status"] = "已交付"
        box["pending"] = False
        box["交付时间"] = _now()
        box["签收人"] = signer
        box["交付回执号"] = receipt_no
        _trace(box, "确认交付",
               f"凭回执 {receipt_no} 签领，签收人 {signer}，发运批次 {box.get('关联发运批次')} 垛位 {box.get('垛位')}，箱已离库")
        return _receipt_view(box), f"箱 {box_no} 交付完成，已离开库位"


def recheck(box_no: str, keeper: str) -> tuple[dict[str, Any] | None, str]:
    """仓管重新核对：确认更正后的标签仍对应原计划交接，原预扫回执恢复可兑现。"""
    box_no = box_no.strip()
    with store.edit_many(["loading_box"]):
        box = _find_box(box_no)
        if box is None:
            return None, f"箱号 {box_no} 不存在"
        if box.get("status") != "待复核":
            return None, f"箱 {box_no} 状态为 {box.get('status')}，无需重新核对"
        old_version = box.get("预扫标签版本")
        box["预扫标签版本"] = box.get("当前标签版本", "")
        box["status"] = "已预扫"
        _trace(box, "仓管重新核对",
               f"{keeper} 核对更正后标签 {box.get('当前标签版本')}（原预扫 {old_version}），"
               f"原回执 {box.get('预扫回执号')} 恢复可兑现")
        return _receipt_view(box), (f"箱 {box_no} 重新核对完成，"
                                    f"原回执 {box.get('预扫回执号')} 可按更正后标签兑现")


def correct_label(batch: str, stack: str, new_version: str, operator: str, reason: str) -> tuple[dict[str, Any] | None, str]:
    """仓管更正标签：在库未交付箱换版本，已预扫箱转待复核；已离库交接保持原留痕。"""
    batch = batch.strip()
    stack = stack.strip()
    new_version = new_version.strip()
    if not new_version:
        return None, "新标签版本不能为空"
    with store.edit_many(["loading_box"]):
        boxes = [box for box in store.rows("loading_box")
                 if box.get("关联发运批次") == batch and box.get("垛位") == stack]
        if not boxes:
            return None, f"发运批次 {batch} 垛位 {stack} 没有已分配的交接箱"
        changed, held, skipped = 0, 0, 0
        for box in boxes:
            if box.get("status") == "已交付":
                skipped += 1
                continue
            old_version = box.get("当前标签版本", "")
            if old_version == new_version:
                continue
            box["当前标签版本"] = new_version
            if box.get("status") == "已预扫":
                box["status"] = "待复核"
                held += 1
            _trace(box, "标签更正",
                   f"{operator} 将标签 {old_version} 更正为 {new_version}（{reason or '未填写原因'}），"
                   f"更正前已预扫的回执须重新核对")
            changed += 1
        if not changed:
            return None, f"垛位 {stack} 在库箱标签已均为 {new_version}，无需更正"
        return {"更正箱数": changed, "转待复核箱数": held, "已离库跳过": skipped}, \
            f"已更正 {changed} 箱标签，{held} 箱转待复核，{skipped} 箱已离库保持原留痕"


def receipt_status(receipt_no: str) -> tuple[dict[str, Any] | None, str]:
    """回执核验：司机恢复后凭预扫回执查询标签是否仍可兑现为原计划交接。"""
    receipt_no = receipt_no.strip()
    box = next((row for row in store.rows("loading_box")
                if row.get("预扫回执号") == receipt_no or row.get("交付回执号") == receipt_no), None)
    if box is None:
        return None, f"回执 {receipt_no} 不存在"
    view = _receipt_view(box)
    status = box.get("status")
    if status == "已交付":
        verdict = "已完成交接"
        advice = f"该箱已于 {box.get('交付时间')} 由 {box.get('签收人')} 签领离库，交接留痕可查"
    elif status == "待复核" or box.get("预扫标签版本") != box.get("当前标签版本"):
        verdict = "须请仓管重新核对"
        advice = (f"预扫标签版本 {box.get('预扫标签版本')} 与当前标签版本 {box.get('当前标签版本')} 不一致，"
                  f"原回执暂不能兑现，不能凭已更正的标签直接装车")
    elif status == "已预扫":
        verdict = "可按原计划交接"
        advice = "标签与预扫留痕一致，可凭回执办理签领"
    else:
        verdict = "回执状态异常"
        advice = "该回执对应的箱不在预扫流程中，请仓管核查"
    return {**view, "判定": verdict, "处理建议": advice}, verdict
