#!/usr/bin/env python
# -*- coding: utf-8 -*-

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Type

from ese774_frame.clients.async_device_client import AsyncDeviceClient
from ese774_frame.clients.sync_device_client import SyncDeviceClient


@dataclass
class DeviceProxyEntry:
    """機器名に対応する生成方法。実行中の購読は各クライアントが個別に保持する。"""

    device_class: str
    async_client_cls: Optional[Type[Any]] = None
    sync_client_cls: Optional[Type[Any]] = None
    api_spec: Optional[list] = None
    object_name: Optional[str] = None
    default_async_mode: bool = True
    log_client_factory: Optional[Callable] = None


_DEVICE_PROXY_REGISTRY: Dict[str, DeviceProxyEntry] = {}


def register_device_proxy(
    device_class: str,
    *,
    async_client_cls: Optional[Type[Any]] = None,
    sync_client_cls: Optional[Type[Any]] = None,
    api_spec: Optional[list] = None,
    object_name: Optional[str] = None,
    default_async_mode: bool = True,
    aliases: Optional[List[str]] = None,
    log_client_factory: Optional[Callable] = None,
) -> None:
    """機器名とクライアントの生成方法を登録する。

    Args:
        device_class: DeviceProxy に渡す機器名。
        async_client_cls: 非同期クライアント。省略時は AsyncDeviceClient。
        sync_client_cls: 同期クライアント。省略時は SyncDeviceClient。
        api_spec: 標準クライアントが使う明示 API。省略時は自動解決する。
        object_name: HTTP 経路の機器名。
        default_async_mode: async_mode 省略時に非同期版を選ぶかどうか。
        aliases: 同じ登録を参照する別名。
        log_client_factory: 任意のログ購読生成関数。config、base_url、logger を
            キーワードで受け取り、Proxy ごとに新しい購読オブジェクトを返す。
            購読しない設定では None を返せる。

    購読オブジェクトは要求に付ける headers と、同期メソッド
    start_log_forwarding()、stop_log_forwarding()、close() を提供する。
    受信したログの表示・記録には渡された logger を使う。配信方式は機器側で選べる。
    登録時には接続しない。登録を解除しても生成済みのクライアントは各自で閉じる。
    """
    if not device_class:
        raise ValueError("device_class is required")

    entry = DeviceProxyEntry(
        device_class=device_class,
        async_client_cls=async_client_cls,
        sync_client_cls=sync_client_cls,
        api_spec=api_spec,
        object_name=object_name,
        default_async_mode=default_async_mode,
        log_client_factory=log_client_factory,
    )

    names = [device_class]
    if aliases:
        names.extend(aliases)

    for name in names:
        _DEVICE_PROXY_REGISTRY[name] = entry


def unregister_device_proxy(device_class: str) -> None:
    _DEVICE_PROXY_REGISTRY.pop(device_class, None)


def get_device_proxy_entry(device_class: str) -> DeviceProxyEntry:
    if device_class not in _DEVICE_PROXY_REGISTRY:
        raise KeyError(
            f"DeviceProxy is not registered: {device_class}. "
            "Call register_device_proxy(...) first."
        )
    return _DEVICE_PROXY_REGISTRY[device_class]


def list_device_proxies() -> List[str]:
    return sorted(_DEVICE_PROXY_REGISTRY.keys())


def _resolve_object_name(entry: DeviceProxyEntry) -> str:
    if entry.object_name:
        return entry.object_name
    if entry.api_spec:
        return entry.api_spec[0].object_name
    return "device"


def DeviceProxy(
    device_class: str,
    *args,
    async_mode: Optional[bool] = None,
    **kwargs,
) -> Any:
    """登録された同期または非同期クライアントを生成する。

    Args:
        device_class: 登録した機器名または別名。
        *args: 機器クライアントの位置引数。
        async_mode: True は非同期、False は同期。省略時は登録時の既定値を使う。
        **kwargs: クライアント生成用の引数。購読を登録した場合は
            forward_logs=False で自動購読を省略できる。既定は True。
            未登録の機器固有クライアントには従来どおり同名引数も渡す。

    Returns:
        機器クライアント。購読を生成した場合は start_log_forwarding() と
        stop_log_forwarding() で個別に切り替えられる。同名の機器操作がある場合は
        log_client を介して購読を操作する。終了時は同期版で close()、
        非同期版で await client.close() を呼ぶ。
    """
    entry = get_device_proxy_entry(device_class)

    if async_mode is None:
        async_mode = entry.default_async_mode

    config = kwargs.get("config")
    if async_mode:
        cls = entry.async_client_cls
    else:
        cls = entry.sync_client_cls
    if cls is None:
        # 標準クライアントは、購読未登録でも同じ生成引数で HTTP 単独利用できる。
        if entry.log_client_factory is None:
            kwargs.pop("forward_logs", None)
        if async_mode:
            cls = AsyncDeviceClient
        else:
            cls = SyncDeviceClient
        kwargs.setdefault("api_spec", entry.api_spec)
        kwargs.setdefault("object_name", _resolve_object_name(entry))
        if config is not None:
            kwargs.pop("config")
            kwargs["server_ip"] = config.SERVER_IP
            kwargs["server_port"] = config.SERVER_PORT
            if hasattr(config, "TIMEOUT"):
                kwargs["timeout_sec"] = config.TIMEOUT

    # v0.6 系では機器固有のキーワードをすべてクライアントへ渡していた。
    if entry.log_client_factory is None:
        return cls(*args, **kwargs)

    forward_logs = kwargs.pop("forward_logs", True)
    client = cls(*args, **kwargs)
    if config is None and args:
        config = args[0]
    subscription = entry.log_client_factory(
        config=config,
        base_url=client._base_url,
        logger=client._logger,
    )
    if subscription is None:
        return client

    # 非同期版のプロパティ照会にも同じ購読先を渡す。
    client._log_client = subscription
    client._client.headers.update(subscription.headers)
    if isinstance(client, AsyncDeviceClient):
        client._property_client.headers.update(subscription.headers)
    # 配信先が停止していても、生成済みの HTTP クライアントは利用可能にする。
    if forward_logs:
        try:
            subscription.start_log_forwarding()
        except Exception as exc:
            client._logger.warning(f"Could not start log forwarding: {exc}")
    return client


def create_device_proxy(device_class: str):
    """device_class を固定した DeviceProxy を作成する。

    戻り値を呼ぶたびに DeviceProxy と同じ規則でクライアントを生成する。
    購読先や開始・停止の状態は生成したインスタンス間で共有しない。

    Args:
        device_class: 登録済み device class 名。

    Returns:
        device_class を固定した proxy 関数。
    """

    def proxy(
        *args,
        async_mode: Optional[bool] = None,
        **kwargs,
    ) -> Any:
        return DeviceProxy(
            device_class,
            *args,
            async_mode=async_mode,
            **kwargs,
        )

    return proxy
