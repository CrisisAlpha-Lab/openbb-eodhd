"""EODHD 请求助手（Fetcher 层共用）。

每个请求都必须带自定义 response_callback（先查状态、再解 JSON）：amake_request 的默认回调不查状态，
EODHD 的纯文本 403 会触发 aiohttp ContentTypeError，其字符串含带 api_token 的 URL，而侧车异常处理器会
logger.error(exception) 并把消息放进 500 正文。网络层的其他异常同样用 catch-all 改抛为只含类名的
`[eodhd:upstream]`（from None 断开异常链，避免 __context__ 把原异常带出去）。

本文件放在 models/ 内，是为了让 test_openbb_extensions_static 的 ast 检查能覆盖到每一个 amake_request。
"""
from __future__ import annotations

from typing import Any, Optional

from openbb_core.app.model.abstract.error import OpenBBError
from openbb_core.provider.utils.errors import EmptyDataError, UnauthorizedError

from openbb_eodhd.eodhd_parse import classify_status, sanitize

BASE_URL = "https://eodhd.com/api"


async def get_json(path: str, key: Optional[str], params: dict[str, Any]) -> Any:
    """GET {BASE_URL}/{path}，错误一律翻成 `[eodhd:<类别>]` 前缀的 OpenBB 异常，消息里不含 URL 与异常正文。"""
    from openbb_core.provider.utils.helpers import amake_request

    if not key:
        raise UnauthorizedError("[eodhd:auth] missing eodhd_api_key")

    async def _cb(response, _session):
        cls = classify_status(response.status)
        if cls == "auth":
            raise UnauthorizedError(f"[eodhd:auth] HTTP {response.status}")
        if cls:
            raise OpenBBError(f"[eodhd:{cls}] HTTP {response.status}")
        return await response.json()

    try:
        return await amake_request(
            f"{BASE_URL}/{path}",
            params={**params, "api_token": key, "fmt": "json"},
            response_callback=_cb,
            timeout=30,
        )
    except (OpenBBError, UnauthorizedError, EmptyDataError):
        raise
    except Exception as e:  # noqa: BLE001 — 网络层异常的字符串带 URL（含 api_token），只留类名
        raise OpenBBError(f"[eodhd:upstream] {sanitize(e)}") from None
