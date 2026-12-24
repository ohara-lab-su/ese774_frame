# Ese774 Frame (FastAPI Frame)

[![en](https://img.shields.io/badge/lang-en-red.svg)](https://github.com/ohara-lab-su/ese774_frame/blob/main/README.md)
[![ja](https://img.shields.io/badge/lang-ja-yellow.svg)](https://github.com/ohara-lab-su/ese774_frame/blob/main/README.ja.md)

[![GitHub](https://img.shields.io/badge/GitHub-ohara--lab--su%2Fese774_frame-181717?logo=github)](https://github.com/ohara-lab-su/ese774_frame/)
[![GitHub Pages](https://img.shields.io/badge/GitHub%20Pages-Documentation-222222?logo=githubpages&logoColor=white)](https://ohara-lab-su.github.io/ese774_frame/en/)
[![Ohara Lab](https://img.shields.io/badge/Ohara%20Lab-Home-4B5563?logo=homeassistant&logoColor=white)](https://ohara-lab-su.github.io/index.en.html)

`ese774_frame` is a communication frame for exposing Python device-control classes through FastAPI/HTTP while allowing
clients to use an interface close to the original control class.

Communication between server and client uses JSON/HTTP. Device-specific communication remains in the control class,
while the frame provides common handling for HTTP transport, API exposure, property transport, return-type
reconstruction, clients/proxies, and `.pyi` generation for IDE completion.

Main features include:

- automatic exposure of public methods and properties of Python control classes
- automatic dispatch with `api_spec=None`
- exclusion from automatic exposure with `dispatch_exclude`
- combination of device-specific Routers with automatic dispatch
- transparent access to read-only and read-write properties
- reconstruction of dataclass and other return types from type annotations
- Sync and Async clients
- client creation through `DeviceProxy`
- `.pyi` generation for clients, Routers, and `DeviceProxy`
- explicit API definitions using Pydantic + `ApiSpec`
- FastAPI / OpenAPI integration
- [Progress and errors for the calling client](#deliver-operation-logs-to-the-calling-deviceproxy)

## Installation

```bash
pip install ese774-frame
```

## Architecture

```text
Python device control class
        |
        v
FastApiServer
        |
        +-- DeviceRouter / device-specific Router
        |       |
        |       +-- automatic method dispatch
        |       +-- property transport
        |       +-- explicit ApiSpec routes
        |
        v
     HTTP / JSON
        |
        v
SyncDeviceClient / AsyncDeviceClient
        |
        +-- Python method call
        +-- Python property access
        +-- return-type reconstruction
        |
        v
DeviceProxy / device package API
```

A device-control class does not need to be rewritten as a network-aware wrapper. Methods, properties, and type
annotations can be defined on an ordinary Python class, and the frame constructs the exposed API and communication
boundary around it.

## Automatic dispatch

Passing `api_spec=None` to `FastApiServer` enables automatic dispatch.

```python
from ese774_frame.api_server import FastApiServer

server = FastApiServer(
    device_cls=SimpleCtrl,
    router_cls=None,
    config=None,
    api_spec=None,
    device_kwargs={"name": "simple"},
    logger=logger,
    logger_name="SimpleServer",
    lifespan_msg_prefix="SIMPLE",
)

server.run(host="127.0.0.1", port=8000)
```

When `router_cls=None`, the standard `DeviceRouter` provided by the frame is used. When `router_cls` is specified,
automatic dispatch can be used together with that Router.

Automatic dispatch exposes public methods and static properties of the control class. Names beginning with `_` are not
exposed.

Additional APIs can be excluded with `dispatch_exclude`.

```python
server = FastApiServer(
    device_cls=SimpleCtrl,
    router_cls=None,
    config=None,
    api_spec=None,
    dispatch_exclude=["release", "internal_reset"],
)
```

## Properties

`@property` and `property()` definitions on the control class are handled by a property transport separate from method
dispatch.

```python
class SimpleCtrl:
    def __init__(self, name: str = "simple"):
        self._name = name

    @property
    def name(self) -> str:
        return self._name

    @name.setter
    def name(self, value: str) -> None:
        self._name = value
```

A Sync client can access them like normal Python properties.

```python
print(client.name)
client.name = "device1"
```

A property without a setter is treated as read-only. Dynamic attributes produced at runtime through `__getattr__` are
not included in automatic static-property detection.

## Return-type reconstruction

In automatic dispatch, the server sends return-type annotations for exposed methods to the client as metadata.

Dataclass instances are transferred as JSON-compatible values and reconstructed on the client using the type
information.

```python
from dataclasses import dataclass
from typing import Optional


@dataclass
class MotorStatus:
    enabled: bool
    speed: float


class MotorCtrl:
    def get_status(self) -> Optional[MotorStatus]:
        return MotorStatus(
            enabled=True,
            speed=10.0,
        )
```

The transport itself remains JSON based.

```text
MotorStatus
    -> JSON-compatible dict
    -> HTTP / JSON
    -> dict
    -> MotorStatus
```

Type descriptors recursively support `Any`, `None`, ordinary Python types, dataclasses, `Union` / `Optional`, `list`,
`tuple`, and `dict`.

If type information cannot be resolved or dataclass reconstruction fails, the client falls back toward preserving the
existing JSON value.

## Device-specific Routers

A device-specific Router can implement only the APIs that require special HTTP-layer behavior while automatic dispatch
remains enabled.

```python
from ese774_frame.routers.device_router import DeviceRouter


class SimpleRouter(DeviceRouter):
    async def emergency_stop(self):
        ...
```

When the device-specific Router defines a method/property with the same name, the Router implementation takes
precedence. Other APIs fall back to automatic dispatch to the control class.

This allows ordinary APIs to be exposed directly from the control class while keeping only exceptional HTTP-specific
behavior in the Router.

## Pydantic + ApiSpec

When an HTTP API must be defined explicitly, use Pydantic request models and `ApiSpec`.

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

For a property defined through `ApiSpec`, specify `kind="property"`. Set `writable=True` when a setter is allowed.

```python
ApiSpec(
    name="name",
    object_name="simple",
    request_model=None,
    response_model=str,
    kind="property",
    writable=True,
)
```

When `api_spec` is provided, `FastApiServer` requires `router_cls`.

```python
server = FastApiServer(
    device_cls=SimpleCtrl,
    router_cls=DeviceRouter,
    config=None,
    api_spec=simple_api_spec,
)
```

## Clients

The frame provides `SyncDeviceClient` and `AsyncDeviceClient`.

For automatic dispatch, specify `api_spec=None` and `object_name`.

```python
from ese774_frame.clients import SyncDeviceClient

client = SyncDeviceClient(
    server_ip="127.0.0.1",
    server_port=8000,
    api_spec=None,
    object_name="simple",
)

print(client.ping())
print(client.add(1, 2))
print(client.name)
```

Method calls on the Async client are awaited.

```python
from ese774_frame.clients import AsyncDeviceClient

client = AsyncDeviceClient(
    server_ip="127.0.0.1",
    server_port=8000,
    api_spec=None,
    object_name="simple",
)

result = await client.add(1, 2)
```

Because Python properties themselves have no `await` syntax, property transport in `AsyncDeviceClient` internally uses a
synchronous HTTP client.

## DeviceProxy

`DeviceProxy` creates a Sync or Async client from a registered device-class name.

Register the device in the device package, for example in its `__init__.py`.

```python
from ese774_frame import DeviceProxy
from ese774_frame.clients import register_device_proxy

register_device_proxy(
    "SimpleCtrl",
    async_client_cls=AsyncSimpleClient,
    sync_client_cls=SyncSimpleClient,
    api_spec=None,
    object_name="simple",
    default_async_mode=True,
    aliases=["simple"],
)
```

Client code can use either the registered class name or an alias.

```python
from server import DeviceProxy

client = DeviceProxy(
    "SimpleCtrl",
    async_mode=False,
)

print(client.ping())
```

If device-specific client classes are not registered, the frame falls back to its standard `SyncDeviceClient` /
`AsyncDeviceClient`.

## Deliver operation logs to the calling DeviceProxy

During a long measurement the caller may need to know when preparation ends,
when acquisition starts or where an error occurred. Since v0.7.0 the caller can
see progress and errors from the device logger while waiting for the HTTP
response. Application code still calls `client.measure(3)`. The device method
needs no extra arguments and the caller does not poll for messages.

### How HTTP and log delivery work together

1. The server entry point connects a delivery service to the HTTP application
   and the device logger. `FastApiServer` manages the device lifetime and HTTP.
2. The device package registers a `log_client_factory` with `register_device_proxy()`.
   Each `DeviceProxy` creates a subscription and sends its identifying headers
   with HTTP requests.
3. The delivery service associates records emitted during a request with its
   subscription. The receiving component passes them to the client logger,
   whose configuration determines console and file output.
4. The result still comes back over HTTP. Log timing and delivery do not
   determine completion. Pausing delivery leaves the device operation and
   server file logging running.

`ese774_frame` leaves transport selection to the application. The example uses
`grpc_frame`. Other services can associate records with a caller and deliver
them to its logger using the same [subscription contract and example](docs/en/tutorials/ese774_intro.md).

### Example 1. Start HTTP and log delivery in one server process

These examples use `ese774_frame` 0.7.1 with `LogServer` and `LogClient`
from `grpc_frame` 0.6.2.
Run the two examples in separate terminals, starting the server first.
The example waits 0.3 seconds in place of hardware. HTTP uses port 8000
and log delivery uses port 50054.

```python
import asyncio
import logging

from ese774_frame import FastApiServer
from grpc_frame import LogServer
from x_logger import XLogger

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


class SimpleCtrl:
    def __init__(self, logger):
        self._logger = logger

    async def measure(self, count: int) -> int:
        self._logger.info(f"Measuring {count} samples")
        await asyncio.sleep(0.3)
        return count


logger = XLogger(
    log_level="info",
    logger_name="simple_server",
    log_mode="rotate",
    log_name="simple_server.log",
)
server = FastApiServer(
    device_cls=SimpleCtrl,
    router_cls=None,
    config=None,
    object_name="simple",
    logger=logger,
)
logs = LogServer(host="127.0.0.1", port=50054, logger=logger)
logs.attach(server.app)
logs.start()
try:
    server.run(host="127.0.0.1", port=8000)
finally:
    logs.stop()
```

For HTTP alone, omit the `LogServer` import, setup and shutdown and call
`server.run(host="127.0.0.1", port=8000)` directly. `FastApiServer` opens
no log delivery port on its own.

### Example 2. Receive, pause and resume logs on the client

```python
import logging
from urllib.parse import urlsplit

from ese774_frame import DeviceProxy, register_device_proxy
from grpc_frame import LogClient
from x_logger import XLogger

logging.getLogger("httpx").setLevel(logging.WARNING)


def create_logs(*, config, base_url, logger):
    return LogClient(host=urlsplit(base_url).hostname, port=50054, logger=logger)


register_device_proxy(
    "SimpleCtrl",
    object_name="simple",
    log_client_factory=create_logs,
)
logger = XLogger(log_level="info", logger_name="simple_client")
client = DeviceProxy(
    "SimpleCtrl",
    server_ip="127.0.0.1",
    server_port=8000,
    async_mode=False,
    logger=logger,
)
try:
    result = client.measure(3)
    logger.info(f"Result = {result}")
    client.stop_log_forwarding()
    client.measure(4)
    client.start_log_forwarding()
    client.measure(5)
finally:
    client.close()
```

`simple_client` receives `Measuring 3 samples` and `Measuring 5 samples`.
The client writes `Result = 3` itself. This service does not replay
`Measuring 4 samples` after resuming. The server records all three calls in
`simple_server.log`. The `logger=` argument selects the output destination
independently of subscription startup.

### Asynchronous clients and existing applications

Keep the registration and logger setup above and replace the rest of the
client example with the following code. `forward_logs=False` defers startup.
Both clients start and stop subscriptions synchronously. Await device
operations and shutdown on the asynchronous client.

```python
import asyncio


async def main():
    client = DeviceProxy(
        "SimpleCtrl",
        server_ip="127.0.0.1",
        server_port=8000,
        async_mode=True,
        logger=logger,
        forward_logs=False,
    )
    try:
        client.start_log_forwarding()
        result = await client.measure(6)
        logger.info(f"Result = {result}")
    finally:
        await client.close()


asyncio.run(main())
```

Existing registrations without a subscription keep using HTTP alone without
`grpc_frame`. Custom clients receive their original arguments. When automatic
subscription startup raises an exception, the client logs a warning and
remains available for HTTP. Errors constructing the subscription itself can
still propagate to the caller.

## `.pyi` generation

Automatic dispatch and `DeviceProxy` construct APIs dynamically at runtime, so an IDE cannot infer device-specific APIs
without additional type information.

`make_pyi_device_client()` generates client stubs.

For automatic dispatch, pass `device_class`.

```python
from ese774_frame.clients.make_pyi_device_client import make_pyi_device_client

make_pyi_device_client(
    filename="sync_simple_client.pyi",
    device_class=SimpleCtrl,
    class_name="SyncSimpleClient",
    async_mode=False,
)

make_pyi_device_client(
    filename="async_simple_client.pyi",
    device_class=SimpleCtrl,
    class_name="AsyncSimpleClient",
    async_mode=True,
)
```

The generator collects public methods and properties from `device_class` using the same exposure rules as automatic
dispatch.

In `ApiSpec` mode, pass `api_spec`.

```python
make_pyi_device_client(
    filename="sync_simple_client.pyi",
    api_spec=simple_api_spec,
    class_name="SyncSimpleClient",
    async_mode=False,
)
```

`api_spec` and `device_class` are mutually exclusive.

For explicit `ApiSpec` mode, Router stubs can be generated with `make_pyi_device_router()`.

```python
from ese774_frame.routers.make_pyi_device_router import make_pyi_device_router

make_pyi_device_router(
    filename="simple_router.pyi",
    api_spec=simple_api_spec,
    class_name="SimpleRouter",
)
```

## `.pyi` for DeviceProxy

`DeviceProxy()` selects a client class from the registry at runtime, so its device-specific return type cannot be
determined statically by the frame alone.

Generate overloads in the device package's `__init__.pyi` to provide the IDE with the device-specific client type.

```python
from ese774_frame.clients.make_pyi_device_proxy import make_pyi_device_proxy

make_pyi_device_proxy(
    filename="__init__.pyi",
    device_names=["SimpleCtrl", "simple"],
    async_client_module="server.clients",
    async_client_class="AsyncSimpleClient",
    sync_client_module="server.clients",
    sync_client_class="SyncSimpleClient",
)
```

At runtime, re-export `ese774_frame.DeviceProxy` directly rather than creating a device-specific wrapper.
Device-specific typing is supplied only by the `.pyi` file.

## Tutorial

For a step-by-step example covering the server, clients, `DeviceProxy`, and `.pyi` generation,
see [Tutorial](docs/en/tutorials/ese774_intro.md).

## Author

- Kengo NAKADA
- Koji OHARA (ohara@mat.shimane-u.ac.jp)
