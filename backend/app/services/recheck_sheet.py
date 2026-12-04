"""现场复查交割单：列表、详情和动作入口，业务判断全部委托给 recheck 共享逻辑。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services import recheck


class RecheckSheetService(BaseModuleService):
    MODULE = "recheck_sheet"
    ENTITY = "现场复查交割单"
    OPERATION_TERM = "签发复查交割"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "检查编号", "交接班编号", "复查区域", "交班人", "交班班组",
        "接班办理人", "接班班组", "留给原办理人", "有效结果", "备注说明",
    ]
    REQUIRED_FIELDS = ["检查编号"]
    STATUS_ORDER = list(recheck.SHEET_STATUS)
    ACTION_RULES = {
        "签收交班": "待领办",
        "确认领办": "已领办",
        "确认复查结果": "已确认",
        "退回交割": "已退回",
    }
    NEGATIVE_ACTIONS = []
    CROSS_MODULE_ACTIONS = ("签收交班", "确认领办", "确认复查结果", "退回交割")

    def run_action(self, entry_id, action, *, values=None):
        if action in self.CROSS_MODULE_ACTIONS:
            return self._run_action(entry_id, action, values or {})
        return super().run_action(entry_id, action, values=values)

    def list_entries(self, *, filters=None, keyword=None, status=None, page=1, size=20):
        return recheck.sheets(keyword=keyword or "", status=status or "",
                              page=page, size=size)

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        no = str(values.get("检查编号") or "").strip()
        if not no:
            return None, ["检查编号"]
        duty_id = values.get("值班记录")
        if not duty_id:
            return None, ["值班记录"]
        ok, message, data = recheck.issue_for_duty(
            int(duty_id),
            operator=values.get("接班办理人"),
            team=values.get("接班班组"),
            retained_original=bool(values.get("留给原办理人")),
        )
        return (data.get("交割单") if ok else None), ([] if ok else [message])

    def _run_action(self, entry_id, action, values=None):
        values = values or {}
        sheet = self.get_entry(entry_id)
        if sheet is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        no = str(sheet.get("检查编号") or "")
        if action == "签收交班":
            ok, message, data = recheck.sign_sheet(
                no,
                account=str(values.get("账号") or sheet.get("接班办理人") or ""),
                team=str(values.get("班组") or sheet.get("接班班组") or ""),
                area=values.get("值班区域"),
            )
        elif action == "确认领办":
            ok, message, data = recheck.claim(
                no,
                account=str(values.get("账号") or sheet.get("接班办理人") or ""),
                team=str(values.get("班组") or sheet.get("接班班组") or ""),
                area=values.get("值班区域"),
            )
        elif action == "确认复查结果":
            ok, message, data = recheck.confirm(
                no,
                account=str(values.get("账号") or sheet.get("接班办理人") or ""),
                team=str(values.get("班组") or sheet.get("接班班组") or ""),
                result=str(values.get("检查结果") or ""),
                area=values.get("值班区域"),
                source=str(values.get("结果来源") or "现场"),
                submitted_at=values.get("提交时间"),
                conclusion=values.get("结论"),
            )
        elif action == "退回交割":
            ok, message, data = recheck.return_handover(
                no,
                account=str(values.get("账号") or ""),
                team=str(values.get("班组") or ""),
                reason=str(values.get("原因") or values.get("备注说明") or ""),
                area=values.get("值班区域"),
            )
        else:
            return super()._run_action(entry_id, action, values)
        entry = self.get_entry(entry_id)
        if isinstance(entry, dict):
            entry["交割"] = data
        return (entry if ok else None), message
