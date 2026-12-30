"""Unit tests for the Open-Meteo weather fetcher helpers."""

from src.fetchers.weather_open_fetcher import (
    aqi_level,
    beaufort_level,
    weather_text,
    wind_direction_zh,
)


def test_weather_text_mapping():
    assert weather_text(0) == "晴"
    assert weather_text(2) == "多云"
    assert weather_text(3) == "阴"
    assert weather_text(95) == "雷暴"
    assert weather_text(None) == "未知"


def test_beaufort_level_boundaries():
    assert beaufort_level(0.5) == 0
    assert beaufort_level(1) == 1
    assert beaufort_level(5.8) == 2
    assert beaufort_level(11) == 2
    assert beaufort_level(12) == 3
    assert beaufort_level(117) == 11
    assert beaufort_level(118) == 12


def test_wind_direction_and_aqi_level():
    assert wind_direction_zh(178) == "南风"
    assert wind_direction_zh(0) == "北风"
    assert wind_direction_zh(350) == "北风"
    assert aqi_level(50) == "优"
    assert aqi_level(158) == "中度污染"
    assert aqi_level(320) == "严重污染"
    assert aqi_level(None) == "暂无数据"
