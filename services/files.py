"""Validate and read bounded CSV and Excel uploads."""

from io import BytesIO, StringIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import numpy as np
import pandas as pd
from openpyxl.utils.exceptions import InvalidFileException

MAX_BYTES = 10 * 1024**2
MAX_ROWS = 50_000
MAX_COLUMNS = 60
MAX_XLSX_EXPANDED = 75 * 1024**2


def _open_excel(content: bytes) -> pd.ExcelFile:
    with ZipFile(BytesIO(content)) as archive:
        if sum(item.file_size for item in archive.infolist()) > MAX_XLSX_EXPANDED:
            raise ValueError("工作簿解压后的体积超过 75 MB")
    return pd.ExcelFile(BytesIO(content), engine="openpyxl")


def excel_sheets(content: bytes) -> list[str]:
    if not content or len(content) > MAX_BYTES:
        raise ValueError("文件须介于 1 字节与 10 MB 之间")
    try:
        with _open_excel(content) as workbook:
            return workbook.sheet_names
    except (BadZipFile, InvalidFileException, OSError, KeyError) as exc:
        raise ValueError("无法读取该 XLSX 工作簿") from exc


def load_table(filename: str, content: bytes, sheet: str | int = 0) -> pd.DataFrame:
    """Return the first sheet by default, with infinities treated as missing."""
    if not content or len(content) > MAX_BYTES:
        raise ValueError("文件须介于 1 字节与 10 MB 之间")
    suffix = Path(filename).suffix.lower()
    try:
        if suffix == ".csv":
            try:
                data = content.decode("utf-8-sig")
            except UnicodeDecodeError:
                data = content.decode("gb18030")
            frame = pd.read_csv(StringIO(data), nrows=MAX_ROWS + 1)
        elif suffix == ".xlsx":
            with _open_excel(content) as workbook:
                frame = workbook.parse(sheet_name=sheet, nrows=MAX_ROWS + 1)
        else:
            raise ValueError("请选择 CSV 或 XLSX 文件")
    except (
        UnicodeDecodeError,
        BadZipFile,
        InvalidFileException,
        OSError,
        KeyError,
        pd.errors.ParserError,
        pd.errors.EmptyDataError,
    ) as exc:
        raise ValueError("文件无法解析，请检查编码、逗号分隔格式或工作簿是否完整") from exc
    if frame.empty or frame.isna().to_numpy().all():
        raise ValueError("数据为空，请检查表头及数据行")
    if len(frame) > MAX_ROWS or len(frame.columns) > MAX_COLUMNS:
        raise ValueError("最多支持 50,000 行、60 列")
    names = [str(name).strip() for name in frame.columns]
    if len(set(names)) != len(names) or any(not name or len(name) > 100 for name in names):
        raise ValueError("清理空格后，列名须唯一、非空且最多 100 字")
    frame.columns = names
    frame.replace([np.inf, -np.inf], np.nan, inplace=True)
    if frame.isna().to_numpy().all():
        raise ValueError("数据为空，请检查表头及数据行")
    return frame
