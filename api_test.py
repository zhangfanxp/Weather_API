"""命令行历史天气 API 客户端。

启动 app.py 后运行本文件，输入城市名称和日期即可通过 HTTP API 查询天气。
可通过 WEATHER_API_BASE_URL 环境变量覆盖服务地址。
"""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path
from typing import Any

import requests


DATA_FILE = Path(__file__).parent / "config" / "region.json"
API_BASE_URL = os.getenv("WEATHER_API_BASE_URL", "http://127.0.0.1:7860").rstrip("/")
WEATHER_ENDPOINT = f"{API_BASE_URL}/api/v1/weather/history"


def city_key(name: str) -> str:
    """让“杭州”和“杭州市”可匹配为同一个城市。"""
    return name.strip().removesuffix("市")


def find_city(city_name: str) -> dict[str, Any] | None:
    """从项目自带地区数据中找到城市中心对应的省、市、区县参数。"""
    with DATA_FILE.open("r", encoding="utf-8") as file:
        regions = json.load(file)

    matches = [record for record in regions if city_key(record["city"]) == city_key(city_name)]
    if not matches:
        return None

    # 数据中通常有与市同名的记录，优先用它作为城市中心；否则使用该市首个区县。
    return next((record for record in matches if record["county"] == record["city"]), matches[0])


def display_weather(data: dict[str, Any]) -> None:
    """将 API 返回的结构化天气数据输出为便于阅读的文本。"""
    location = data["location"]
    weather = data["weather"]
    daily = data["daily"]

    print(f"\n{location['province']} · {location['city']} · {location['county']}")
    print(f"日期：{data['date']}    天气：{weather['text']}（代码 {weather['code']}）")
    print(f"最高 / 最低气温：{daily['temperature_2m_max']}°C / {daily['temperature_2m_min']}°C")
    print(f"平均气温（体感）：{daily['temperature_2m_mean']}°C（{daily['apparent_temperature_mean']}°C）")
    print(f"降水量（雨 / 雪）：{daily['precipitation_sum']} mm（{daily['rain_sum']} mm / {daily['snowfall_sum']} cm）")
    print(f"最大风速 / 主导风向：{daily['wind_speed_10m_max']} km/h / {daily['wind_direction_10m_dominant']}°")
    print(f"日照时长：{daily['sunshine_hours']} 小时")
    print(f"日出 / 日落：{daily['sunrise']} / {daily['sunset']}")


def main() -> None:
    print(f"历史天气 API 客户端（服务地址：{API_BASE_URL}）")
    city_name = input("请输入城市名称（如：杭州、北京市）：").strip()
    selected_date = input("请输入日期（YYYY-MM-DD）：").strip()

    try:
        date.fromisoformat(selected_date)
    except ValueError:
        print("日期格式无效，请使用 YYYY-MM-DD，例如 2020-01-01。")
        return

    location = find_city(city_name)
    if not location:
        print(f"未在本地地区数据中找到“{city_name}”。请尝试输入完整城市名称，例如“杭州市”。")
        return

    params = {
        "province": location["province"],
        "city": location["city"],
        "county": location["county"],
        "date": selected_date,
    }
    try:
        response = requests.get(WEATHER_ENDPOINT, params=params, timeout=20)
        payload = response.json()
    except requests.RequestException as exc:
        print(f"调用 API 失败：{exc}")
        return
    except ValueError:
        print("API 返回的不是有效 JSON 数据。")
        return

    if not response.ok or not payload.get("success"):
        print(f"查询失败：{payload.get('detail', '未知错误')}")
        return

    display_weather(payload["data"])


if __name__ == "__main__":
    main()
