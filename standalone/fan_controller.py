from __future__ import annotations

import asyncio
from dataclasses import asdict
from pathlib import Path
from typing import Any

from bleak import BleakClient, BleakScanner
from bleak.exc import BleakError

from quietcool_ble.api import (
    FanSpeed,
    get_fan_info,
    get_parameters,
    get_remain_time,
    get_version_info,
    get_work_state,
    login,
    set_mode_idle,
    set_mode_th,
    set_mode_timer,
)


DEVICE_PREFIX = "ATTICFAN"
ADDRESS_FILE = Path.home() / ".quietcool_address"
PHONE_ID_FILE = Path.home() / ".quietcool_phone_id"


class QuietCoolError(RuntimeError):
    pass


def _load_phone_id() -> str:
    if not PHONE_ID_FILE.exists():
        raise QuietCoolError(
            f"QuietCool credential file not found: {PHONE_ID_FILE}"
        )

    phone_id = PHONE_ID_FILE.read_text().strip()

    if not phone_id:
        raise QuietCoolError("QuietCool PhoneID file is empty")

    return phone_id


async def _find_address() -> str:
    if ADDRESS_FILE.exists():
        address = ADDRESS_FILE.read_text().strip()
        if address:
            return address

    devices = await BleakScanner.discover(timeout=10.0)

    for device in devices:
        name = device.name or ""

        if name.startswith(DEVICE_PREFIX):
            ADDRESS_FILE.write_text(device.address + "\n")
            return device.address

    raise QuietCoolError("No QuietCool ATTICFAN device was found")


async def _connect() -> tuple[BleakClient, Any]:
    address = await _find_address()
    phone_id = _load_phone_id()

    last_error: Exception | None = None

    for attempt in range(3):
        client = BleakClient(address, timeout=20.0)

        try:
            await client.connect()

            if not client.is_connected:
                raise QuietCoolError("Bluetooth connection failed")

            authenticated = await login(client, phone_id)

            if not authenticated:
                raise QuietCoolError(
                    "QuietCool login failed. "
                    "The controller may need to be paired again."
                )

            info = await get_fan_info(client)

            return client, info

        except Exception as exc:
            last_error = exc

            try:
                if client.is_connected:
                    await client.disconnect()
            except Exception:
                pass

            if attempt < 2:
                await asyncio.sleep(2.0)

    raise QuietCoolError(
        f"Bluetooth connection failed after 3 attempts: {last_error}"
    ) from last_error


async def _get_status_async() -> dict[str, Any]:
    client, info = await _connect()

    try:
        state = await get_work_state(
            client,
            protocol=info.protocol,
        )

        version = await get_version_info(
            client,
            protocol=info.protocol,
        )

        parameters = await get_parameters(
            client,
            protocol=info.protocol,
        )

        remaining = await get_remain_time(
            client,
            protocol=info.protocol,
        )

        return {
            "connected": True,
            "info": asdict(info),
            "state": asdict(state),
            "version": asdict(version),
            "parameters": asdict(parameters),
            "remaining_time": remaining,
        }

    finally:
        if client.is_connected:
            await client.disconnect()


async def _set_speed_async(
    speed: FanSpeed,
    total_minutes: int,
) -> None:
    if total_minutes < 1:
        raise QuietCoolError("Run time must be at least one minute")

    hours, minutes = divmod(total_minutes, 60)

    client, info = await _connect()

    try:
        await set_mode_timer(
            client,
            speed=speed,
            hours=hours,
            minutes=minutes,
            protocol=info.protocol,
        )

    finally:
        if client.is_connected:
            await client.disconnect()


async def _turn_off_async() -> None:
    client, info = await _connect()

    try:
        await set_mode_idle(
            client,
            protocol=info.protocol,
        )

    finally:
        if client.is_connected:
            await client.disconnect()


async def _set_smart_mode_async() -> None:
    client, info = await _connect()

    try:
        await set_mode_th(
            client,
            protocol=info.protocol,
        )

    finally:
        if client.is_connected:
            await client.disconnect()


def get_status() -> dict[str, Any]:
    return asyncio.run(_get_status_async())


def set_low(total_minutes: int) -> None:
    asyncio.run(
        _set_speed_async(
            FanSpeed.LOW,
            total_minutes,
        )
    )


def set_high(total_minutes: int) -> None:
    asyncio.run(
        _set_speed_async(
            FanSpeed.HIGH,
            total_minutes,
        )
    )


def turn_off() -> None:
    asyncio.run(_turn_off_async())


def set_smart_mode() -> None:
    asyncio.run(_set_smart_mode_async())
