# 企业电商网店矩阵、竞品对标与跨境品牌审计（`estore-skill`）

面向渠道运营、消费品研究、跨境出海策略与商业尽调团队，基于公开电商网店、产品画像、在营/已下线店铺存续状态、商标 45 类防御概况及工商子公司架构，支持**单企业及集团运营主体核查**、**多企业电商横向对标（`--compare`）**与**全球跨境渠道及品牌保护深度审计（`--mode crossborder`）**三大场景，按场景精准输出内嵌 2x 高清图表的可编辑 Word 专报、多工作表 Excel 台账与结构化 `data.json`。

## 一句话安装

### 给智能体的一句话安装指引（旷湖 SKILL 平台）

将下方整段复制给你的 AI 智能体，仅替换最后一行的 Token 即可完成安装、配置并按需正式执行真实查询：

```text
请帮我安装并配置 estore-skill：
1. 阅读并遵循本 Skill 的 SKILL.md 与 README.md，仓库地址按网络环境二选一：
   国外环境：https://github.com/handaas/estore-skill
   国内环境：https://gitee.com/handaas/estore-skill
   按当前环境规范安装到实际包含 SKILL.md 的目录；保留已有配置，不默认全局注册。
2. 使用旷湖 SKILL 平台在线 MCP：配置 ESTORE_MCP_URL（默认地址 https://mcp.handaas.com/estore/estore_bigdata，平台返回地址优先）；不部署本地 MCP，不索要 INTEGRATOR_ID / SECRET_ID / SECRET_KEY。
3. 将下方提供的完整 ESTORE_MCP_TOKEN 仅作为本 Skill 专属环境变量 ESTORE_MCP_TOKEN 注入运行 Python 的进程，不要配置或复用其他共享或跨 Skill 令牌变量；环境变量必须真正到达该进程，原样保留逗号等字符，不拆分、不解码、不放进 URL、不手动加 Bearer，不写入仓库、README、SKILL.md、示例配置、报告或终端历史，也不回显 Token 或原始鉴权错误。
4. 按本指引正式执行真实查询：使用 collect_data.py --build 按业务场景生成 Word 专报（.docx）、Excel 台账（.xlsx）、结构化 data.json，并通过 verify_gate.py 完成交付质量验收。安装依赖后在 Skill 目录运行 scripts/install_charts.py 校验离线 ECharts（隔离网络可用 --from-dir 指定本地资源目录），生成离线图表需要 Node.js，Word 高清图谱嵌入需本机可用 Chromium / Chrome / Edge。
5. 仅返回脱敏结果：安装目录、服务连接与工具元数据状态、真实查询数据范围与交付文件路径；缺少地址或 Token 时明确指出缺失项。

ESTORE_MCP_TOKEN：<在此粘贴本人在旷湖 SKILL 平台获取的 estore-skill 专属完整 Token>
```

### 命令行手动安装与环境变量配置

```bash
python3 -m pip install -r estore-skill/requirements.txt
python3 estore-skill/scripts/install_charts.py

# （可选）配置远程在线 MCP 服务地址与专属令牌；未配置时自动连接本地 handaas-mcp-server
export ESTORE_MCP_URL="https://mcp.handaas.com/estore/estore_bigdata"
export ESTORE_MCP_TOKEN="<你的专属令牌>"
```

独立检出时从 Skill 根目录运行同一组命令，路径去掉前面的 `estore-skill/` 前缀即可。隔离网络可用 `python3 scripts/install_charts.py --from-dir <本地图表资源目录>` 校验并安装 ECharts 及许可证；图表生成和成品查看均支持离线。

> **令牌安全提示**：专属 `ESTORE_MCP_TOKEN` 由你妥善保管，仅通过受控环境变量或客户端密钥设置注入，**切勿提交到 Git 代码仓库、写入 URL、日志或对话记录中**；如发生泄露请立即轮换。

## 运行环境与接入说明

- **运行依赖**：Python 3.10+（核心依赖见 [requirements.txt](requirements.txt)）；Node.js（推荐当前 LTS，用于本地 ECharts 静态 SVG 预渲染及 HTML 内联脚本校验；查看已生成成品无需 Node.js）；Word 专报依赖 `python-docx` 与 `Pillow`（本地生成 A4 场景封面插图），2x 高清图表通过 Playwright Chromium 或本机 Chrome / Edge 确定性软件渲染；若尚未安装浏览器，可执行 `python3 -m playwright install chromium`。
- **远程在线接入（推荐）**：在运行 Python 的进程中注入 `ESTORE_MCP_URL` 与 `ESTORE_MCP_TOKEN`；客户端直接读取进程环境变量，不从 Skill 目录配置文件读取密钥。接入后可运行 `python3 scripts/validate_config.py --allow-placeholders` 与 `python3 scripts/mcp_client.py ping` 核验连通与工具元数据。
- **本地 STDIO 联调（可选）**：未配置远程 URL 时，通过 `scripts/mcp_server_wrapper.py` 自动拉起相邻仓库 `handaas-mcp-server` 下的专属服务；网关凭据保留在服务端 `.env` 中（可用 `HANDAAS_MCP_SERVER_ROOT` 与 `HANDAAS_UNIFIED_ENV` 指定路径），本 Skill 不读取、不复制、不打印密钥。
- **查询边界与质量口径**：传入 `--dry-run` 仅使用离线样例验证链路、不消耗接口额度；省略 `--dry-run` 且连接配置就绪时将发起真实业务查询。所有示例命令中的 `output/` 路径均为本机输出目录，不包含在远端 Git 仓库中；`data.json` 在 `data_source.quality_report` 中分列章节覆盖率（`section_coverage_pct`）、各范围明细覆盖（`detail_coverage`）与字段完整率（`field_completeness`），并在 `data_source.call_usage` 记录调用统计与 `BILLING_UNKNOWN` 保护状态。
- **Word 跨平台版式与零截断门禁**：Word 专报采用场景化 A4 全出血封面、跨平台无衬线字体回退链（`微软雅黑` → `PingFang SC` / `Noto Sans CJK SC`，避免 macOS/Linux 字体变形）与分句完整性保护；每次构建由 `scripts/verify_gate.py` 自动核验文件组合、图文一致、括号闭合、无截断残尾与零内部工程术语泄露。

## 使用方法

### 1. 单企业及集团运营子公司网店盘点（Word + Excel + data.json）

```bash
python3 estore-skill/scripts/collect_data.py \
  --enterprise "小米科技有限责任公司" \
  --include-subsidiaries \
  --output-dir estore-skill/output/estore_xiaomi \
  --build
```

### 2. 多企业电商渠道与出海实力横向对标（Word + data.json）

```bash
python3 estore-skill/scripts/collect_data.py \
  --compare "安克创新科技股份有限公司,深圳市绿联科技股份有限公司" \
  --output-dir estore-skill/output/estore_compare_anker_ugreen \
  --build
```

### 3. 全球跨境电商渠道与 45 类品牌保护深度审计（Word + Excel + data.json）

```bash
python3 estore-skill/scripts/collect_data.py \
  --enterprise "安克创新科技股份有限公司" \
  --mode crossborder \
  --output-dir estore-skill/output/estore_crossborder_anker \
  --build
```

### 4. 离线样例快速验证（支持全部模式）

```bash
python3 estore-skill/scripts/collect_data.py \
  --enterprise "示例科技有限责任公司" --dry-run \
  --output-dir estore-skill/output/dry_demo --build
```

### 5. 重编译与交付质量检查

```bash
python3 estore-skill/scripts/build_deliverables.py \
  --input estore-skill/output/estore_compare_anker_ugreen/data.json \
  --output-dir estore-skill/output/estore_compare_anker_ugreen
python3 estore-skill/scripts/verify_gate.py estore-skill/output/estore_compare_anker_ugreen
```

## 最终交付物清单（按场景自适应）

全场景严格按确认交付矩阵输出（Word 专报内全部高清 2x 图表均经内存矢量光栅化嵌入）。Word 专报统一采用独立 A4 报告封面（首页隐藏页眉页脚，采用场景插图）、中文字体使用微软雅黑，语言设为 `zh-CN`、顶部「数据洞察」及文末两个附录（`附录一：口径与边界` + `附录二：指标口径与专业术语注释`），并由 `verify_gate.py` 执行交付质量校验：

| 场景模式 | 可编辑 Word 专报 | Excel 台账 | 结构化数据 |
| --- | --- | --- | --- |
| 多企竞品对标（`compare`） | `电商网店竞品横向对标专报_<主体>.docx` | — | `data.json` |
| 全球跨境审计（`crossborder`） | `跨境电商与品牌保护深度审计专报_<主体>.docx` | `跨境电商与品牌保护审计台账_<主体>.xlsx` (6 Sheet) | `data.json` |
| 单企网店核查（`enterprise` / 默认） | `网店渠道生态与生命周期专报_<主体>.docx` | `网店渠道矩阵与核验台账_<主体>.xlsx` (5–6 Sheet) | `data.json` |

### 快速查看示例交付物

全部业务场景示例成品已整理在 [examples/README.md](examples/README.md)，点击下方链接可直接快速查看：

| 示例场景 | 模式 | 快速查看 |
| --- | --- | --- |
| 安克 vs 绿联 · 电商渠道与出海实力横向对标 | `compare` | [Word](examples/estore_compare_anker_ugreen/电商网店竞品横向对标专报_安克_vs_绿联.docx) · [JSON](examples/estore_compare_anker_ugreen/data.json) · [说明](examples/estore_compare_anker_ugreen/README.md) |
| 安克创新科技股份有限公司 · 全球跨境电商渠道与品牌保护深度审计 | `crossborder` | [Word](examples/estore_crossborder_anker/跨境电商与品牌保护深度审计专报_安克创新科技股份有限公司.docx) · [Excel](examples/estore_crossborder_anker/跨境电商与品牌保护审计台账_安克创新科技股份有限公司.xlsx) · [JSON](examples/estore_crossborder_anker/data.json) · [说明](examples/estore_crossborder_anker/README.md) |
| 小米科技有限责任公司 网店大数据报告 | `enterprise` | [Word](examples/estore_xiaomi/网店渠道生态与生命周期专报_小米科技有限责任公司.docx) · [Excel](examples/estore_xiaomi/网店渠道矩阵与核验台账_小米科技有限责任公司.xlsx) · [JSON](examples/estore_xiaomi/data.json) · [说明](examples/estore_xiaomi/README.md) |

## 目录结构与延伸阅读

```text
estore-skill/
├── README.md                      # 安装、配置与使用指南
├── PRODUCT_README.md              # 面向业务用户的产品介绍与场景说明
├── SKILL.md                       # 智能体使用契约、场景路由与写作规范
├── requirements.txt               # 本 Skill 独立运行依赖
├── agents/openai.yaml             # 智能体元数据定义
├── assets/config.example.json     # 脱敏示例配置
├── examples/                      # 业务场景示例交付物与说明（见 examples/README.md）
├── references/
│   ├── deliverable-spec.md        # 交付物规格说明
│   └── mcp-tools-reference.md     # MCP 工具参考 — estore-mcp-server
└── scripts/
    ├── collect_data.py            # 数据采集、清洗、建模与 data.json 生成
    ├── build_deliverables.py      # 按场景清单离线编译交付物
    ├── verify_gate.py             # 交付物结构、图文、零截断与防泄露门禁
    ├── install_charts.py          # 离线 ECharts 校验与安装
    ├── mcp_client.py              # 专属单域 MCP 客户端
    ├── validate_config.py         # 环境与配置自检
    └── mcp_server_wrapper.py      # 本地 STDIO 服务安全启动器
```

- [使用流程、意图路由与执行契约（SKILL.md）](SKILL.md)
- [产品介绍与业务场景说明（PRODUCT_README.md）](PRODUCT_README.md)
- [业务场景示例交付物总览（examples/README.md）](examples/README.md)
- [交付物规格说明（`estore-skill`）](references/deliverable-spec.md)
- [MCP 工具参考 — estore-mcp-server](references/mcp-tools-reference.md)
