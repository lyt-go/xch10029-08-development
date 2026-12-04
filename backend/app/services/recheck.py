"""现场复查交割共享逻辑。

值班交班、现场检查领办和复查结果确认都围绕“检查编号”这一个键：
- 值班记录通过「关联检查编号」指向一份检查；
- 现场复查交割单同样通过「检查编号」指向该检查；
- 两笔在途办理（回包途中的现场结果、接班确认）都记在复查办理流水里。

资格只看四件事：交割单是否已签收、操作账号是否为接班办理人（或明确留给原办理人）、
班组是否为接班班组、值班区域是否覆盖该检查的复查区域。复查结果只能有效确认一次；
确认之后其他在途办理一律作废，补交结果也不能冒作接班人在交班前已完成。
"""
from __future__ import annotations

from datetime import datetime
import re
from typing import Any

from app.store import store

SHEET_MODULE = "recheck_sheet"
ATTEMPT_MODULE = "recheck_attempt"
INSPECT_MODULE = "site_inspect"
DUTY_MODULE = "duty_schedule"

SHEET_STATUS = ("待签收", "待领办", "已领办", "已确认", "已退回")
IN_FLIGHT = ("在途", "回包途中")

SIGN_ACTIONS = ("签收交班", "交班签收")
CLAIM_ACTIONS = ("确认领办", "接收交割单", "领取复查", "领办复查")
RESULT_ACTIONS = ("确认复查结果", "复查确认", "确认结果")
RETURN_ACTIONS = ("退回交割", "退回复查")
ISSUE_ACTIONS = ("签发复查交割", "签发交割单")

ALL_ACTIONS = (*SIGN_ACTIONS, *CLAIM_ACTIONS, *RESULT_ACTIONS, *RETURN_ACTIONS, *ISSUE_ACTIONS)

SUPPLEMENT_SOURCES = ("补交", "补录")


def _text(value: Any) -> str:
    return str(value or "").strip()


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _next_tx(rows: list[dict[str, Any]]) -> str:
    numbers = []
    for row in rows:
        code = _text(row.get("流水编号"))
        if code.startswith("TX-"):
            try:
                numbers.append(int(code.split("-", 1)[1]))
            except ValueError:
                continue
    return f"TX-{max(numbers, default=888) + 1}"


def _hazard_token(area: str) -> str:
    match = re.search(r"HP-\d+", area or "")
    return match.group(0) if match else ""


def _same_area(left: str, right: str) -> bool:
    """值班区域与复查区域取隐患点编号比对；没有编号时按全文比对。"""
    left_token, right_token = _hazard_token(left), _hazard_token(right)
    if left_token and right_token:
        return left_token == right_token
    return _text(left) == _text(right)


def _is_retained(sheet: dict[str, Any]) -> bool:
    return _text(sheet.get("留给原办理人")).casefold() in ("是", "true", "1")


def inspection_no(row: dict[str, Any]) -> str:
    return _text(row.get("检查编号"))


def inspection_area(row: dict[str, Any]) -> str:
    return _text(row.get("检查区域")) or _text(row.get("检查隐患点"))


def _find_inspection(no: str) -> dict[str, Any] | None:
    return next(
        (row for row in store.rows(INSPECT_MODULE) if inspection_no(row) == no),
        None,
    )


def _sheet_rows(no: str) -> list[dict[str, Any]]:
    return [row for row in store.rows(SHEET_MODULE) if _text(row.get("检查编号")) == no]


def _latest_sheet(no: str, *, include_returned: bool = True) -> dict[str, Any] | None:
    rows = _sheet_rows(no)
    if not include_returned:
        rows = [row for row in rows if _text(row.get("status")) != "已退回"]
    return max(rows, key=lambda row: int(row.get("id", 0)), default=None)


def _attempt_rows(no: str) -> list[dict[str, Any]]:
    return [row for row in store.rows(ATTEMPT_MODULE) if _text(row.get("检查编号")) == no]


def _successor(sheet: dict[str, Any]) -> tuple[str, str, str]:
    """返回 (接班账号, 接班班组, 错误说明)。班组为空表示只按账号核验（留给原办理人）。"""
    if _is_retained(sheet):
        account = _text(sheet.get("原办理人"))
        if not account:
            return "", "", "复查未明确留给原办理人，缺少原办理人"
        return account, "", ""
    account = _text(sheet.get("接班办理人"))
    team = _text(sheet.get("接班班组"))
    if not account or not team:
        return account, team, "未办复查必须指定接班办理人，或明确留给原办理人"
    return account, team, ""


def _add_attempt(
    no: str,
    account: str,
    team: str,
    area: str,
    action: str,
    status: str,
    got: str,
    reason: str = "",
    submitted: str | None = None,
    effective: bool = False,
) -> dict[str, Any]:
    rows = store.rows(ATTEMPT_MODULE)
    attempt = {
        "id": _next_id(rows),
        "流水编号": _next_tx(rows),
        "status": status,
        "状态": status,
        "pending": status in (*IN_FLIGHT, "待签收", "待领办", "已领办"),
        "abnormal": status == "已拒绝",
        "检查编号": no,
        "账号": account,
        "班组": team,
        "值班区域": area,
        "动作": action,
        "取得结果": got,
        "原因": reason,
        "提交时间": submitted or _now(),
        "生效": bool(effective),
        "备注说明": reason,
    }
    rows.append(attempt)
    return attempt


def _reject(no: str, account: str, team: str, area: str, action: str, got: str, reason: str) -> str:
    attempt = _add_attempt(no, account, team, area, action, "已拒绝", got, reason)
    return f"{reason}（办理流水 {attempt['流水编号']} 已记录）"


def _valid_attempt(no: str, sheet: dict[str, Any]) -> dict[str, Any] | None:
    code = _text(sheet.get("有效确认流水"))
    rows = _attempt_rows(no)
    if code:
        found = next((row for row in rows if _text(row.get("流水编号")) == code), None)
        if found:
            return found
    found = next((row for row in rows if bool(row.get("生效"))), None)
    return found


def _valid_summary(no: str, sheet: dict[str, Any] | None) -> dict[str, Any] | None:
    if sheet is None:
        return None
    attempt = _valid_attempt(no, sheet)
    if not attempt and _text(sheet.get("有效确认流水")) == "":
        return None
    return {
        "流水编号": _text(sheet.get("有效确认流水")) or _text(attempt.get("流水编号")) if attempt else "",
        "账号": _text(sheet.get("有效确认账号")) or (_text(attempt.get("账号")) if attempt else ""),
        "班组": _text(attempt.get("班组")) if attempt else "",
        "结果": _text(sheet.get("有效结果")) or (_text(attempt.get("取得结果")) if attempt else ""),
        "确认时间": _text(sheet.get("确认时间")),
    }


def _set_duty_signature(duty: dict[str, Any], account: str, when: str, status: str = "已签收") -> None:
    duty["签收状态"] = status
    duty["签收账号"] = account
    duty["签收时间"] = when
    if status == "已签收":
        duty["status"] = "已签收"
        duty["pending"] = False


def _sync_inspection(no: str, sheet: dict[str, Any], *, status: str | None = None,
                     result: str | None = None, conclusion: str | None = None) -> None:
    inspection = _find_inspection(no)
    if inspection is None:
        return
    inspection["复查状态"] = status or _text(sheet.get("status"))
    if result is not None:
        inspection["检查结果"] = result
    if conclusion:
        inspection["status"] = conclusion
        inspection["pending"] = conclusion not in ("情况稳定", "需应急")
        inspection["abnormal"] = conclusion in ("情况恶化", "需应急")
    else:
        inspection["pending"] = _text(sheet.get("status")) in ("待签收", "待领办", "已领办")


def _sync_duties(no: str, sheet: dict[str, Any]) -> None:
    for duty in store.rows(DUTY_MODULE):
        if _text(duty.get("关联检查编号")) != no:
            continue
        duty["签署状态"] = _text(sheet.get("status"))
        duty["签收状态"] = _text(sheet.get("签收账号")) and "已签收" or _text(duty.get("签收状态"))
        duty["有效确认流水"] = _text(sheet.get("有效确认流水"))
        duty["有效确认账号"] = _text(sheet.get("有效确认账号"))
        duty["有效结果"] = _text(sheet.get("有效结果"))


def _derive_conclusion(result: str, conclusion: str | None) -> str:
    if conclusion in ("情况稳定", "情况恶化", "需应急"):
        return conclusion
    if "应急" in result:
        return "需应急"
    if any(word in result for word in ("恶化", "扩展", "加速", "失稳")):
        return "情况恶化"
    return "情况稳定"


def _data(no: str) -> dict[str, Any]:
    """构造同一检查编号的完整对账数据（不写库）。"""
    sheet = _latest_sheet(no)
    inspection = _find_inspection(no)
    duties = [
        row for row in store.rows(DUTY_MODULE)
        if _text(row.get("关联检查编号")) == no
    ]
    attempts = _attempt_rows(no)
    eligibility = _eligibility(sheet, duties)
    return {
        "检查编号": no,
        "检查": inspection,
        "交割单": sheet,
        "交接班": duties,
        "办理流水": attempts,
        "资格": eligibility,
        "仍具备资格": [item for item in eligibility if item["具备资格"]],
        "有效确认": _valid_summary(no, sheet),
    }


def _eligibility(sheet: dict[str, Any] | None, duties: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if sheet is None:
        return []
    confirmed = bool(_text(sheet.get("有效确认流水")))
    successor_account, successor_team, successor_error = _successor(sheet)
    sheet_area = _text(sheet.get("复查区域"))
    items = []
    for duty in duties:
        account = _text(duty.get("值班人员"))
        team = _text(duty.get("值班班组"))
        area = _text(duty.get("值班区域"))
        reasons = []
        if not _same_area(area, sheet_area):
            reasons.append(f"值班区域「{area}」不在复查区域「{sheet_area}」内")
        if successor_team and team != successor_team:
            reasons.append(f"班组「{team}」不是接班班组「{successor_team}」")
        if account != successor_account:
            reasons.append(f"账号「{account}」不是接班办理人「{successor_account}」")
        if successor_error:
            reasons.append(successor_error)
        if confirmed:
            reasons.append(f"{sheet.get('有效确认账号')} 已通过 {sheet.get('有效确认流水')} 有效确认")
        items.append({
            "交接班编号": _text(duty.get("交接班编号")),
            "账号": account,
            "班组": team,
            "值班区域": area,
            "签收状态": _text(duty.get("签收状态")) or "待签收",
            "具备资格": not reasons,
            "原因": "；".join(reasons) if reasons else "具备领办资格",
        })
    return items


# ═══════════════════════════════════════════════════════════════
# 写操作
# ═══════════════════════════════════════════════════════════════

def issue_for_duty(
    duty_id: int,
    *,
    operator: str | None = None,
    team: str | None = None,
    retained_original: bool = False,
) -> tuple[bool, str, dict[str, Any]]:
    """值班交班时为其关联检查签发现场复查交割单。"""
    with store.edit_many(DUTY_MODULE, SHEET_MODULE, ATTEMPT_MODULE, INSPECT_MODULE):
        duty = store.find(DUTY_MODULE, duty_id)
        if duty is None:
            return False, f"值班记录 {duty_id} 不存在或已归档", {}
        no = _text(duty.get("关联检查编号"))
        if not no:
            return False, "值班记录缺少关联检查编号，不能签发复查交割单", {}
        existing = _latest_sheet(no, include_returned=False)
        if existing is not None:
            return False, f"{no} 已有在办交割单（{existing.get('交接班编号')}），不能重复签发", _data(no)
        inspection = _find_inspection(no)
        successor = _text(operator) or _text(duty.get("接班办理人"))
        successor_team = _text(team) or _text(duty.get("接班班组"))
        original = _text(inspection.get("检查人")) if inspection else ""
        original = original or _text(duty.get("值班人员"))
        if not retained_original and (not successor or not successor_team):
            return False, "未办复查必须指定接班办理人和接班班组，或勾选明确留给原办理人", {}
        rows = store.rows(SHEET_MODULE)
        sheet = {
            "id": _next_id(rows),
            "status": "待签收",
            "pending": True,
            "abnormal": False,
            "检查编号": no,
            "交接班编号": _text(duty.get("交接班编号")),
            "复查区域": _text(duty.get("值班区域")),
            "检查隐患点": _text(inspection.get("检查隐患点")) if inspection else "",
            "检查项目": _text(inspection.get("检查项目")) if inspection else "",
            "交班人": _text(duty.get("值班人员")),
            "交班班组": _text(duty.get("值班班组")),
            "接班办理人": original if retained_original else successor,
            "接班班组": _text(duty.get("值班班组")) if retained_original else successor_team,
            "原办理人": original,
            "留给原办理人": "是" if retained_original else "否",
            "签发时间": _now(),
            "签收账号": "",
            "签收时间": "",
            "有效确认流水": "",
            "有效确认账号": "",
            "有效结果": "",
            "确认时间": "",
            "备注说明": "交班遗留复查，需接班人签收后继续办理",
        }
        rows.append(sheet)
        duty["签收状态"] = "待签收"
        _sync_inspection(no, sheet)
        return True, f"已为 {no} 签发现场复查交割单，接班人为{sheet['接班办理人']}", _data(no)


def sign_handover(
    *,
    duty_id: int | None = None,
    handover_no: str | None = None,
    operator: str | None = None,
    team: str | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    """值班班组签收交班：只有复查区域内的接班班组能取得该检查的办理资格。"""
    with store.edit_many(DUTY_MODULE, SHEET_MODULE, ATTEMPT_MODULE, INSPECT_MODULE):
        duty = None
        if duty_id is not None:
            duty = store.find(DUTY_MODULE, duty_id)
        elif handover_no:
            duty = next(
                (row for row in store.rows(DUTY_MODULE)
                 if _text(row.get("交接班编号")) == _text(handover_no)),
                None,
            )
        if duty is None:
            return False, f"值班记录 {duty_id or handover_no} 不存在或已归档", {}
        no = _text(duty.get("关联检查编号"))
        if not no:
            return False, "该值班记录没有关联检查编号，不能签收复查交班", {}
        sheet = _latest_sheet(no, include_returned=False)
        if sheet is None:
            return False, f"{no} 没有在办的现场复查交割单", _data(no)
        inspection = _find_inspection(no)
        sheet_area = _text(sheet.get("复查区域")) or (inspection_area(inspection) if inspection else "")
        account = _text(operator) or _text(duty.get("值班人员"))
        duty_team = _text(team) or _text(duty.get("值班班组"))
        duty_area = _text(duty.get("值班区域"))
        label = _text(duty.get("交接班编号")) or f"值班记录 {duty['id']}"

        if _text(sheet.get("有效确认流水")):
            message = _reject(
                no, account, duty_team, duty_area, "签收交班",
                "已办理，打开原处理记录",
                f"{no} 已由{sheet.get('有效确认账号')}通过{sheet.get('有效确认流水')}有效确认，不能再签收",
            )
            return False, message, _data(no)
        if _text(sheet.get("status")) == "已退回":
            message = _reject(no, account, duty_team, duty_area, "签收交班",
                              "交割单已退回", "交割单已退回，需重新签发")
            return False, message, _data(no)
        if not _same_area(duty_area, sheet_area):
            reason = (
                f"签到区域「{duty_area or '未填写'}」不在复查区域「{sheet_area}」内，"
                f"不能取得 {no} 的办理资格"
            )
            message = _reject(no, account, duty_team, duty_area, "签收交班",
                              "无领办资格：值班区域不符", reason)
            return False, message, _data(no)

        successor_account, successor_team, successor_error = _successor(sheet)
        if successor_error:
            message = _reject(no, account, duty_team, duty_area, "签收交班",
                              "交割单未指定接班人", successor_error)
            return False, message, _data(no)
        if account != successor_account:
            reason = (
                f"账号「{account}」不是 {no} 的接班办理人「{successor_account}」，"
                "不能签收该复查交班"
            )
            message = _reject(no, account, duty_team, duty_area, "签收交班",
                              "无领办资格：接班人不符", reason)
            return False, message, _data(no)
        if successor_team and duty_team != successor_team:
            reason = (
                f"班组「{duty_team}」不是 {no} 的接班班组「{successor_team}」，"
                "不能签收该复查交班"
            )
            message = _reject(no, account, duty_team, duty_area, "签收交班",
                              "无领办资格：班组不符", reason)
            return False, message, _data(no)

        when = _now()
        sheet["status"] = "待领办"
        sheet["pending"] = True
        sheet["签收账号"] = account
        sheet["签收时间"] = when
        _set_duty_signature(duty, account, when)
        _sync_inspection(no, sheet)

        attempt = next(
            (row for row in _attempt_rows(no)
             if _text(row.get("账号")) == account and _text(row.get("状态")) == "在途"),
            None,
        )
        if attempt is not None:
            attempt["动作"] = "签收交班"
            attempt["状态"] = "已签收"
            attempt["status"] = "已签收"
            attempt["pending"] = True
            attempt["取得结果"] = "已签收交班，可确认领办资格"
            attempt["签收时间"] = when
        else:
            _add_attempt(no, account, duty_team, duty_area, "签收交班", "已签收",
                         "已签收交班，可确认领办资格", submitted=when)
        return True, f"{label} 已签收交班，{account}（{duty_team}）取得 {no} 的复查领办资格", _data(no)


def sign_sheet(
    no: str,
    *,
    account: str,
    team: str,
    area: str | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    """在交割单上直接签收（工作台入口）；区域默认取交割单复查区域。"""
    with store.edit_many(DUTY_MODULE, SHEET_MODULE, ATTEMPT_MODULE, INSPECT_MODULE):
        sheet = _latest_sheet(no, include_returned=False)
        if sheet is None:
            return False, f"{no} 没有在办的现场复查交割单", _data(no)
        inspection = _find_inspection(no)
        sheet_area = _text(sheet.get("复查区域")) or (inspection_area(inspection) if inspection else "")
        area = _text(area) or sheet_area
        if _text(sheet.get("有效确认流水")):
            message = _reject(no, account, team, area, "签收交班", "已办理，打开原处理记录",
                              f"{no} 已由{sheet.get('有效确认账号')}有效确认，不能再签收")
            return False, message, _data(no)
        if not _same_area(area, sheet_area):
            message = _reject(no, account, team, area, "签收交班", "无领办资格：值班区域不符",
                              f"签到区域「{area}」不在复查区域「{sheet_area}」内，不能取得 {no} 的办理资格")
            return False, message, _data(no)
        successor_account, successor_team, successor_error = _successor(sheet)
        if successor_error:
            message = _reject(no, account, team, area, "签收交班", "交割单未指定接班人", successor_error)
            return False, message, _data(no)
        if account != successor_account:
            message = _reject(no, account, team, area, "签收交班", "无领办资格：接班人不符",
                              f"账号「{account}」不是 {no} 的接班办理人「{successor_account}」")
            return False, message, _data(no)
        if successor_team and team != successor_team:
            message = _reject(no, account, team, area, "签收交班", "无领办资格：班组不符",
                              f"班组「{team}」不是 {no} 的接班班组「{successor_team}」")
            return False, message, _data(no)
        when = _now()
        sheet["status"] = "待领办"
        sheet["pending"] = True
        sheet["签收账号"] = account
        sheet["签收时间"] = when
        _sync_inspection(no, sheet)
        attempt = next(
            (row for row in _attempt_rows(no)
             if _text(row.get("账号")) == account and _text(row.get("状态")) == "在途"),
            None,
        )
        if attempt is not None:
            attempt["动作"] = "签收交班"
            attempt["状态"] = "已签收"
            attempt["status"] = "已签收"
            attempt["pending"] = True
            attempt["取得结果"] = "已签收交班，可确认领办资格"
        else:
            _add_attempt(no, account, team, area, "签收交班", "已签收",
                         "已签收交班，可确认领办资格", submitted=when)
        return True, f"{account}（{team}）已签收 {no} 复查交班", _data(no)


def claim(
    no: str,
    *,
    account: str,
    team: str,
    area: str | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    """现场检查确认领办资格；已办理的返回原处理记录。"""
    with store.edit_many(DUTY_MODULE, SHEET_MODULE, ATTEMPT_MODULE, INSPECT_MODULE):
        sheet = _latest_sheet(no, include_returned=False)
        if sheet is None:
            return False, f"{no} 没有在办的现场复查交割单", _data(no)
        inspection = _find_inspection(no)
        sheet_area = _text(sheet.get("复查区域")) or (inspection_area(inspection) if inspection else "")
        area = _text(area) or sheet_area
        account = _text(account)
        team = _text(team)

        if _text(sheet.get("有效确认流水")):
            valid = _valid_attempt(no, sheet)
            message = _reject(no, account, team, area, "确认领办", "已办理，打开原处理记录",
                              f"{no} 已由{sheet.get('有效确认账号')}通过{sheet.get('有效确认流水')}有效确认，"
                              f"有效结果：{sheet.get('有效结果')}")
            data = _data(no)
            data["原处理记录"] = {
                "检查": inspection,
                "有效办理": valid,
            }
            return False, message, data
        if _text(sheet.get("status")) not in ("待领办", "已领办"):
            message = _reject(no, account, team, area, "确认领办", "尚未签收交班",
                              f"{no} 的交割单尚未签收交班，不能确认领办资格")
            return False, message, _data(no)

        successor_account, successor_team, successor_error = _successor(sheet)
        if successor_error:
            message = _reject(no, account, team, area, "确认领办", "交割单未指定接班人", successor_error)
            return False, message, _data(no)
        if account != successor_account:
            message = _reject(no, account, team, area, "确认领办", "无领办资格：接班人不符",
                              f"账号「{account}」不是 {no} 的接班办理人「{successor_account}」，"
                              "不能确认领办资格")
            return False, message, _data(no)
        if successor_team and team != successor_team:
            message = _reject(no, account, team, area, "确认领办", "无领办资格：班组不符",
                              f"班组「{team}」不是 {no} 的接班班组「{successor_team}」，"
                              "不能确认领办资格")
            return False, message, _data(no)

        sheet["status"] = "已领办"
        sheet["pending"] = True
        sheet["领办账号"] = account
        sheet["领办时间"] = _now()
        _sync_inspection(no, sheet)
        attempt = next(
            (row for row in _attempt_rows(no)
             if _text(row.get("账号")) == account and _text(row.get("状态")) in ("在途", "已签收")),
            None,
        )
        if attempt is not None:
            attempt["接手动作"] = _text(attempt.get("动作")) or "接班确认"
            attempt["动作"] = "确认领办"
            attempt["状态"] = "已领办"
            attempt["status"] = "已领办"
            attempt["pending"] = True
            attempt["取得结果"] = "已确认领办资格，可继续处理复查"
            attempt["提交时间"] = attempt.get("提交时间") or _now()
        else:
            _add_attempt(no, account, team, area, "确认领办", "已领办",
                         "已确认领办资格，可继续处理复查")
        return True, f"{account}（{team}）已确认 {no} 的领办资格，可继续处理复查", _data(no)


def confirm(
    no: str,
    *,
    account: str,
    team: str,
    result: str,
    area: str | None = None,
    source: str = "现场",
    submitted_at: str | None = None,
    conclusion: str | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    """确认复查结果；一份检查只能有效确认一次。"""
    with store.edit_many(DUTY_MODULE, SHEET_MODULE, ATTEMPT_MODULE, INSPECT_MODULE):
        result = _text(result)
        if not result:
            return False, "复查结果不能为空", _data(no)
        sheet = _latest_sheet(no, include_returned=False)
        if sheet is None:
            return False, f"{no} 没有在办的现场复查交割单", _data(no)
        inspection = _find_inspection(no)
        sheet_area = _text(sheet.get("复查区域")) or (inspection_area(inspection) if inspection else "")
        area = _text(area) or sheet_area
        account = _text(account)
        team = _text(team)
        source = _text(source) or "现场"

        if _text(sheet.get("有效确认流水")):
            message = _reject(no, account, team, area, "确认复查结果", "已办理，打开原处理记录",
                              f"{no} 的结果已由{sheet.get('有效确认账号')}通过{sheet.get('有效确认流水')}"
                              f"有效确认，有效结果：{sheet.get('有效结果')}，同一份检查只能有效确认一次")
            data = _data(no)
            data["原处理记录"] = {"检查": inspection, "有效办理": _valid_attempt(no, sheet)}
            return False, message, data
        if _text(sheet.get("status")) != "已领办":
            message = _reject(no, account, team, area, "确认复查结果", "尚未确认领办资格",
                              f"{no} 尚未签收交班并确认领办资格，不能确认复查结果")
            return False, message, _data(no)
        successor_account, successor_team, successor_error = _successor(sheet)
        if successor_error:
            message = _reject(no, account, team, area, "确认复查结果", "交割单未指定接班人", successor_error)
            return False, message, _data(no)
        if account != successor_account or (successor_team and team != successor_team):
            expected = f"{successor_account}/{successor_team}" if successor_team else successor_account
            message = _reject(no, account, team, area, "确认复查结果", "无领办资格",
                              f"账号「{account}」/班组「{team}」不具备 {no} 的领办资格，"
                              f"应为{expected}")
            return False, message, _data(no)

        issued = _text(sheet.get("签发时间"))
        if source in SUPPLEMENT_SOURCES:
            if not submitted_at:
                message = _reject(no, account, team, area, "确认复查结果", "补交缺少提交时间",
                                  "补交结果必须注明提交时间，不能冒作接班人在交班前完成")
                return False, message, _data(no)
            if issued and _text(submitted_at) < issued:
                message = _reject(
                    no, account, team, area, "确认复查结果", "补交倒填为交班前",
                    f"补交结果提交于 {submitted_at}，早于交班签发 {issued}，"
                    "补交后不可冒作接班人在交班前完成，应据实登记补交时间",
                )
                return False, message, _data(no)
        elif submitted_at and issued and _text(submitted_at) < issued:
            # 交班签发之前就存在的现场结果属于交班前状态，接班人不能据此确认。
            message = _reject(
                no, account, team, area, "确认复查结果", "结果早于交班签发",
                f"结果提交于 {submitted_at}，早于交班签发 {issued}，"
                "不得冒作接班人接手后的完成结果；如需采用请按补交登记补交时间",
            )
            return False, message, _data(no)

        when = _now()
        conclusion_value = _derive_conclusion(result, conclusion)
        attempt = next(
            (row for row in _attempt_rows(no)
             if _text(row.get("账号")) == account and _text(row.get("状态")) in ("在途", "已签收", "已领办")),
            None,
        )
        if attempt is None:
            attempt = _add_attempt(no, account, team, area, "确认复查结果", "已确认", result,
                                   submitted=submitted_at)
        attempt["状态"] = "已确认"
        attempt["status"] = "已确认"
        attempt["pending"] = False
        attempt["abnormal"] = False
        attempt["生效"] = True
        attempt["取得结果"] = result
        attempt["确认时间"] = when
        attempt["原因"] = ""
        attempt["结果来源"] = source
        attempt["动作"] = "确认复查结果"
        attempt["接手动作"] = _text(attempt.get("接手动作")) or source

        sheet["status"] = "已确认"
        sheet["pending"] = False
        sheet["有效确认流水"] = _text(attempt.get("流水编号"))
        sheet["有效确认账号"] = account
        sheet["有效结果"] = result
        sheet["确认时间"] = when
        sheet["有效结论"] = conclusion_value
        _sync_inspection(no, sheet, status="已确认", result=result, conclusion=conclusion_value)

        invalidated = []
        for other in _attempt_rows(no):
            if other is attempt:
                continue
            if _text(other.get("状态")) in IN_FLIGHT:
                other["状态"] = "已作废"
                other["status"] = "已作废"
                other["pending"] = False
                other["异常"] = True
                other["取得结果"] = f"结果已由 {attempt['流水编号']} 有效确认，本笔在途办理不再生效"
                other["原因"] = "同一份检查结果只能有效确认一次"
                invalidated.append(_text(other.get("流水编号")))
        _sync_duties(no, sheet)
        message = (
            f"{no} 复查结果已由{account}（{team}）通过{attempt['流水编号']}有效确认：{result}"
        )
        if invalidated:
            message += f"；在途流水 {'、'.join(invalidated)} 已作废"
        return True, message, _data(no)


def return_handover(
    no: str,
    *,
    account: str,
    team: str,
    reason: str = "",
    area: str | None = None,
) -> tuple[bool, str, dict[str, Any]]:
    with store.edit_many(DUTY_MODULE, SHEET_MODULE, ATTEMPT_MODULE, INSPECT_MODULE):
        sheet = _latest_sheet(no, include_returned=False)
        if sheet is None:
            return False, f"{no} 没有在办的现场复查交割单", _data(no)
        if _text(sheet.get("有效确认流水")):
            return False, f"{no} 已有效确认，不能退回，原处理记录可通过复查记录接口打开", _data(no)
        inspection = _find_inspection(no)
        sheet_area = _text(sheet.get("复查区域")) or (inspection_area(inspection) if inspection else "")
        reason = _text(reason) or "交班内容不完整，需重新签发"
        sheet["status"] = "已退回"
        sheet["pending"] = False
        sheet["退回原因"] = reason
        sheet["退回账号"] = _text(account)
        sheet["退回时间"] = _now()
        _add_attempt(no, _text(account), _text(team), _text(area) or sheet_area,
                     "退回交割", "已退回", "交割单已退回", reason)
        _sync_inspection(no, sheet)
        return True, f"{no} 交割单已退回：{reason}", _data(no)


# ═══════════════════════════════════════════════════════════════
# 查询
# ═══════════════════════════════════════════════════════════════

def sheets(*, keyword: str = "", status: str = "", area: str = "",
           page: int = 1, size: int = 200) -> tuple[list[dict[str, Any]], int]:
    rows = list(store.rows(SHEET_MODULE))
    if keyword:
        rows = [row for row in rows if keyword.casefold() in _text(row.get("检查编号")).casefold()
                or keyword.casefold() in _text(row.get("交接班编号")).casefold()]
    if status:
        rows = [row for row in rows if _text(row.get("status")) == status]
    if area:
        rows = [row for row in rows if area.casefold() in _text(row.get("复查区域")).casefold()]
    rows.sort(key=lambda row: int(row.get("id", 0)), reverse=True)
    total = len(rows)
    start = (page - 1) * size
    items = []
    for row in rows[start:start + size]:
        data = _data(_text(row.get("检查编号")))
        items.append({
            **row,
            "检查编号": _text(row.get("检查编号")),
            "检查": data["检查"],
            "交接班": data["交接班"],
            "有效确认": data["有效确认"],
            "仍具备资格": data["仍具备资格"],
        })
    return items, total


def reconcile(no: str) -> dict[str, Any]:
    return _data(no)


def conflict(no: str) -> dict[str, Any]:
    """两个账号确认冲突时：谁仍具备资格、各自拿到了什么。"""
    data = _data(no)
    accounts: dict[str, dict[str, Any]] = {}
    for attempt in data["办理流水"]:
        account = _text(attempt.get("账号"))
        entry = accounts.setdefault(account, {
            "账号": account,
            "班组": _text(attempt.get("班组")),
            "流水": [],
            "拿到什么": [],
            "具备资格": False,
        })
        entry["流水"].append(_text(attempt.get("流水编号")))
        entry["拿到什么"].append({
            "流水编号": _text(attempt.get("流水编号")),
            "动作": _text(attempt.get("动作")),
            "状态": _text(attempt.get("状态")),
            "取得结果": _text(attempt.get("取得结果")),
            "生效": bool(attempt.get("生效")),
            "提交时间": _text(attempt.get("提交时间")),
        })
        if bool(attempt.get("生效")):
            entry["有效结果"] = _text(attempt.get("取得结果"))
    for item in data["资格"]:
        account = item["账号"]
        entry = accounts.setdefault(account, {
            "账号": account, "班组": item["班组"], "流水": [], "拿到什么": [], "具备资格": False,
        })
        entry["具备资格"] = item["具备资格"]
        entry["资格说明"] = item["原因"]
        entry["交接班编号"] = item["交接班编号"]
    return {
        "检查编号": no,
        "有效确认": data["有效确认"],
        "仍具备资格": data["仍具备资格"],
        "账号": sorted(accounts.values(), key=lambda item: item["账号"]),
    }


def records(no: str) -> dict[str, Any]:
    data = _data(no)
    sheet = data["交割单"]
    issued = _text(sheet.get("签发时间")) if sheet else ""
    pre_handover = [
        attempt for attempt in data["办理流水"]
        if bool(attempt.get("生效")) and issued and _text(attempt.get("提交时间")) < issued
    ]
    supplements = [
        attempt for attempt in data["办理流水"]
        if _text(attempt.get("结果来源")) in SUPPLEMENT_SOURCES
    ]
    inspectors = sorted({
        _text(row.get("检查人")) for row in store.rows(INSPECT_MODULE)
        if _text(row.get("检查人"))
    })
    return {
        **data,
        "原处理记录": {
            "检查": data["检查"],
            "有效办理": _valid_attempt(no, sheet) if sheet else None,
        },
        "交班前有效检查": pre_handover,
        "交班前检查人": inspectors,
        "补交记录": supplements,
    }


def pre_handover(handover_no: str) -> dict[str, Any]:
    """按交接班编号回查交班前已经有效的检查和检查人。"""
    duty = next(
        (
            row for row in store.rows(DUTY_MODULE)
            if _text(row.get("交接班编号")) == _text(handover_no)
            or str(row.get("id")) == _text(handover_no)
        ),
        None,
    )
    if duty is None:
        return {"交接班编号": handover_no, "存在": False, "交班时间": "", "有效检查": [], "检查人": [], "补交记录": []}
    no = _text(duty.get("关联检查编号"))
    sheet = _latest_sheet(no) if no else None
    cut = (_text(sheet.get("签发时间")) if sheet else "") or _text(duty.get("交班时间"))
    attempts = _attempt_rows(no)
    valid = [
        attempt for attempt in attempts
        if bool(attempt.get("生效")) and (not cut or _text(attempt.get("提交时间")) < cut)
    ]
    inspections = []
    for attempt in valid:
        inspection = _find_inspection(_text(attempt.get("检查编号")))
        if inspection:
            inspections.append({"检查": inspection, "有效办理": attempt})
    supplements = [
        attempt for attempt in attempts
        if _text(attempt.get("结果来源")) in SUPPLEMENT_SOURCES
    ]
    return {
        "交接班编号": _text(duty.get("交接班编号")),
        "存在": True,
        "检查编号": no,
        "交班时间": cut,
        "有效检查": inspections,
        "检查人": sorted({_text(item['检查'].get('检查人')) for item in inspections}),
        "补交记录": supplements,
    }
