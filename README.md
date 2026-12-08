# 企业电商网店矩阵与运营主体核查（`estore-skill`）

面向渠道运营、消费品研究与背调人员，盘点企业在国内外主流电商平台的网店分布、评分、类目与独立站信息，并支持集团母公司自动或按需补充核心电商运营子公司网店（按 `所属主体` 分列），输出交互网页看板、A4 PDF 报告、Excel 核验台账、文字速报与 `data.json`。

## 一句话安装

```bash
pip install -r estore-skill/requirements.txt

# （可选）配置远端网店 MCP 服务地址与令牌；未配置时自动连接本地 handaas-mcp-server
export ESTORE_MCP_URL="https://mcp.handaas.com/estore/estore_bigdata"
export ESTORE_MCP_TOKEN="<你的专属令牌>"
```

> **令牌安全提示**：专属 `ESTORE_MCP_TOKEN` 由你妥善保管，仅通过受控环境变量或客户端密钥设置注入，请勿写入 URL、代码仓库、日志或对话记录中，如发生泄露请立即轮换。

## 使用方法

### 1. 离线样例快速验证

```bash
python3 estore-skill/scripts/collect_data.py \
  --enterprise "示例科技有限责任公司" --dry-run \
  --output-dir estore-skill/output/v2/dry_demo --build
```

### 2. 企业及集团运营子公司网店盘点

```bash
python3 estore-skill/scripts/collect_data.py \
  --enterprise "小米科技有限责任公司" \
  --include-subsidiaries \
  --output-dir estore-skill/output/v2/estore_case \
  --build --pdf
```

### 3. 交付质量检查

```bash
python3 estore-skill/scripts/verify_gate.py --dir estore-skill/output/v2/estore_case
```
