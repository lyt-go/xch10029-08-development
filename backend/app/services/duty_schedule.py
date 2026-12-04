"""值班交班领域服务：在“已交班”之外补上签收交班与现场复查交割。

原有四个动作保持原样；新增「签收交班」「签发复查交割」两个动作，围绕
「关联检查编号」与现场复查交割单联动，签收结果决定谁具备后续领办资格。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.recheck import issue_for_duty, sign_handover

class DutyScheduleService(BaseModuleService):
    MODULE = "duty_schedule"
    ENTITY = "值班记录"
    OPERATION_TERM = "安排值班"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "值班人员", "值班时段", "值班区域", "风险状况", "异常情况", "交班人",
        "值班日期", "备注说明", "值班班组", "关联检查编号", "交接班编号", "签收状态",
    ]
    REQUIRED_FIELDS = ["值班人员", "值班时段", "值班区域"]
    STATUS_ORDER = ["已排班", "值班中", "已交班", "异常交接", "已签收"]
    ACTION_RULES = {
        "安排值班": "值班中",
        "开始值班": "已交班",
        "正常交班": "异常交接",
        "异常交班": "已排班",
    }
    NEGATIVE_ACTIONS = []
    CROSS_MODULE_ACTIONS = ("签收交班", "签发复查交割")

    def run_action(self, entry_id, action, *, values=None):
        # 交班签收要同时写值班、交割单和办理流水，用跨模块事务，不能再套单模块事务。
        if action in self.CROSS_MODULE_ACTIONS:
            return self._run_action(entry_id, action, values or {})
        return super().run_action(entry_id, action, values=values)

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super()._create_entry(values)
        if entry is not None:
            if not str(entry.get("交接班编号") or "").strip():
                entry["交接班编号"] = f"SH-{935 + int(entry['id'])}"
            entry["签收状态"] = "待签收"
            entry["签收账号"] = ""
            entry["签收时间"] = ""
        return entry, missing

    def _run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        values = values or {}
        if action == "签收交班":
            ok, message, reconciliation = sign_handover(
                duty_id=entry_id,
                operator=values.get("账号"),
                team=values.get("班组"),
            )
            entry = self.get_entry(entry_id)
            if entry is not None and reconciliation.get("交割单"):
                entry["交割"] = reconciliation
            return (entry if ok else None), message
        if action == "签发复查交割":
            ok, message, reconciliation = issue_for_duty(
                entry_id,
                operator=values.get("接班办理人"),
                team=values.get("接班班组"),
                retained_original=bool(values.get("留给原办理人")),
            )
            entry = self.get_entry(entry_id)
            if entry is not None and reconciliation.get("交割单"):
                entry["交割"] = reconciliation
            return (entry if ok else None), message
        return super()._run_action(entry_id, action, values)

    def batch_sign(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """批量签收入口：工作台把值班记录逐条交给这里。"""
        results = []
        for row in rows:
            ok, message, reconciliation = sign_handover(
                duty_id=int(row["id"]),
                operator=row.get("账号"),
                team=row.get("班组"),
            )
            results.append({"交接班编号": row.get("交接班编号", ""), "ok": ok, "message": message,
                            "交割": reconciliation})
        return results
