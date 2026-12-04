"""现场检查领域服务：常规检查动作之外，承接现场复查交割的领办与结果确认。

「检查编号」是复查交割、值班交班共用的键。收到交割单后先「确认领办」，
再由具备资格的接班办理人「确认复查结果」；同一份检查结果只有效确认一次。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.recheck import (
    CLAIM_ACTIONS,
    RESULT_ACTIONS,
    RETURN_ACTIONS,
    claim,
    confirm,
    reconcile,
    return_handover,
)


class SiteInspectService(BaseModuleService):
    MODULE = "site_inspect"
    ENTITY = "检查记录"
    OPERATION_TERM = "开始检查"
    ACTION_HOLD = None
    LIST_FIELDS = ["检查编号", "检查隐患点", "检查项目", "检查结果", "变形迹象", "裂缝描述", "检查人", "检查日期", "备注说明", "检查区域", "复查状态"]
    REQUIRED_FIELDS = ["检查隐患点", "检查项目", "检查结果"]
    STATUS_ORDER = ["待检查", "检查中", "情况稳定", "情况恶化", "需应急"]
    ACTION_RULES = {"开始检查": "检查中", "记录稳定": "情况稳定", "标记恶化": "情况恶化", "启动应急": "需应急"}
    NEGATIVE_ACTIONS = []
    CROSS_MODULE_ACTIONS = (*CLAIM_ACTIONS, *RESULT_ACTIONS, *RETURN_ACTIONS)

    def run_action(self, entry_id, action, *, values=None):
        # 复查领办与结果确认要联动交割单、值班与办理流水，使用跨模块事务。
        if action in self.CROSS_MODULE_ACTIONS:
            return self._run_action(entry_id, action, values or {})
        return super().run_action(entry_id, action, values=values)

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super()._create_entry(values)
        if entry is None:
            return entry, missing
        if not str(entry.get("检查编号") or "").strip():
            numbers = []
            for row in self.list_all():
                code = str(row.get("检查编号") or "")
                if code.startswith("IN-"):
                    try:
                        numbers.append(int(code.split("-", 1)[1]))
                    except ValueError:
                        continue
            entry["检查编号"] = f"IN-{max(numbers, default=450) + 1}"
        if not str(entry.get("检查区域") or "").strip():
            entry["检查区域"] = str(entry.get("检查隐患点") or "")
        entry["复查状态"] = "无交割"
        return entry, missing

    def list_all(self) -> list[dict[str, Any]]:
        from app.store import store
        return list(store.rows(self.MODULE))

    def _run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        values = values or {}
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        no = str(entry.get("检查编号") or "").strip()
        if action in CLAIM_ACTIONS:
            if not no:
                return None, "该检查记录缺少检查编号，无法关联现场复查交割单"
            ok, message, data = claim(
                no,
                account=str(values.get("账号") or entry.get("检查人") or ""),
                team=str(values.get("班组") or ""),
                area=values.get("值班区域"),
            )
            entry = self.get_entry(entry_id)
            if isinstance(entry, dict):
                entry["交割"] = data
            return (entry if ok else None), message
        if action in RESULT_ACTIONS:
            if not no:
                return None, "该检查记录缺少检查编号，无法关联现场复查交割单"
            ok, message, data = confirm(
                no,
                account=str(values.get("账号") or entry.get("检查人") or ""),
                team=str(values.get("班组") or ""),
                result=str(values.get("检查结果") or ""),
                area=values.get("值班区域"),
                source=str(values.get("结果来源") or "现场"),
                submitted_at=values.get("提交时间"),
                conclusion=values.get("结论"),
            )
            entry = self.get_entry(entry_id)
            if isinstance(entry, dict):
                entry["交割"] = data
            return (entry if ok else None), message
        if action in RETURN_ACTIONS:
            if not no:
                return None, "该检查记录缺少检查编号，无法退回现场复查交割单"
            ok, message, data = return_handover(
                no,
                account=str(values.get("账号") or ""),
                team=str(values.get("班组") or ""),
                reason=str(values.get("原因") or values.get("备注说明") or ""),
                area=values.get("值班区域"),
            )
            entry = self.get_entry(entry_id)
            if isinstance(entry, dict):
                entry["交割"] = data
            return (entry if ok else None), message
        return super()._run_action(entry_id, action, values)

    def recheck_overview(self, entry_id: int) -> dict[str, Any] | None:
        entry = self.get_entry(entry_id)
        if entry is None:
            return None
        no = str(entry.get("检查编号") or "").strip()
        if not no:
            return {"检查记录": entry, "交割": None, "说明": "该检查记录没有检查编号"}
        return {"检查记录": entry, "交割": reconcile(no)}
