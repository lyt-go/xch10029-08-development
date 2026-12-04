"""端到端核对：SH-937 的 IN-451 回包途中，SH-938 签收后从两个入口办理。

运行前需先启动后端并指定独立数据库，例如：
WORKBENCH_DB=/tmp/recheck_e2e.sqlite3 uvicorn app.main:app --port 8012
然后：python3 verify_recheck.py http://127.0.0.1:8012
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8012").rstrip("/")


def call(path: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        BASE + path,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST" if payload is not None else "GET",
    )
    try:
        with urllib.request.urlopen(request) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        return {"ok": False, "message": f"HTTP {error.code}", "entry": None}


def action(module: str, entry_id: int, name: str, values: dict | None = None) -> dict:
    return call(f"/api/{module}/{entry_id}/actions", {"action": name, "values": values or {}})


def check(label: str, actual, expected) -> bool:
    ok = actual == expected
    print(("PASS " if ok else "FAIL ") + label, "=>", actual)
    return ok


results = []
results.append(check("SH-937 的 IN-451 初始在途办理为 2 笔",
                     len(call("/api/recheck/IN-451/reconcile")["办理流水"]) >= 2, True))

reconcile = call("/api/recheck/IN-451/reconcile")
valid_before = reconcile.get("有效确认")
results.append(check("初始尚无有效确认", valid_before, None))
results.append(check("初始仍具备资格者为孙工",
                     [row["账号"] for row in reconcile["仍具备资格"]], ["孙工"]))

rejected = action("duty_schedule", 7, "签收交班", {"账号": "李工", "班组": "映秀二班"})
results.append(check("相邻值班区域签到被拒", rejected["ok"], False))

signed = action("duty_schedule", 6, "签收交班", {"账号": "孙工", "班组": "宝兴二班"})
results.append(check("SH-938 签收成功", signed["ok"], True))

claimed = action("site_inspect", 5, "确认领办", {"账号": "孙工", "班组": "宝兴二班"})
results.append(check("现场检查确认领办", claimed["ok"], True))

confirmed = action("site_inspect", 5, "确认复查结果",
                   {"账号": "孙工", "班组": "宝兴二班", "检查结果": "后缘裂缝19cm，坡体无明显滑动"})
results.append(check("现场检查确认结果", confirmed["ok"], True))

again = action("recheck_sheet", 1, "确认复查结果",
               {"账号": "孙工", "班组": "宝兴二班", "检查结果": "重复结果"})
results.append(check("交割单入口重复确认被拒", again["ok"], False))

final = call("/api/recheck/IN-451/reconcile")
results.append(check("有效确认账号为孙工", final["有效确认"]["账号"], "孙工"))
results.append(check("有效结果落库", final["有效确认"]["结果"], "后缘裂缝19cm，坡体无明显滑动"))
results.append(check("确认后无人仍具备资格", final["仍具备资格"], []))

attempts = [row for row in call("/api/recheck_attempt")["items"] if row["检查编号"] == "IN-451"]
results.append(check("回包途中的 TX-890 已作废",
                     next(row["状态"] for row in attempts if row["流水编号"] == "TX-890"), "已作废"))

sheet = next(row for row in call("/api/recheck_sheet")["items"] if row["检查编号"] == "IN-451")
results.append(check("交割单与值班交班共用检查编号", sheet["检查编号"], "IN-451"))
results.append(check("交割单状态已确认", sheet["status"], "已确认"))

conflict = call("/api/recheck/IN-451/conflict")
results.append(check("冲突对账中孙工持有有效结果",
                     next(row["有效结果"] for row in conflict["账号"] if row["账号"] == "孙工"),
                     "后缘裂缝19cm，坡体无明显滑动"))

records = call("/api/recheck/IN-451/records")
valid_record = records["原处理记录"]["有效办理"]
results.append(check("原处理记录可打开", valid_record["流水编号"], "TX-891"))

pre = call("/api/recheck/handover/SH-943")
results.append(check("交班前已有有效检查可回查", len(pre["有效检查"]), 1))
results.append(check("交班前检查人为周工", pre["检查人"], ["周工"]))

print("\n", sum(results), "/", len(results), "checks passed")
sys.exit(0 if all(results) else 1)
