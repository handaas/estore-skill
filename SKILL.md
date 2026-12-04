---
name: estore-report
description: Use for generating a professional e-store big-data report (网店大数据报告) from the HandaaS estore MCP — covering 国内外网店概况、电商产品画像、电商店铺信息. Trigger when users ask for “网店大数据报告”, “网店分析报告”, “电商分析报告”, “查一家公司的网店”, “网店概况”, “电商产品画像”, “电商店铺信息”, or “企业网店画像”. Infer the canonical enterprise name (auto-fuzzy-completing a keyword), pick the right MCP tools, and produce HTML + Markdown + JSON reports automatically. MCP 服务名称触发词：电商运营数据。
---

# 网店大数据报告

## 用户契约

把“网店大数据报告”作为面向用户的调用短语。`estore-report` 仅为内部包名。

当本 skill 处于激活状态：

1. 不要向用户索要 product_id、MCP 工具名、API 字段、内部参数或凭证信息；只接受企业名称、统一社会信用代码、注册号或企业 ID。
2. 接受自然目标，例如“查一下某某公司的网店”“分析这家企业的电商布局”“给我一份某某公司的网店概况报告”“看看这家公司有哪些电商店铺”。
3. 当用户只给关键词时，自动调用关键词模糊查询补全企业全称，再查网店维度。
4. 优先使用 MCP 连接（`ESTORE_MCP_URL` Remote MCP 或本地 `handaas-mcp-server/estore-mcp-server`）；不要让用户处理签名或凭证。
5. 同时产出 HTML（可分享交付）、Markdown（知识库 / wiki）、JSON（系统集成）三类产物。
6. 报告正文必须是专业研究报告风格：只见网店事实与结构化数据，绝不出现工具名、入参、product_id、内部字段或空表。
7. 绝不打印 `secret_id`、`secret_key`、签名、token 或原始签名请求。
8. 默认 dry-run；真实付费 / 凭证调用需用户明确要求且 MCP 连接配置完整。
9. 数据为空时明确说明数据范围 / 口径，不渲染空表、不臆造事实。


- MCP 返回的嵌套 JSON 字符串（如金额 `{"coinType":"人民币","value":430000000.0}`、地址 `{"city":"杭州市",...}`）必须解析为可读文本（如"4.30 亿 人民币"、"浙江省杭州市"），绝不在报告正文、表格或指标中输出原始 JSON 字符串。
- 报告所有章节标题、指标卡标签必须用中文；`core_analysis.sections` 的 `title` 字段必须中文，不可显示英文 key（如 `holders`、`investments`）。
- 指标值必须可读化：金额格式为"X 亿/万 + 币种"，地址拼接省市区，比率显示百分号。详见 `references/report-output.md` 的「数据格式约束」。

## 分析前需求澄清（表单点选，内置猜想）

当用户的电商/网店调研未明确是否核验独立站、累计销量或跨工商剥离异名经销主体时，**在真实查询前**使用点选表单（`ask_question`）快速确认，AI 自动将最佳猜想置顶为 `(推荐)`：

1. **核心分析意图**（单选）：`全渠道店铺归属剥离 + 独立站与商标底座深度核验（推荐）` / `仅摸底国内外网店概况与在营店铺明细` / `跨境 DTC 独立站与出海渠道专题`
2. **扩展销量/独立站与跨源穿透开关**（单选）：`全开：累计销量/独立站扩展 + L4 跨工商子公司股权与商标穿透（推荐，默认）` / `保留扩展模块、关闭 L4 跨源穿透（--no-deep-probe）` / `基础极简模式（--basic-only --no-deep-probe，关闭模块彻底隐藏）`

> **跳过规则**：若用户指令已明确分析范围或参数开关，直接执行不重复弹窗。**未选即隐藏铁律**：传入 `--basic-only` 时彻底隐藏“累计销量与独立站”Sheet 与独立站 HTML 卡片；传入 `--no-deep-probe` 时彻底隐藏 L4 跨源核验表，零空壳残留。

- **采样分页预算（单选，按需控制计费与统计置信度）**：`快速 1 页（默认初筛，--max-pages 1）` / `标准 5 页（推荐，兼顾复购/分布规律与成本，--max-pages 5）` / `深度 20 页（全量深挖，--max-pages 20）`。若单页截断样本 `< 30` 条，结论引擎自动将明细级发现标注为「样本观察」并在摘要提示扩页建议。

## MCP 回数第一步：数据质检与清洗加工（强制）

MCP 返回关联网店明细及累计销量/独立站扩展数据后，**第一步必须执行 `scripts/estore_hygiene.py`**（`clean_estore_payload` + `summarize_hygiene`）：
1. 按“店铺名 + 所属企业 + 平台”精确去重（保留同名跨平台独立店铺）；
2. 标准化开店日期，检测并标注评分越界、负值销量/粉丝等异常指标；
3. 将清洗统计写入 `data_source.data_hygiene`，在此之上开展 L3 自营/异名主体剥离与 L4 子公司股权穿透。

## 付费调用纪律（先规划后查询）

每次真实调用均按接口计费，必须先规划再查询，不得默认全量拉取：

1. 每一次业务 / 工具调用都可能收费。想算 total / 页数不是无限制取全量的授权。
2. 调用前先推导：需要哪些结论、需要哪些数据维度、工具与参数计划与最大调用预算。total 未知时，第一个必要调用同时完成 total 发现并直接作为报告数据，绝不为此多付一次（首屏响应必须复用，不重复拉取）。
3. 优先用统计 / 画像 / 聚合接口回答能回答的问题（网店概况、产品画像优先）；明细接口仅取结论、图表、代表性记录所需的行数。只有用户明确要全面报告时才跑全面管线，绝不因为工具存在就全部调用。
4. 取得所需证据 / 样本即停，且不超出显式预算。更多调用必须有“缺失结论”的正当理由，不能只为填满章节。不得用样本分布冒充全量结论。
5. 复用当前任务 / 报告内的相同请求（含首屏规划数据）；不要为渲染重跑 compose/MCP，用已保存 JSON 本地重渲染。不自动重试、不重复拉取同一维度、不并行独立拉取相同数据。任何补充查询必须先列缺口并复用已返回记录。
6. 网店概况、产品画像、店铺信息三个明细 / 画像工具在 schema 中均无 `pageIndex` / `pageSize` 参数：每次调用返回的单一响应就是该接口的原生返回，绝不追加分页参数，也不把响应宣称成超出该响应范围的上游全量枚举。只有 `estore_bigdata_fuzzy_search` 支持 `pageIndex`（从 1 起）/ `pageSize`（≤50），且仅用于企业全称补全（`pageSize: 1` 探测；多候选时停止并让用户澄清，绝不翻页枚举候选）。
7. 预算不足以支撑用户要求的关键结论时：先说明证据缺口与预计需要追加的调用数，再请求扩大授权；不静默降级结论，也不擅自扩大计费范围。

本 skill 单报告内各工具调用天然互不相同（三个详情 / 画像工具为不同产品，模糊探针仅一次），不存在可去重的相同请求；但绝不因渲染重跑 compose/MCP，一律用已保存 JSON 本地重渲染，也不自动重试或重复拉取同一维度。

## MCP 服务入口

- MCP 服务当前名称：电商运营数据（连接仍使用原服务目录标识）。

- 上游 MCP 项目：`handaas-mcp-server/estore-mcp-server`（位于 `HANDAAS_MCP_SERVER_ROOT` 或本仓库同级目录）。
- Remote MCP：设置环境变量 `ESTORE_MCP_URL`（streamable-http），可选 `ESTORE_MCP_TOKEN`。
- 本地 MCP：设置 `HANDAAS_MCP_SERVER_ROOT` 指向 `handaas-mcp-server` 仓库根目录；该 server 自己的 `.env` 提供 `INTEGRATOR_ID` / `SECRET_ID` / `SECRET_KEY`。
- 首次真实查询前，运行 `scripts/mcp_client.py ping` 与 `scripts/mcp_client.py list-tools` 验证连通。

## 按需加载 references

- 不清楚该 MCP 有哪些工具、参数、返回字段、何时调用：`references/mcp-tools-reference.md`。
- 报告结构、章节、质量底线、渲染工作流：`references/report-output.md`。

## 意图路由

| 用户意图 | 内部工作流 |
| --- | --- |
| 查一家公司的全维度网店报告 | 调网店概况 + 产品画像 + 店铺信息组装全量报告；`compose_report.py --enterprise ...` |
| 只要网店概况 / 平台覆盖 | 仅调 `estore_bigdata_global_online_store_profile` |
| 看电商产品 / 热销单品 / 价格带 | 调 `estore_bigdata_ecommerce_product_profile` |
| 看电商店铺明细 / 开店时间 | 调 `estore_bigdata_ecommerce_store_info` |
| 只给关键词（不是全称） | 先 `estore_bigdata_fuzzy_search` 补全全称，再查网店维度 |
| 只要 JSON / 只要 HTML / 只要 Markdown | 用 `--output`（JSON）或 `--report-output`（HTML+MD），或 `render_report.py` 重渲染 |
| 连接 / 工具不存在 / 传参错误 | `mcp_client.py ping` / `list-tools` 排查；报脱敏后的缺失项 |

## Golden path for 网店大数据报告

1. **解析企业全称**：若输入含“公司/集团/有限/院/厂/中心/事务所/合作社/合伙”等后缀视为全称；否则调 `estore_bigdata_fuzzy_search`（`pageSize: 1` 探测）补全全称；多候选时不静默选首条，停止并让用户澄清。模糊查询仅用于全称补全，绝不翻页枚举。
2. **调用网店工具**（入参均为 `matchKeyword`（企业全称）+ `keywordType`）：`estore_bigdata_global_online_store_profile`（网店概况）、`estore_bigdata_ecommerce_product_profile`（产品画像）、`estore_bigdata_ecommerce_store_info`（店铺信息）。三工具 schema 均无 `pageIndex` / `pageSize`，单一响应即接口原生返回：不追加分页参数、不翻页，也不宣称超出该响应的全量枚举。
3. **组装统一报告**：核心分析含网店概况（KV）、电商产品画像（表或 KV）、电商店铺信息（表或 KV）。
4. **渲染三件套**：`compose_report.py --enterprise ... --output ... --report-output ...` 直接产出 JSON + HTML + Markdown；或 `render_report.py --input ... --output ...` 重渲染。
5. **返回路径**：返回 JSON、HTML、Markdown 文件路径，以及企业全称映射与数据口径。

- **渲染前置检查**：执行会产出含图表 HTML / PDF 的报告命令前，先验证 `node --version` 与本 skill 自带 `assets/vendor/echarts.min.js` 存在；内嵌静态 SVG 的生成需要 Node.js（推荐当前 LTS，无需 npm 包），缺失时报告生成明确报错。查看已生成的 HTML 与 Markdown 输出不需要 Node。

## 脚本速查
以下采集示例只生成待审校草稿（`data_source.semantic_review.status=pending`）；最终报告须按上方门禁用 `review_report.py` 生成。

```bash
# 校验连接配置（脱敏）
python scripts/validate_config.py --allow-placeholders

# 连通性自测
python scripts/mcp_client.py ping
python scripts/mcp_client.py list-tools

# 干跑（不调真实 API，用样例数据组装报告骨架）
python scripts/compose_report.py \
  --enterprise "示例科技有限公司" \
  --dry-run \
  --output output/estore.json \
  --report-output output/estore.html

# 真实查询 + 渲染（需 MCP 连接就绪）
python scripts/compose_report.py \
  --enterprise "示例科技有限公司" \
  --output output/estore.json \
  --report-output output/estore.html

# 手动调单个工具
python scripts/mcp_client.py call-tool \
  --tool estore_bigdata_global_online_store_profile \
  --arguments-json '{"matchKeyword": "示例科技有限公司", "keywordType": "name"}'

# 重渲染已有 JSON
python scripts/render_report.py --input output/estore.json --output output/estore.html
python scripts/render_report.py --input output/estore.json --output output/estore.md
```

## 输出字段

- `subject`：企业全称、匹配关键词、主体类型、是否自动补全。
- `abstract` / `summary`：封面摘要与详细摘要。
- `metrics`：画像接口实际返回时展示网店总数、覆盖平台、国内/海外网店数和产品数；店铺信息接口只展示“当前响应关联网店明细”，不得回填全量网店规模（schema 无分页参数，单一响应即原生返回）。
- `caliber`：匹配对象、匹配方式、数据范围、产品、局限。
- `core_analysis`：网店概况（KV）、电商产品画像（表或 KV）、电商店铺信息（表或 KV）。
- `representative_records`：代表性店铺 / 产品记录。
- `insights`：结构化解读（网店规模 / 平台覆盖 / 产品画像 / 店铺布局）。
- `data_source`：MCP server、数据产品、生成时间、是否 dry-run。

## 内容整理与交付审校

生成后按“原始值 → 规范标签 → 证据位置”逐项整理，保留原始值供核对。`subject.keywordType`、`subject.matchKeyword` 等机器字段保留在 JSON 供系统集成，只从 caliber / 正文可见文本中移除内部代码：

1. **平台 ≠ 渠道类型**：`天猫/淘宝/京东/苏宁/1688` 是平台；`直播店/直播/短视频` 是渠道类型，单列且不计入平台数。平台清单只代表“上游出现过”，不能推店铺数、销量份额或 CR2。
2. **链接交叉核验**：店铺平台必须与链接域名核对。`taobao.com` 店铺标成“天猫”时保留原值并标注“待核实”，不静默改写；无法从域名识别时标“待核实”。同名店铺在不同平台不算重复，平台列用于消歧。
3. **三套店铺/商品口径分开**：`网店总数`（画像）、`产品画像店铺数`、`关联网店当前样本`，以及 `网店概况商品数`、`产品画像在售商品数` 属于不同产品总体；不互相补齐、不相除、不把样本当全量。
4. **类目清洗**：类目列表中的 `150200元` 等价格/纯数字片段标为“疑似价格值”并剔除展示，类目总数仍按上游清单条数；截断处保留 `…`，不补造类目。
5. **数值与状态**：好评率保留原精度转百分比（`0.98275864` → `98.275864%`），评分标“满分制未说明”，销售额标“上游原值、币种单位未声明”，`0` 不等同缺失；在营/已下线只做当前样本状态统计，不推算全量比例。
6. **交付前自检**：删除“评分高=复购高”“CR2 偏高”等无数据支撑的营销式结论；正文不出现 `keywordType` 等内部参数。

离线复核已有 JSON（不调用 MCP）：`python scripts/estore_content_review.py --input <report.json> --out-dir <dir>`；纯函数为 `estore_content_review.apply_content_review(report)`。

<!-- DOMAIN_DELIVERABLES_SKILL_DOC -->
### 领域原生高价值交付物（Deliverables）

当传入 `--output` 或 `--report-output` 时，采集草稿与 `review_report.py` 终稿会在同目录自动生成下列领域原生交付物（写入 `payload["deliverables"]`）：

- `网店渠道矩阵与核验台账_<主体>.xlsx`（``xlsx``）：多 Sheet 网店台账（网店矩阵总览 / 平台分布与评分 / 关联网店明细 / 累计销量与独立站 / 归属剥离与跨源核验；关闭 `--basic-only` 自动隐藏累计销量与独立站 Sheet，关闭 `--no-deep-probe` 自动隐藏 L4 跨源核验表）
- `网店渠道生态与运营看板_<主体>.html`（``board_html``）：纯离线交互网店渠道生态与运营看板（含清洗状态条、L3 归属剥离/关店率研判、可选独立站与 L4 跨工商/商标穿透 + 静态 `<svg>` 保底），零外部 CDN

- **控制参数**：`--no-deliverables` 跳过扩展交付物；`--basic-only` 关闭累计销量与独立站扩展并隐藏对应板块；`--probe-top N`（默认 10）与 `--no-deep-probe` 控制 L4 跨工商/商标穿透（关闭即隐藏）。
- **反幻觉边界**：店铺销量与累计销量严格限定于平台已披露店铺/分页样本窗口，禁止加总外推为全公司营收或全网 GMV。

若 API 调用失败，明确报出缺失的配置 / 缺失的工具 / MCP 错误 / 参数校验错误 / 上游网络错误，给出 dry-run 命令或配置步骤，绝不暴露密钥。

### 草稿 → AI 审校 → 最终交付

1. **采集一次，只出草稿**：本 Skill 的采集脚本（`compose_report.py` 或 `compose_fusion_report.py`，以脚本速查为准）在正常生成和 `--dry-run` 时都于写盘前标记 `data_source.semantic_review.status=pending`，产出 `output/draft.json` 与 `output/draft.html`/`draft.md`。后两者只是预览，不能交付；`apply_content_review`、`organize_report` 等确定性整理不等于实际 AI 审校。
2. **实际阅读再判断**：当前 AI 智能体打开 draft，逐项阅读 `subject`、`core_analysis`、`metrics`、`caliber`、`analysis_request`、`data_source`，按含义做标准化归类、3–5 句三层摘要和有证据的洞察；只引用本报告实际存在的 JSON Pointer，数字逐字取自所引 values，保留否定、最高/至少/至多、试用期/转正后、仅限/部分、疑似/待定/已失效等限定；无数据不生成事实或业务判断。
3. **准备审校请求**：`python scripts/review_report.py --input output/draft.json --request output/review-request.json`。该命令只读草稿，不调用 MCP、外部模型 API，也不新增查询。
4. **写回实际判断**：按请求的 `response_fields` 将逐句摘要、标准化和含 evidence 的洞察写入 `output/ai-review.json`；`source_sha256` 必须与请求一致。字段与 JSON Pointer 规则见 `references/report-output.md`。
5. **应用并核对成品**：`python scripts/review_report.py --input output/draft.json --review output/ai-review.json --output output/final/report.json --report-output output/final/report.html`；核对最终 JSON、HTML、Markdown（目录、图表、空章节）后才交付。不得停在审校请求文件，也不得另存手工润色件冒充最终报告。
6. **展示纪律**：空板块连标题和目录一起隐藏；真实 `0`/`False` 原样保留；失败或未查询只在口径限制中简述，不补 0、不推断“无风险”或“无数据”。空维度只影响展示，不从 `quality_report` 分母抹去未覆盖维度；AI 标准化/摘要是解释视图，不新增数据来源或源数据覆盖率。
