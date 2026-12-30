"""
Open-Meteo 天气抓取器（免费、无需 API Key）
生成“今日天气”章节：气温、天气状况、空气质量、风向风速（蒲福风级）、日出日落。
"""

import html
from typing import Any, Dict

from src.fetchers.base import BaseFetcher, FetchResult, Article


WEATHER_CODE_ZH = {
    0: "晴",
    1: "晴间多云",
    2: "多云",
    3: "阴",
    45: "雾",
    48: "雾凇",
    51: "小毛毛雨",
    53: "毛毛雨",
    55: "强毛毛雨",
    56: "冻毛毛雨",
    57: "强冻毛毛雨",
    61: "小雨",
    63: "中雨",
    65: "大雨",
    66: "冻雨",
    67: "强冻雨",
    71: "小雪",
    73: "中雪",
    75: "大雪",
    77: "雪粒",
    80: "阵雨",
    81: "强阵雨",
    82: "暴雨",
    85: "阵雪",
    86: "强阵雪",
    95: "雷暴",
    96: "雷暴伴小冰雹",
    99: "雷暴伴大冰雹",
}

# km/h 上限 -> 蒲福风级（0 级为 <1 km/h）
BEAUFORT_BOUNDS = (
    (5, 1), (11, 2), (19, 3), (28, 4), (38, 5),
    (49, 6), (61, 7), (74, 8), (88, 9), (102, 10), (117, 11),
)

WIND_DIRS_ZH = ("北风", "东北风", "东风", "东南风", "南风", "西南风", "西风", "西北风")


def weather_text(code: Any) -> str:
    """WMO 天气代码转中文描述。"""
    try:
        return WEATHER_CODE_ZH.get(int(code), "未知")
    except (TypeError, ValueError):
        return "未知"


def beaufort_level(speed_kmh: Any) -> int:
    """把 km/h 风速换算成蒲福风级（0-12）。"""
    try:
        speed = float(speed_kmh)
    except (TypeError, ValueError):
        return 0
    if speed < 1:
        return 0
    for upper, level in BEAUFORT_BOUNDS:
        if speed <= upper:
            return level
    return 12


def wind_direction_zh(degrees: Any) -> str:
    """把风向角度换算成 8 方位中文名称。"""
    try:
        deg = float(degrees) % 360
    except (TypeError, ValueError):
        return ""
    idx = int((deg + 22.5) // 45) % 8
    return WIND_DIRS_ZH[idx]


def aqi_level(aqi: Any) -> str:
    """根据 AQI 数值返回中文等级。"""
    try:
        value = float(aqi)
    except (TypeError, ValueError):
        return "暂无数据"
    if value <= 50:
        return "优"
    if value <= 100:
        return "良"
    if value <= 150:
        return "轻度污染"
    if value <= 200:
        return "中度污染"
    if value <= 300:
        return "重度污染"
    return "严重污染"


def _num(value: Any, digits: int = 1, default: str = "—") -> str:
    try:
        return f"{float(value):.{digits}f}"
    except (TypeError, ValueError):
        return default


def _first(seq: Any, default: Any = None) -> Any:
    try:
        return seq[0]
    except (IndexError, KeyError, TypeError):
        return default


def _time_part(value: Any) -> str:
    """把 ISO 时间（如 2026-12-30T07:34）截成 HH:MM。"""
    if not value:
        return "—"
    text = str(value)
    if "T" in text:
        text = text.split("T", 1)[1]
    return text[:5] or "—"


class OpenMeteoWeatherFetcher(BaseFetcher):
    """Open-Meteo 天气抓取器（无需 API Key）。"""

    type_name = "weather_open"
    dedup_enabled = False
    src_placeholder = "地点名称，例如：河南省南阳市内乡县"
    config_schema = {
        "metadata.latitude": {
            "type": "number",
            "label": "纬度 (latitude)",
            "placeholder": "例如 33.04902",
        },
        "metadata.longitude": {
            "type": "number",
            "label": "经度 (longitude)",
            "placeholder": "例如 111.84282",
        },
    }

    def _get_json(self, url: str, params: Dict[str, Any]) -> Dict[str, Any]:
        response = self._make_request(url, params=params, timeout=20)
        return response.json()

    def _format_content(
        self,
        location: str,
        current: Dict[str, Any],
        daily: Dict[str, Any],
        air: Dict[str, Any],
    ) -> str:
        temp = _num(current.get("temperature_2m"))
        feels = _num(current.get("apparent_temperature"))
        humidity = _num(current.get("relative_humidity_2m"), 0)
        cur_code = current.get("weather_code")
        cur_text = weather_text(cur_code)

        tmax = _num(_first(daily.get("temperature_2m_max")))
        tmin = _num(_first(daily.get("temperature_2m_min")))
        day_code = _first(daily.get("weather_code"))
        day_text = weather_text(day_code)
        sunrise = _time_part(_first(daily.get("sunrise")))
        sunset = _time_part(_first(daily.get("sunset")))

        wind_speed = _num(current.get("wind_speed_10m"))
        level = beaufort_level(current.get("wind_speed_10m"))
        wind_dir = wind_direction_zh(current.get("wind_direction_10m"))
        wind_text = f"{wind_dir} {level} 级（{wind_speed} km/h）" if wind_dir else f"{level} 级（{wind_speed} km/h）"

        aqi_val = air.get("us_aqi")
        pm25 = air.get("pm2_5")
        if aqi_val is not None:
            aqi_text = f"{aqi_level(aqi_val)}（AQI {round(float(aqi_val))}，PM2.5 {_num(pm25)} μg/m³）"
        else:
            aqi_text = "暂无数据"

        updated = _time_part(current.get("time"))
        cond_text = f"当前 {cur_text}；今天 {day_text}" if day_text and day_text != cur_text else cur_text
        safe_location = html.escape(location)
        return (
            "<div class=\"weather-report\">"
            f"<p><strong>地点：</strong>{safe_location}</p>"
            f"<p><strong>当前气温：</strong>{temp}°C（体感 {feels}°C）</p>"
            f"<p><strong>今日气温：</strong>{tmin}°C ~ {tmax}°C</p>"
            f"<p><strong>天气状况：</strong>{html.escape(cond_text)}</p>"
            f"<p><strong>空气质量：</strong>{html.escape(aqi_text)}</p>"
            f"<p><strong>风向风速：</strong>{html.escape(wind_text)}</p>"
            f"<p><strong>日出/日落：</strong>{sunrise} / {sunset}</p>"
            f"<p><strong>湿度：</strong>{humidity}%</p>"
            f"<p style=\"font-size: 0.85em; color: #666;\">数据来源：Open-Meteo；更新时间：{updated}（北京时间）</p>"
            "</div>"
        )

    def fetch(self) -> FetchResult:
        result = FetchResult(source=self.source, articles=[])
        metadata = self.source.metadata or {}
        try:
            lat = float(metadata.get("latitude"))
            lon = float(metadata.get("longitude"))
        except (TypeError, ValueError):
            result.success = False
            result.error = "weather_open requires numeric metadata.latitude and metadata.longitude"
            self.logger.error(result.error)
            return result

        location = self.source.src or "当前位置"
        try:
            forecast = self._get_json(
                "https://api.open-meteo.com/v1/forecast",
                {
                    "latitude": lat,
                    "longitude": lon,
                    "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m,wind_direction_10m",
                    "daily": "weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset",
                    "timezone": "Asia/Shanghai",
                    "forecast_days": 1,
                    "wind_speed_unit": "kmh",
                },
            )
            current = forecast.get("current") or {}
            daily = forecast.get("daily") or {}
            if not current or not daily:
                raise ValueError("Open-Meteo returned no current/daily data")

            air: Dict[str, Any] = {}
            try:
                aq = self._get_json(
                    "https://air-quality-api.open-meteo.com/v1/air-quality",
                    {
                        "latitude": lat,
                        "longitude": lon,
                        "current": "us_aqi,pm2_5,pm10",
                        "timezone": "Asia/Shanghai",
                    },
                )
                air = aq.get("current") or {}
            except Exception as ex:
                self.logger.warning(f"[weather_open] 空气质量获取失败，将显示暂无数据: {ex}")

            date_str = str(_first(daily.get("time")) or "")
            cur_text = weather_text(current.get("weather_code"))
            tmin = _num(_first(daily.get("temperature_2m_min")))
            tmax = _num(_first(daily.get("temperature_2m_max")))
            title = f"{location}天气 {date_str}：{cur_text}，{tmin}°C ~ {tmax}°C"
            content = self._format_content(location, current, daily, air)

            article = Article(
                title=title,
                content=content,
                url="https://open-meteo.com/",
                author="Open-Meteo",
                published_date=date_str,
                metadata={"location": location, "latitude": lat, "longitude": lon},
            )
            if not self._should_delete(article.title):
                result.articles.append(article)
                result.source_title = self.source.title or location
                self.logger.info(f"[weather_open] 已获取 {location} 天气: {cur_text}, AQI={air.get('us_aqi', 'N/A')}")
            return result
        except Exception as e:
            self.logger.error(f"Weather (Open-Meteo) fetch failed: {e}")
            result.success = False
            result.error = str(e)
            return result
