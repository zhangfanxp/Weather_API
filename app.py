"""中国地区历史天气查询 Gradio 应用。"""

from __future__ import annotations

import json
import os
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import gradio as gr
import requests
import uvicorn
from fastapi import FastAPI, HTTPException, Query


DATA_FILE = Path(__file__).parent / "config" / "region.json"
ARCHIVE_API_URL = "https://archive-api.open-meteo.com/v1/archive"
EARLIEST_AVAILABLE_DATE = date(1940, 1, 1)
API_PREFIX = "/api/v1"

# Open-Meteo 使用 WMO Weather interpretation codes。
WMO_WEATHER_CODES = {
    0: "晴",
    1: "大部晴朗",
    2: "局部多云",
    3: "阴",
    45: "雾",
    48: "雾凇",
    51: "毛毛雨（弱）",
    53: "毛毛雨（中）",
    55: "毛毛雨（强）",
    56: "冻毛毛雨（弱）",
    57: "冻毛毛雨（强）",
    61: "小雨",
    63: "中雨",
    65: "大雨",
    66: "冻雨（弱）",
    67: "冻雨（强）",
    71: "小雪",
    73: "中雪",
    75: "大雪",
    77: "雪粒",
    80: "阵雨（弱）",
    81: "阵雨（中）",
    82: "阵雨（强）",
    85: "阵雪（弱）",
    86: "阵雪（强）",
    95: "雷暴",
    96: "伴轻冰雹的雷暴",
    99: "伴强冰雹的雷暴",
}


def load_regions() -> dict[str, dict[str, dict[str, dict[str, Any]]]]:
    """读取行政区划与坐标数据，并按省/市/区县建立三级索引。"""
    if not DATA_FILE.exists():
        raise FileNotFoundError(f"未找到地区数据文件：{DATA_FILE}")

    with DATA_FILE.open("r", encoding="utf-8") as file:
        records = json.load(file)

    regions: dict[str, dict[str, dict[str, dict[str, Any]]]] = {}
    for record in records:
        province = record["province"]
        city = record["city"]
        county = record["county"]
        # 同名区县在原始数据中偶有重复；保留首次出现的坐标即可。
        regions.setdefault(province, {}).setdefault(city, {}).setdefault(county, record)
    return regions


REGIONS = load_regions()
PROVINCES = list(REGIONS)


def cities_for(province: str | None) -> list[str]:
    return list(REGIONS.get(province or "", {}))


def counties_for(province: str | None, city: str | None) -> list[str]:
    return list(REGIONS.get(province or "", {}).get(city or "", {}))


def update_cities(province: str | None):
    cities = cities_for(province)
    city = cities[0] if cities else None
    counties = counties_for(province, city)
    county = counties[0] if counties else None
    return gr.Dropdown(choices=cities, value=city), gr.Dropdown(choices=counties, value=county)


def update_counties(province: str | None, city: str | None):
    counties = counties_for(province, city)
    return gr.Dropdown(choices=counties, value=counties[0] if counties else None)


def value_at(values: list[Any], index: int = 0, default: Any = "—") -> Any:
    """安全取 Open-Meteo 响应中某个日值。"""
    return values[index] if len(values) > index and values[index] is not None else default


def format_number(value: Any, suffix: str = "", digits: int = 1) -> str:
    if value == "—":
        return value
    return f"{float(value):.{digits}f}{suffix}"


class WeatherQueryError(ValueError):
    """表示可直接返回给调用方的天气查询错误。"""


def weather_data(province: str, city: str, county: str, selected_date: str) -> dict[str, Any]:
    """查询并标准化指定地区、日期的历史天气数据。"""
    if not all([province, city, county, selected_date]):
        raise WeatherQueryError("请选择完整的省/市/区县，并选择日期。")

    try:
        query_date = date.fromisoformat(str(selected_date))
    except ValueError:
        raise WeatherQueryError("日期格式无效，请使用 YYYY-MM-DD。") from None

    if query_date < EARLIEST_AVAILABLE_DATE or query_date > date.today():
        raise WeatherQueryError(
            f"可查询范围为 {EARLIEST_AVAILABLE_DATE.isoformat()} 至 {date.today().isoformat()}。"
        )

    try:
        location = REGIONS[province][city][county]
    except KeyError:
        raise WeatherQueryError("所选地区不存在，请重新选择。") from None

    params = {
        "latitude": location["latitude"],
        "longitude": location["longitude"],
        "start_date": query_date.isoformat(),
        "end_date": query_date.isoformat(),
        "timezone": "Asia/Shanghai",
        "daily": ",".join(
            [
                "weather_code",
                "temperature_2m_max",
                "temperature_2m_min",
                "temperature_2m_mean",
                "apparent_temperature_mean",
                "precipitation_sum",
                "rain_sum",
                "snowfall_sum",
                "precipitation_hours",
                "wind_speed_10m_max",
                "wind_direction_10m_dominant",
                "sunshine_duration",
                "sunrise",
                "sunset",
            ]
        ),
    }

    try:
        response = requests.get(ARCHIVE_API_URL, params=params, timeout=20)
        response.raise_for_status()
        payload = response.json()
    except requests.RequestException as exc:
        raise WeatherQueryError(f"天气服务暂时无法访问：{exc}") from exc
    except ValueError:
        raise WeatherQueryError("天气服务返回了无法识别的数据，请稍后重试。") from None

    if "error" in payload:
        raise WeatherQueryError(f"天气服务提示：{payload.get('reason', '请求失败')}")

    daily = payload.get("daily") or {}
    if not daily.get("time"):
        raise WeatherQueryError("该日期暂无可用天气数据。")

    weather_code = value_at(daily.get("weather_code", []), default=-1)
    weather_text = WMO_WEATHER_CODES.get(weather_code, "未知")
    sunrise = str(value_at(daily.get("sunrise", []))).replace("T", " ")
    sunset = str(value_at(daily.get("sunset", []))).replace("T", " ")
    sunshine_seconds = value_at(daily.get("sunshine_duration", []), default=0)
    sunshine_hours = float(sunshine_seconds) / 3600

    return {
        "location": {
            "province": province,
            "city": city,
            "county": county,
            "latitude": float(location["latitude"]),
            "longitude": float(location["longitude"]),
            "zip_code": location.get("zipCode"),
        },
        "date": query_date.isoformat(),
        "weather": {"code": weather_code, "text": weather_text},
        "daily": {
            "temperature_2m_max": value_at(daily.get("temperature_2m_max", [])),
            "temperature_2m_min": value_at(daily.get("temperature_2m_min", [])),
            "temperature_2m_mean": value_at(daily.get("temperature_2m_mean", [])),
            "apparent_temperature_mean": value_at(daily.get("apparent_temperature_mean", [])),
            "precipitation_sum": value_at(daily.get("precipitation_sum", [])),
            "rain_sum": value_at(daily.get("rain_sum", [])),
            "snowfall_sum": value_at(daily.get("snowfall_sum", [])),
            "precipitation_hours": value_at(daily.get("precipitation_hours", [])),
            "wind_speed_10m_max": value_at(daily.get("wind_speed_10m_max", [])),
            "wind_direction_10m_dominant": value_at(daily.get("wind_direction_10m_dominant", [])),
            "sunshine_duration": sunshine_seconds,
            "sunshine_hours": round(sunshine_hours, 1),
            "sunrise": sunrise,
            "sunset": sunset,
        },
    }


def query_weather(province: str, city: str, county: str, selected_date: str):
    """为 Gradio 页面格式化天气数据。"""
    try:
        data = weather_data(province, city, county, selected_date)
    except WeatherQueryError as exc:
        return str(exc), []

    location = data["location"]
    daily = data["daily"]
    weather_text = data["weather"]["text"]
    query_date = data["date"]

    summary = f"""## {province} · {city} · {county}

**{query_date}：{weather_text}**  
坐标：{location['latitude']:.2f}°N，{location['longitude']:.2f}°E；邮编：{location.get('zip_code') or '—'}
"""
    table = [
        ["天气现象", weather_text],
        ["最高 / 最低气温", f"{format_number(daily['temperature_2m_max'], '°C')} / {format_number(daily['temperature_2m_min'], '°C')}"],
        ["平均气温（体感）", f"{format_number(daily['temperature_2m_mean'], '°C')}（{format_number(daily['apparent_temperature_mean'], '°C')}）"],
        ["总降水量（雨 / 雪）", f"{format_number(daily['precipitation_sum'], ' mm')}（{format_number(daily['rain_sum'], ' mm')} / {format_number(daily['snowfall_sum'], ' cm')}）"],
        ["降水时长", format_number(daily["precipitation_hours"], " 小时")],
        ["最大风速 / 主导风向", f"{format_number(daily['wind_speed_10m_max'], ' km/h')} / {format_number(daily['wind_direction_10m_dominant'], '°', 0)}"],
        ["日照时长", f"{daily['sunshine_hours']:.1f} 小时"],
        ["日出 / 日落", f"{daily['sunrise']} / {daily['sunset']}"],
    ]
    return summary, table


def api_status() -> dict[str, str]:
    """探测上游天气服务是否可用，供页面和健康检查接口共用。"""
    checked_at = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    params = {
        "latitude": 39.9042,
        "longitude": 116.4074,
        "start_date": "2020-01-01",
        "end_date": "2020-01-01",
        "daily": "weather_code",
        "timezone": "Asia/Shanghai",
    }
    try:
        response = requests.get(ARCHIVE_API_URL, params=params, timeout=10)
        response.raise_for_status()
        payload = response.json()
        if payload.get("error") or not (payload.get("daily") or {}).get("time"):
            raise WeatherQueryError(payload.get("reason", "上游服务未返回有效天气数据。"))
    except (requests.RequestException, ValueError, WeatherQueryError) as exc:
        return {"status": "invalid", "checked_at": checked_at, "message": str(exc)}
    return {"status": "valid", "checked_at": checked_at, "message": "上游天气服务响应正常。"}


def api_status_markdown() -> str:
    """生成 API 文档页中显示的状态卡片。"""
    status = api_status()
    if status["status"] == "valid":
        return f"### API 当前状态：✅ 有效\n\n检测时间：{status['checked_at']}  \n{status['message']}"
    return f"### API 当前状态：❌ 无效\n\n检测时间：{status['checked_at']}  \n原因：{status['message']}"


def create_api() -> FastAPI:
    """创建包含历史天气查询和健康检查的 HTTP API。"""
    api = FastAPI(
        title="中国地区历史天气 API",
        version="1.0.0",
        description="通过省、市、区县和日期查询中国地区历史天气。",
    )

    @api.get(f"{API_PREFIX}/health", tags=["状态"])
    def health_check() -> dict[str, str]:
        """检查 API 所依赖的上游天气服务是否可用。"""
        return api_status()

    @api.get(f"{API_PREFIX}/weather/history", tags=["天气"])
    def get_history_weather(
        province: str = Query(..., description="省或直辖市，例如：北京市"),
        city: str = Query(..., description="市，例如：北京市"),
        county: str = Query(..., description="区或县，例如：东城区"),
        selected_date: str = Query(..., alias="date", description="日期，格式 YYYY-MM-DD，例如：2020-01-01"),
    ) -> dict[str, Any]:
        """返回结构化的指定日期历史天气数据。"""
        try:
            data = weather_data(province, city, county, selected_date)
        except WeatherQueryError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"success": True, "data": data}

    return api


API_DOCUMENTATION = f"""
# 历史天气 API

本应用同时提供可编程调用的 HTTP API。启动应用后，可通过以下接口访问：

| 用途 | 方法 | 地址 |
| --- | --- | --- |
| 查询历史天气 | `GET` | `{API_PREFIX}/weather/history` |
| 检查 API 状态 | `GET` | `{API_PREFIX}/health` |
| 交互式接口文档 | `GET` | `/docs` |

## 查询参数

| 参数 | 必填 | 说明 | 示例 |
| --- | --- | --- | --- |
| `province` | 是 | 省或直辖市 | `北京市` |
| `city` | 是 | 市 | `北京市` |
| `county` | 是 | 区或县 | `东城区` |
| `date` | 是 | 查询日期，格式 `YYYY-MM-DD` | `2020-01-01` |

## 调用示例

```bash
curl -G "http://127.0.0.1:7860{API_PREFIX}/weather/history" \\
  --data-urlencode "province=北京市" \\
  --data-urlencode "city=北京市" \\
  --data-urlencode "county=东城区" \\
  --data-urlencode "date=2020-01-01"
```

```python
import requests

response = requests.get(
    "http://127.0.0.1:7860{API_PREFIX}/weather/history",
    params={{
        "province": "北京市",
        "city": "北京市",
        "county": "东城区",
        "date": "2020-01-01",
    }},
    timeout=20,
)
response.raise_for_status()
weather = response.json()["data"]
print(weather["weather"]["text"])
```

接口成功时返回 `success` 与 `data`；参数错误、地区不存在或上游服务失败时返回 HTTP `422` 和 `detail`。健康检查接口的 `status` 为 `valid` 表示有效，`invalid` 表示当前上游服务不可用。
"""


def build_app() -> gr.Blocks:
    initial_province = PROVINCES[0]
    initial_city = cities_for(initial_province)[0]
    initial_county = counties_for(initial_province, initial_city)[0]

    with gr.Blocks(title="中国地区历史天气查询", theme=gr.themes.Soft()) as app:
        with gr.Tab("天气查询"):
            gr.Markdown("# 中国地区历史天气查询\n选择省、市、区县和日期，查询指定日期的历史天气数据。")
            with gr.Row():
                province = gr.Dropdown(PROVINCES, value=initial_province, label="省 / 直辖市")
                city = gr.Dropdown(cities_for(initial_province), value=initial_city, label="市")
                county = gr.Dropdown(counties_for(initial_province, initial_city), value=initial_county, label="区 / 县")
            selected_date = gr.DateTime(
                value=date.today().isoformat(),
                include_time=False,
                type="string",
                label="查询日期",
            )
            submit = gr.Button("查询天气", variant="primary")

            result = gr.Markdown("请设置地区和日期后点击“查询天气”。")
            details = gr.Dataframe(
                headers=["项目", "数据"],
                datatype=["str", "str"],
                interactive=False,
                label="天气详情",
            )

            province.change(update_cities, inputs=province, outputs=[city, county])
            city.change(update_counties, inputs=[province, city], outputs=county)
            submit.click(query_weather, inputs=[province, city, county, selected_date], outputs=[result, details])

        with gr.Tab("API 文档"):
            gr.Markdown(API_DOCUMENTATION)
            status = gr.Markdown("正在检测 API 当前状态…")
            refresh_status = gr.Button("刷新 API 状态")
            refresh_status.click(api_status_markdown, outputs=status)
            app.load(api_status_markdown, outputs=status)

    return app


api_app = create_api()


if __name__ == "__main__":
    ui = build_app()
    application = gr.mount_gradio_app(api_app, ui, path="/")
    uvicorn.run(
        application,
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "7860")),
    )
