# 地质灾害隐患点管理系统

地质工程师、监测员和应急指挥员共同管理地质灾害隐患点巡查监测，记录变形数据和触发因素，核验预警等级后启动应急响应方案。

界面使用 Vue 3 + Vite + TypeScript，服务使用 FastAPI（Python）。
两边各自独立启动，前端 dev server 已关掉自动打开页面，启动后按终端打印的地址手工打开。

## 目录结构

```text
.
├── frontend/                 Vue 3 + Vite + TypeScript 前端
│   ├── src/views/WorkbenchView.vue|tsx  全部模块共享工作台
│   ├── src/data/modules.ts              18个业务模块配置
│   ├── src/api/              统一请求封装
│   └── vite.config.ts        dev server 配置（open: false）
├── backend/                  FastAPI（Python） 后端
│   ├── app/routers/resource.py  通用查询/导出/登记/动作接口
│   ├── app/services/<key>.py    每个模块独立领域逻辑
│   ├── app/services/base.py     共享服务骨架
│   └── app/store.py          内存数据仓库与示例数据
├── .gitignore
└── docker-compose.yml
```

## 启动

### 后端

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
./run.sh
```

健康检查：`curl http://127.0.0.1:8000/api/health`

### 前端

```bash
cd frontend
npm ci
npm run dev
```

前端默认监听 `http://127.0.0.1:5173/`，dev server 不会自动打开浏览器，
需要自己访问。`/api` 由 vite 代理到后端 `http://127.0.0.1:8000`。

## 业务模块

| 模块 | 目录 | 业务对象 | 主要字段 |
| --- | --- | --- | --- |
| 隐患点登记 | `hazard_point` | 隐患点 | 隐患点编号、灾害类型、地理位置 |
| 监测设备 | `monitor_device` | 仪器档案 | 设备编号、设备类型、安装位置 |
| 位移监测 | `displacement_data` | 位移数据 | 关联设备、水平位移、垂直位移 |
| 降雨记录 | `rainfall_record` | 降雨数据 | 监测站点、小时雨量、日累计雨量 |
| 巡查路线 | `patrol_route` | 巡查方案 | 路线名称、途经隐患点、巡查周期 |
| 现场检查 | `site_inspect` | 检查记录 | 检查隐患点、检查项目、检查结果 |
| 应急方案 | `emergency_plan` | 应急预案 | 方案名称、适用灾种、响应级别 |
| 疏散演练 | `evacuation_drill` | 演练记录 | 演练方案、演练区域、参与人数 |
| 预警发布 | `early_warning` | 预警信息 | 预警编号、隐患点、预警等级 |
| 避让搬迁 | `relocate_record` | 搬迁档案 | 隐患点、受威胁户数、受威胁人数 |
| 地质调查 | `geology_survey` | 调查报告 | 调查区域、地层岩性、构造特征 |
| 专家评审 | `expert_review` | 评审意见 | 评审项目、评审专家、评审意见 |
| 工程治理 | `engineering_treat` | 治理工程 | 关联隐患点、工程类型、承建单位 |
| 资金拨付 | `fund_allocate` | 资金台账 | 项目名称、资金来源、申请金额 |
| 无人机巡查 | `drone_survey` | 航拍任务 | 任务区域、飞行路线、拍摄分辨率 |
| 卫星InSAR | `satellite_insar` | 形变分析 | 分析区域、数据源、形变速率 |
| 科普宣传 | `public_education` | 宣传活动 | 活动主题、宣传形式、受众群体 |
| 值班安排 | `duty_schedule` | 值班记录 | 值班人员、值班时段、值班区域 |
| 现场复查交割单 | `recheck_sheet` | 现场复查交割单 | 检查编号、接班办理人、有效结果 |
| 复查办理流水 | `recheck_attempt` | 办理流水 | 流水编号、检查编号、账号、状态 |

## 交班签收与现场复查交割

未办复查通过「检查编号」把值班交班、现场复查交割单和现场检查串起来：

- 值班记录用 `关联检查编号` / `交接班编号`（如 `SH-937`）指向一份检查（如 `IN-451`）。
- 同一份检查只能有一张在办交割单；未办复查必须指定接班办理人和接班班组，
  或明确「留给原办理人」。
- 签收交班（`duty_schedule` 的「签收交班」）只对复查区域内的接班班组、接班办理人放行；
  相邻值班区域签到不会取得该检查的办理资格，失败尝试会以 `TX-xxx` 流水留痕。
- 现场检查入口先「确认领办」再「确认复查结果」；结果只能有效确认一次。
  回包延迟造成的多笔在途办理（如 `TX-890` 现场结果、`TX-891` 接班确认）在有效确认后
  其余作废。补交结果不得倒填为交班签发之前。
- 交班前已有效的检查与检查人可按交接班编号回查；已有效确认的检查不能再被冒作接班后完成。

对账接口（都在动态 `/{module}` 之前定义）：

| 接口 | 用途 |
| --- | --- |
| `GET /api/recheck/{检查编号}/reconcile` | 交割单、值班交班、流水、有效确认与资格 |
| `GET /api/recheck/{检查编号}/conflict` | 两个账号冲突时谁仍有资格、各自拿到了什么 |
| `GET /api/recheck/{检查编号}/records` | 打开原处理记录与补交记录 |
| `GET /api/recheck/handover/{交接班编号}` | 回查交班前已有效的检查和检查人 |

示例数据把 `SH-937` 的 `IN-451` 留在回包途中，`SH-938` 签收后由孙工进入现场检查办理，
可从值班交班与现场检查两个入口核对实际接手人和有效结果。
`backend/scripts/verify_recheck.py` 可对独立数据库跑完整核对。

## 约定

- 全部模块共享`frontend/src/views/WorkbenchView.vue|tsx`和一套资源路由。
- 各模块的校验和状态流转位于对应的服务文件中。
- 列表接口统一返回 `{ items, total, page, size }`，动作接口统一返回 `{ ok, message }`。
- 状态流转只允许在 `app/services` 里改，路由层不做业务判断。
