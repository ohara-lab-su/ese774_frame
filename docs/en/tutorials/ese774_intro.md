# Tutorial

[![en](https://img.shields.io/badge/lang-en-red.svg)](https://ohara-lab-su.github.io/ese774_frame/en/tutorials/ese774_intro.html) [![ja](https://img.shields.io/badge/lang-ja-yellow.svg)](https://ohara-lab-su.github.io/ese774_frame/ja/tutorials/ese774_intro.html)

[![GitHub](https://img.shields.io/badge/GitHub-ohara--lab--su%2Fese774_frame-181717?logo=github)](https://github.com/ohara-lab-su/ese774_frame/)
[![GitHub Pages](https://img.shields.io/badge/GitHub%20Pages-Documentation-222222?logo=githubpages&logoColor=white)](https://ohara-lab-su.github.io/ese774_frame/en/)
[![Ohara Lab](https://img.shields.io/badge/Ohara%20Lab-Home-4B5563?logo=homeassistant&logoColor=white)](https://ohara-lab-su.github.io/index.en.html)

This tutorial describes the basic v0.7.1 usage of `ese774_frame`.

The primary configuration now uses fully automatic dispatch with `api_spec=None`. Pydantic request models and `ApiSpec`
are optional and are used when an explicit HTTP/OpenAPI contract is required.

## Create the device-control class

```python
#!/usr/bin/env python
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class SimpleStatus:
    name: str
    counter: int


class SimpleCtrl:
    def __init__(self, name: str = "simple", logger: Optional[Any] = None):
        self._name = name
        self._counter = 0
        self._logger = logger

    @property
    def name(self) -> str:
        return self._name

    @name.setter
    def name(self, value: str) -> None:
        self._name = value

    def ping(self) -> str:
        return "pong"

    def add(self, a: int, b: int) -> int:
        return a + b

    def echo(self, msg: str) -> str:
        return msg

    def sum_list(self, values: List[float]) -> float:
        return float(sum(values))

    def mix(
            self,
            a: int,
            b: int = 1,
            *,
            scale: float = 1.0,
            tag: Optional[str] = None,
    ) -> Dict[str, Any]:
        val = (a + b) * scale
        return {"value": val, "tag": tag}

    def make_tuple(self, a: int, b: str) -> Tuple[int, str]:
        return (a, b)

    def make_dict(self, key: str, value: Any) -> Dict[str, Any]:
        return {key: value}

    def maybe(self, x: Optional[int] = None) -> Optional[int]:
        return x

    def get_state(self) -> SimpleStatus:
        self._counter += 1
        return SimpleStatus(name=self._name, counter=self._counter)

    def general(self, *args: Any, **kwargs: Any) -> Dict[str, Any]:
        return {"args": list(args), "kwargs": dict(kwargs)}
```

Public methods and static properties are exposed by automatic dispatch. Members whose names start with `_` are not
exposed. A dataclass such as `SimpleStatus` can be reconstructed on the client when the method has a return annotation.

## Start the server

The basic automatic configuration does not require Pydantic models, `ApiSpec`, or a device-specific Router.

```python
#!/usr/bin/env python

import logging

from ese774_frame.api_server import FastApiServer

from ctrl import SimpleCtrl
from x_logger.x_logger import XLogger

if __name__ == "__main__":
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logger = XLogger(log_level="debug", logger_name="SimpleServer")

    server = FastApiServer(
        device_cls=SimpleCtrl,
        router_cls=None,
        config=None,
        api_spec=None,
        device_kwargs={"name": "simple"},
        logger=logger,
        logger_name="SimpleServer",
        lifespan_msg_prefix="SIMPLE",
        object_name="simple",
    )

    server.run(host="127.0.0.1", port=8000)
```

With both `router_cls=None` and `api_spec=None`, the framework uses its standard `DeviceRouter`.

Use `dispatch_exclude` for public APIs that must not be exposed.

## Call the device from a client

Synchronous client:

```python
from ese774_frame.clients import SyncDeviceClient

client = SyncDeviceClient(
    server_ip="127.0.0.1",
    server_port=8000,
    object_name="simple",
)

print(client.ping())
print(client.add(1, 2))
print(client.get_state())

print(client.name)
client.name = "renamed"
```

Asynchronous client methods are awaited:

```python
from ese774_frame.clients import AsyncDeviceClient

client = AsyncDeviceClient(
    server_ip="127.0.0.1",
    server_port=8000,
    object_name="simple",
)

print(await client.ping())
print(await client.add(1, 2))
print(await client.get_state())
```

Properties still use normal attribute syntax with the asynchronous client.

## Generate client `.pyi` files

Version 0.7.1 fixes a `TypeError` caused by evaluating `list[str]` when
importing the generator. The generation steps are unchanged, and existing
`.pyi` files remain usable.

Automatic dispatch resolves methods at runtime, so generate client stubs from the device class for IDE completion.

```python
#!/usr/bin/env python

from pathlib import Path

from ese774_frame.clients.make_pyi_device_client import make_pyi_device_client

from ctrl import SimpleCtrl


def main() -> None:
    root = Path(__file__).resolve().parent

    make_pyi_device_client(
        filename=str(root / "clients" / "async_simple_client.pyi"),
        class_name="AsyncSimpleClient",
        async_mode=True,
        device_class=SimpleCtrl,
    )

    make_pyi_device_client(
        filename=str(root / "clients" / "sync_simple_client.pyi"),
        class_name="SyncSimpleClient",
        async_mode=False,
        device_class=SimpleCtrl,
    )


if __name__ == "__main__":
    main()
```

`api_spec` and `device_class` must not be supplied together. `make_pyi_device_router()` is for ApiSpec mode and is not
required for the basic automatic-dispatch path.

## Register DeviceProxy

```python
from ese774_frame import DeviceProxy
from ese774_frame.clients import register_device_proxy

register_device_proxy(
    "SimpleCtrl",
    api_spec=None,
    object_name="simple",
    default_async_mode=False,
    aliases=["simple"],
)
```

Client code:

```python
from server import DeviceProxy

client = DeviceProxy(
    "SimpleCtrl",
    server_ip="127.0.0.1",
    server_port=8000,
    async_mode=False,
)

print(client.ping())
print(client.add(1, 2))
```

Device-specific client classes can still be registered through `sync_client_cls` / `async_client_cls`. If they are
omitted, the framework standard clients are used.

## Receiving operation logs

To show progress during a long operation, deliver log records independently of
the HTTP response. The device reports progress and errors to the logger it
received at startup. The application selects the delivery service. Skip this
section for ordinary HTTP use.

### Combine delivery with the HTTP server

The [README examples](https://github.com/ohara-lab-su/ese774_frame/blob/main/README.md)
use `ese774_frame` 0.7.1 and `grpc_frame` 0.6.2. Both environments must support
`from grpc_frame import LogServer, LogClient`. With adjacent source trees,
prepare each project's dependencies and use `PYTHONPATH=src:../grpc_frame/src`
in both terminals from the `ese774_frame` project root.

1. Create one server logger for `FastApiServer` and `LogServer`. Associate
   records with requests using `logs.attach(server.app)`. Call `logs.start()`
   before `server.run(...)` and `logs.stop()` in `finally`.
2. Register the subscription factory in the device package. `DeviceProxy`
   supplies the device configuration as `config`, the resolved HTTP address
   as `base_url` and the client logger as `logger`. Match the delivery port
   to the service.
3. Both clients send the subscription's `headers` with HTTP requests,
   including property reads on the asynchronous client. Updating the HTTP
   timeout with `set_timeout()` preserves the subscription.

### Connect another delivery service

This example assumes an existing service with a `config.log_service.subscription(...)`
method. The method and header name are illustrative. Also set `SERVER_IP` and
`SERVER_PORT` on the configuration for HTTP.

```python
from uuid import uuid4

from ese774_frame import register_device_proxy


def create_logs(*, config, base_url, logger):
    if config is None:
        return None
    return config.log_service.subscription(
        headers={"X-Log-Subscriber": uuid4().hex},
        logger=logger,
    )


register_device_proxy(
    "SimpleCtrl",
    object_name="simple",
    log_client_factory=create_logs,
)
```

- Read `X-Log-Subscriber` at request entry on the server. Associate records
  with the subscriber only within that request and clear the association
  even on exceptions. Keep startup and worker records local when their
  destination is unknown. An identifier does not authenticate a subscriber.
- Return a subscription with the same identifier in `headers`. Deliver
  messages to `logger` at their original severity. An external service that
  broadcasts to everyone cannot provide isolation by itself. Returning
  `None` from the factory selects HTTP alone.
- Provide synchronous `start_log_forwarding()`, `stop_log_forwarding()` and
  `close()` methods. Automatic startup is the default. Pass `forward_logs=False`
  to defer it until `client.start_log_forwarding()`. Calling
  `client.stop_log_forwarding()` pauses that subscription only. Device
  operations take priority on a name collision. In that case, use
  `client.log_client.stop_log_forwarding()` to control delivery.
- Use `client.close()` or `await client.close()` to release the subscription
  and HTTP resources. Reconnection and replay depend on the delivery service.

### Verify delivery

Connect two clients and request different sample counts concurrently. Each
client should see only its own count. Pause one subscription and repeat.
Both HTTP results should arrive and both operations should remain in the
server log. For missing messages check the delivery address, the identifier
and the log levels at both ends.

## Use a device-specific Router when necessary

A custom Router can be used for APIs with special server-side behavior while all other APIs continue to use automatic
dispatch.

```python
from ese774_frame.routers import DeviceRouter


class SimpleRouter(DeviceRouter):
    pass
```

Pass this class as `router_cls=SimpleRouter` while keeping `api_spec=None`.

## Use ApiSpec/Pydantic when an explicit contract is required

```python
from pydantic import BaseModel
from ese774_frame.models.api_spec import ApiSpec


class AddRequest(BaseModel):
    a: int
    b: int


simple_api_spec = [
    ApiSpec(
        name="add",
        object_name="simple",
        request_model=AddRequest,
        response_model=None,
        method="post",
        summary="add",
        description="a + b",
    ),
]
```

Use `kind="property"` for an explicitly specified property and `writable=True` when it is writable. ApiSpec mode
requires a Router class. Client and Router `.pyi` files can be generated from `api_spec` as before.

## Author

- Kengo NAKADA
