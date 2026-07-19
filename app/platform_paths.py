from pathlib import Path

from PySide6.QtCore import QStandardPaths


def app_data_path() -> Path:
    location = QStandardPaths.writableLocation(QStandardPaths.AppDataLocation)
    if not location:
        raise RuntimeError("无法获取应用数据目录")
    return Path(location)


def cache_path() -> Path:
    location = QStandardPaths.writableLocation(QStandardPaths.CacheLocation)
    if not location:
        raise RuntimeError("无法获取缓存目录")
    return Path(location)
