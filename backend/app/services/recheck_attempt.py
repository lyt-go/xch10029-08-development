"""复查办理流水：记录每一笔在途办理、签收、领办和结果确认。

回包延迟导致同一份检查出现多笔在途办理时，这里能看到每笔拿到了什么、
哪一笔最后生效、哪些在有效确认后作废。
"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.services.recheck import IN_FLIGHT, ATTEMPT_MODULE
from app.store import store


class RecheckAttemptService(BaseModuleService):
    MODULE = ATTEMPT_MODULE
    ENTITY = "复查办理流水"
    OPERATION_TERM = "记录办理"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "流水编号", "检查编号", "账号", "班组", "动作", "状态",
        "取得结果", "原因", "结果来源", "备注说明",
    ]
    REQUIRED_FIELDS = ["检查编号", "账号"]
    STATUS_ORDER = ["在途", "回包途中", "已签收", "已领办", "已确认", "已退回", "已作废"]
    ACTION_RULES = {}
    NEGATIVE_ACTIONS = []

    def list_entries(self, *, filters=None, keyword=None, status=None, page=1, size=20):
        rows = list(store.rows(self.MODULE))
        if keyword:
            rows = [
                row for row in rows
                if keyword.casefold() in str(row.get("检查编号", "")).casefold()
                or keyword.casefold() in str(row.get("流水编号", "")).casefold()
            ]
        for field, expected in (filters or {}).items():
            if field in self.LIST_FIELDS:
                rows = [
                    row for row in rows
                    if expected.casefold() in str(row.get(field, "")).casefold()
                ]
        if status:
            rows = [row for row in rows if str(row.get("状态")) == status]
        total = len(rows)
        start = (page - 1) * size
        return rows[start:start + size], total

    def in_flight(self) -> list[dict]:
        return [row for row in store.rows(self.MODULE) if str(row.get("状态")) in IN_FLIGHT]
