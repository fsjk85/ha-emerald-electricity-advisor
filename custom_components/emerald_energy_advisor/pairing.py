"""BlueZ passkey agent used for initial Emerald pairing."""

from contextlib import asynccontextmanager
import logging
from typing import AsyncIterator

from bleak.backends.device import BLEDevice

_LOGGER = logging.getLogger(__name__)

AGENT_MANAGER_PATH = "/org/bluez"
AGENT_MANAGER_INTERFACE = "org.bluez.AgentManager1"


def _is_bluez_device(device: BLEDevice) -> bool:
    """Return whether a BLE device is reached through a local BlueZ adapter."""
    return isinstance(device.details, dict) and bool(device.details.get("path"))


@asynccontextmanager
async def emerald_pairing_agent(
    device: BLEDevice, pairing_code: int
) -> AsyncIterator[None]:
    """Temporarily register a BlueZ KeyboardDisplay agent for this pairing.

    ESPHome Bluetooth proxies do not expose BlueZ's pairing agent API. For those
    devices, Bleak is allowed to try the proxy's native pairing behavior.
    """
    if not _is_bluez_device(device):
        yield
        return

    try:
        from dbus_fast.aio import MessageBus
        from dbus_fast.constants import BusType
        from dbus_fast.service import ServiceInterface, method
    except ImportError:
        _LOGGER.warning("dbus-fast is unavailable; secure passkey pairing may fail")
        yield
        return

    class EmeraldAgent(ServiceInterface):
        """Minimal BlueZ Agent1 implementation."""

        def __init__(self) -> None:
            super().__init__("org.bluez.Agent1")

        @method()
        def Release(self) -> None:  # noqa: N802
            """Handle release by BlueZ."""

        @method()
        def RequestPinCode(self, device_path: "o") -> "s":  # noqa: N802, F821
            """Return the configured code for legacy PIN pairing."""
            return f"{pairing_code:06d}"

        @method()
        def RequestPasskey(self, device_path: "o") -> "u":  # noqa: N802, F821
            """Return the configured six-digit passkey."""
            return pairing_code

        @method()
        def RequestConfirmation(  # noqa: N802
            self, device_path: "o", passkey: "u"  # noqa: F821
        ) -> None:
            """Accept numeric comparison."""

        @method()
        def RequestAuthorization(self, device_path: "o") -> None:  # noqa: N802, F821
            """Authorize pairing."""

        @method()
        def AuthorizeService(  # noqa: N802
            self, device_path: "o", uuid: "s"  # noqa: F821
        ) -> None:
            """Authorize GATT service access."""

        @method()
        def Cancel(self) -> None:  # noqa: N802
            """Handle cancellation by BlueZ."""

    suffix = device.address.replace(":", "_").replace("-", "_")
    agent_path = f"/org/homeassistant/emerald/{suffix}"
    bus = None
    registered = False

    try:
        bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
        agent = EmeraldAgent()
        bus.export(agent_path, agent)
        introspection = await bus.introspect("org.bluez", AGENT_MANAGER_PATH)
        proxy = bus.get_proxy_object("org.bluez", AGENT_MANAGER_PATH, introspection)
        manager = proxy.get_interface(AGENT_MANAGER_INTERFACE)
        await manager.call_register_agent(agent_path, "KeyboardDisplay")
        registered = True
        await manager.call_request_default_agent(agent_path)
    except Exception:  # BlueZ/D-Bus errors vary between host installations.
        _LOGGER.exception("Unable to install the temporary Emerald pairing agent")
        if bus is not None:
            bus.disconnect()
        yield
        return
    try:
        yield
    finally:
        if registered:
            try:
                await manager.call_unregister_agent(agent_path)
            except Exception:  # Best-effort cleanup when BlueZ restarted.
                _LOGGER.debug("Unable to unregister Emerald pairing agent", exc_info=True)
        if bus is not None:
            bus.disconnect()
