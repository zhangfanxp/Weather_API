# 中国地区历史天气查询

一个基于 Python、Gradio 和 FastAPI 的本地历史天气查询应用。既可通过网页选择“省/直辖市 → 市 → 区/县”和日期查询，也可通过 HTTP API 或命令行客户端获取天气数据。

## 功能

- 三级联动地区选择，覆盖 `region.json` 中的中国地区数据。
- 查询 1940-01-01 至当天的历史天气。
- 展示天气现象、气温、降水、风、日照、日出和日落。
- 使用本地坐标数据请求 Open-Meteo，无需 API Key。
- 提供 HTTP API，可供其他程序调用历史天气数据。
- 页面内置“API 文档”页签，展示接口说明、调用示例和 API 实时状态（有效 / 无效）。
- 附带 `api_test.py` 命令行客户端，输入城市和日期即可调用 API。

## 快速开始

需先安装 [uv](https://docs.astral.sh/uv/) 和 Python 3.10 或更新版本。

```bash
uv run --with-requirements requirements.txt python app.py
```

启动后可访问：

- 网页应用：<http://127.0.0.1:7860>
- 交互式 API 文档：<http://127.0.0.1:7860/docs>
- API 健康检查：<http://127.0.0.1:7860/api/v1/health>

若 7860 端口已被占用，可改用其他端口：

```bash
PORT=7861 uv run --with-requirements requirements.txt python app.py
```

## HTTP API

应用启动后，提供以下接口：

| 用途 | 方法 | 地址 |
| --- | --- | --- |
| 查询历史天气 | `GET` | `/api/v1/weather/history` |
| 检查接口状态 | `GET` | `/api/v1/health` |
| 交互式文档 | `GET` | `/docs` |

历史天气接口的必填查询参数如下：

| 参数 | 说明 | 示例 |
| --- | --- | --- |
| `province` | 省或直辖市 | `北京市` |
| `city` | 市 | `北京市` |
| `county` | 区或县 | `东城区` |
| `date` | 查询日期，格式为 `YYYY-MM-DD` | `2020-01-01` |

调用示例：

```bash
curl -G "http://127.0.0.1:7860/api/v1/weather/history" \
  --data-urlencode "province=北京市" \
  --data-urlencode "city=北京市" \
  --data-urlencode "county=东城区" \
  --data-urlencode "date=2020-01-01"
```

成功时会返回 `success: true` 和 `data`；`data` 包含地区、天气现象、气温、降水、风、日照、日出和日落等结构化数据。参数错误、地区不存在或日期不在可查询范围内时，接口返回 HTTP `422` 和错误说明。

健康检查接口中的 `status` 为 `valid` 时表示 API 当前有效；为 `invalid` 时表示上游天气服务暂时不可用。

## 数据来源

- 地区、经纬度和邮编：[`sfyc23/China-zip-code-latitude-and-longitude`](https://github.com/sfyc23/China-zip-code-latitude-and-longitude) 的 `resource/region.json`，原项目采用 MIT License。文件下载后保存在 `config/region.json`。
- 历史天气： [Open-Meteo Historical Weather API](https://open-meteo.com/en/docs/historical-weather-api)。数据为再分析/历史天气数据，不等同于某个地面气象站的实测值。

## 使用虚拟环境运行

```bash
uv venv --python 3.11
source .venv/bin/activate
uv pip install -r requirements.txt
python app.py
```

## 命令行调用示例

先启动本应用，再在另一个终端执行：

```bash
uv run --with-requirements requirements.txt python api_test.py
```

按提示输入城市名称（支持 `杭州` 或 `杭州市`）和日期后，程序会调用 HTTP API 并输出天气信息。示例：

```text
请输入城市名称（如：杭州、北京市）：杭州
请输入日期（YYYY-MM-DD）：2020-01-01

浙江省 · 杭州市 · 杭州市
日期：2020-01-01    天气：阴（代码 3）
最高 / 最低气温：9.7°C / -2.2°C
...
```

若服务运行在其他端口，请指定地址：

```bash
WEATHER_API_BASE_URL=http://127.0.0.1:7861 uv run --with-requirements requirements.txt python api_test.py
```

## 项目结构

```text
.
├── app.py                 # Gradio 应用
├── api_test.py            # HTTP API 命令行客户端
├── requirements.txt       # Python 依赖
├── config/
│   └── region.json        # 本地地区、经纬度与邮编数据
└── README.md
```

## 说明

Open-Meteo 的历史天气接口有数据更新延迟。若查询当天或最近几天时没有返回数据，请改选更早的日期后重试。
