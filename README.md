# 智码云 SmartCode

**代码仓库**：[https://github.com/zhangmuchangqing/qr-web](https://github.com/zhangmuchangqing/qr-web)

> 以二维码为业务入口的数字化运营平台 —— 生成、内容发布、表单采集、业务管理与数据分析一体。

用户扫一次二维码，可以打开一张会持续更新的内容页、填写一张表单、提交一次巡检或报修，也可以被纳入资产台账。平台把这些动作串起来：**创建 → 配置 → 发布 → 扫码交互 → 数据沉淀 → 分析**。

## 功能模块

### 1. 工作台 `/dashboard`
数量概览（二维码 / 扫码 / 表单 / 工单）、最近创建、最近动态、待处理任务、异常提醒与快捷入口。

### 2. 二维码 `/codes`
- 静态码：二维码直接编码目标内容，生成后内容固定。
- 活码：二维码指向平台地址，图案不变、内容可随时修改。
- 列表支持按类型 / 状态 / 关键词筛选、分页、查看详情、修改标题、修改状态、删除（软删除可恢复）。
- 详情包含二维码预览、扫码次数、状态切换与完整动态记录。

### 3. 应用搭建 `/applications`
- **内容编辑器**：为活码配置展示内容，支持标题、段落、图片、视频、文件、外链、表格、分隔线、联系方式、表单、状态、操作面板共 13 种模块；支持增删、排序、草稿与发布，发布后扫码页立即生效。
- **表单**：16 种字段类型（文本、多行文本、数字、单选、多选、下拉、日期、时间、日期时间、图片、文件、拍照、手机号、邮箱、地理位置、手写签名），支持必填与排序；表单与二维码多对多关联。
- **状态管理**：可自定义状态与语义色，状态变更写入动态记录。
- **动态数据**：每个二维码独立的时间线，记录创建、内容发布、状态更新、表单提交、管理操作等。

### 4. 业务管理 `/business`
资产、巡检计划、工单与表单的统一视图，围绕二维码沉淀业务数据。后端能力由 `routes/asset.py`、`routes/inspection.py`、`routes/workorder.py` 提供。

### 5. 数据中心 `/analytics`
扫码次数与趋势、二维码使用排行、状态分布、表单提交、工单状态、巡检结果；支持 7 / 30 / 90 天区间，支持导出 CSV。所有统计来自数据库真实记录。

### 6. 团队协作 `/team`
成员与角色一览、部门结构、操作日志。RBAC 权限模型保持不变，支持超级管理员 / 组织管理员 / 编辑 / 查看者四种角色。

### 7. 系统设置 `/settings`
个人资料、浅色 / 深色主题、四语言切换（中 / 英 / 日 / 韩）、开放接口入口、退出登录。

### 8. 生成器 `/generator`
左侧配置、右侧实时预览。支持 10 种内容类型与全部渲染选项（纠错级别、前景 / 背景色、码点形状、尺寸、边距、Logo、透明背景），可导出 PNG / SVG / PDF。

### 9. 手机扫码页 `/p/<short_code>`
移动端优先的公开页面：内容模块、状态展示、表单填写、最近记录；适配 375 / 390 / 430 宽度，按钮与输入框满足触控尺寸。

### 10. 标签打印 `/labels`
按纸张尺寸与页边距排版二维码标签，可设置列数、间距、二维码尺寸、标题与编号显示，一次导出多页 PDF。

## 二维码内核 qrkit

`routes/qrkit/` 是独立的生成内核，与业务解耦：

| 层 | 职责 |
| --- | --- |
| `types.py` | 类型注册表 + 规范编码与校验 |
| `render.py` | PNG / SVG / PDF 渲染、Logo 叠加、透明背景 |
| `api.py` | `GET /api/qr/types`、`POST /api/qr/generate`、`POST /api/qr/batch` |

支持 10 种内容类型：

| 类型 | 主要字段 | 输出 |
| --- | --- | --- |
| `url` | url | 网址（缺协议自动补 https） |
| `text` | text | 纯文本 |
| `email` | email、subject、body | `mailto:` 链接 |
| `vcard` | name、phone、email、company、title | vCard 3.0 |
| `wifi` | ssid、password、security、hidden | `WIFI:` 配置串 |
| `sms` | phone、body | `SMSTO:` |
| `tel` | phone | `tel:` |
| `geo` | lat、lng | `geo:` |
| `event` | summary、start、end、location、description | iCalendar VEVENT |
| `app` | platform、identifier | App Store / Google Play / 直链 |

WiFi、vCard、iCal 均按规范转义特殊字符，避免「生成成功却扫不出」。

渲染选项：`error_correction`（L/M/Q/H）、`fill_color`、`back_color`、`style`（square / rounded）、`size`（64–4096）、`box_size`、`border`、`logo`（data URI，白底圆角叠加）、`transparent_bg`。

新增一种类型只需在 `types.py` 里注册一个类，核心代码无需改动。

## 快速开始

```bash
# 依赖：Python 3.9+（建议 3.12）
pip install -r requirements.txt
python app.py          # 默认 0.0.0.0:5000
```

打开 `http://127.0.0.1:5000/` 即直接进入工作台。

> 产品为**免登录纯工具模式**：所有访客自动使用同一个默认工作区，无需注册登录；数据为公开共享，请勿在此存放敏感信息。

调试模式：`FLASK_DEBUG=1 python app.py`。

## 配置

通过环境变量配置（均带有合理默认值）：

| 变量 | 说明 | 默认值 |
| --- | --- | --- |
| `SMARTCODE_SECRET_KEY` | Flask 会话签名密钥（生产必须设置） | 启动时随机生成 |
| `FLASK_DEBUG` | 调试模式（`1` 开启） | `0` |
| `SMARTCODE_DATABASE` | 数据库文件路径 | `data/smartcode.db` |
| `SMARTCODE_UPLOAD_FOLDER` | 上传目录 | `uploads` |
| `SMARTCODE_MAX_FILE_SIZE` | 上传文件大小上限（字节） | `524288000`（500MB） |
| `BASE_URL` | 站点基础地址（生成短链用） | `http://localhost:5000` |

## 目录结构

```
qr-analysis/
  app.py               应用入口：蓝图注册、全局 CSRF、安全响应头、错误处理
  db_schema.py         数据库建表与迁移（可重复执行）
  backend_i18n.py      多语言资源
  requirements.txt     依赖清单
  routes/
    shared.py          公共配置、数据库、日志、配额、二维码旧引擎
    qrkit/             二维码生成内核（types / render / api）
    product.py         产品层：七个模块的页面与 /api/product/* 接口
    qr_management.py   活码、扫码跳转、标签、生命周期
    form.py            表单与提交记录
    asset.py           资产
    inspection.py      巡检
    workorder.py       工单
    department.py      组织架构
    notification.py    通知与 Webhook
    workflow.py        工作流引擎
    subscription.py    套餐与计费
    open_api.py        开放平台（API Key / JWT / OAuth2）
    file_mgr.py        文件管理
    admin*.py          管理后台
  templates/
    ui/                七个模块的页面（base / dashboard / codes / applications / business /
                       analytics / team / settings / labels / scan）
    qr_generator.html  二维码生成器页面
    其他页面           首页、场景、模板中心、我的空间等
  static/
    ui/                产品界面样式与各页面脚本（ui.css / ui.js / 各页面 .js）
    其他资源           生成器、首页、模板中心等样式与脚本
  tests/
    test_qrkit.py      生成内核单元测试（22 用例）
    test_product.py    产品层接口集成测试
  data/                SQLite 数据库文件
  uploads/             上传文件目录
```

## 接口速览

| 类别 | 端点 |
| --- | --- |
| 生成内核 | `/api/qr/types` `GET`、`/api/qr/generate` `POST`、`/api/qr/batch` `POST` |
| 工作台 | `/api/product/overview` |
| 二维码 | `/api/product/codes`、`/api/product/codes/<id>`、`/api/product/codes/<id>/content`、`/api/product/codes/<id>/status`、`/api/product/codes/<id>/timeline` |
| 表单 | `/api/product/forms`、`/api/product/forms/<id>/submissions` |
| 状态 | `/api/product/statuses`、`/api/product/statuses/<id>` |
| 数据中心 | `/api/product/analytics?days=7` |
| 业务管理 | `/api/product/business` |
| 团队 | `/api/product/team` |
| 标签打印 | `/api/product/labels/pdf` |
| 批量生码 | `/api/product/batch/preview`、`/api/product/batch/create` |
| 公开扫码 | `/p/<short_code>`、`/api/product/public/<short_code>`、`/api/product/public/<short_code>/submit` |

原有业务接口（`/api/qrcodes/*`、`/api/forms/*`、`/api/assets/*`、`/api/workorders/*`、`/api/inspection/*`、`/api/org/*`、`/api/notifications/*`、`/openapi/v1/*` 等）全部保留，参数与返回结构未做破坏性修改。

## 安全

- 全局 CSRF 校验：状态变更请求需带 `X-CSRFToken`（`csrf.js` 自动附加）。豁免范围保持原样，仅 `/api/qr/` 前缀。
- 扫码页的表单提交复用会话 CSRF 令牌，公开访问不绕过校验。
- 会话 Cookie 设置 `HttpOnly` / `SameSite=Lax`，非本地环境启用 `Secure`。
- 统一安全响应头（`X-Content-Type-Options`、`X-Frame-Options`、`X-XSS-Protection`、`Cache-Control`）。
- 纯工具模式：访客自动以默认工作区身份使用；组织隔离与角色机制保留，供多租户部署时启用。
- 文件上传按扩展名白名单校验并防路径穿越；SQL 全部使用参数化查询。

## 数据兼容

- 新增数据表：`code_content`（活码内容模块）、`code_statuses`（自定义状态）、`code_events`（动态记录）、`code_forms`（二维码-表单关联）、`batch_templates`（批量模板）。均以 `CREATE TABLE IF NOT EXISTS` 创建，可重复执行。
- 未修改、未删除任何既有表与字段；历史数据无需迁移。

## 主题与语言

- 主题：浅色 / 深色，令牌集中在 `static/ui/ui.css` 的 CSS 变量，切换后本地记忆。
- 语言：中文 / English / 日本語 / 한국어，语言包在 `static/lang/`。

## 测试

```bash
python -m unittest tests.test_qrkit -v      # 生成内核
python -m unittest tests.test_product -v    # 产品层接口
```

`test_product.py` 需要 Flask 环境，会使用临时数据库副本，不影响 `data/smartcode.db`。

## 生产部署

```bash
gunicorn -c gunicorn.conf.py app:app        # 读取 PORT（默认 8000）与 WEB_CONCURRENCY
```

仓库提供 `Procfile` 与 `Dockerfile`（基于 `python:3.12-slim`，暴露 8000 端口，入口同为 gunicorn）。

```bash
docker build -t smartcode .
docker run -d -p 8000:8000 -e SMARTCODE_SECRET_KEY="你的密钥" smartcode
```

数据库与上传目录建议挂载卷持久化。

## 许可

本项目为个人原创项目，未经许可不得用于商业用途。
