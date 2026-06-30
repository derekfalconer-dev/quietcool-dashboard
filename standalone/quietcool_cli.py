#!/usr/bin/env python3

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import secrets
from dataclasses import asdict
from pathlib import Path

from bleak import BleakClient, BleakScanner

from quietcool_ble.api import (
    FanSpeed,
    get_fan_info,
    get_parameters,
    get_remain_time,
    get_version_info,
    get_work_state,
    login,
    pair,
    set_mode_idle,
    set_mode_th,
    set_mode_timer,
)

DEVICE_NAME_PREFIX = "ATTICFAN"
PHONE_ID_FILE = Path.home() / ".quietcool_phone_id"
DEVICE_ADDRESS_FILE = Path.home() / ".quietcool_address"


def load_or_create_phone_id() -> str:
    if PHONE_ID_FILE.exists():
        phone_id = PHONE_ID_FILE.read_text().strip()
        if phone_id:
            return phone_id

    phone_id = secrets.token_hex(8)
    PHONE_ID_FILE.write_text(phone_id + "\n")
    return phone_id


async def find_fan() -> tuple[str, str]:
    if DEVICE_ADDRESS_FILE.exists():
        saved_address = DEVICE_ADDRESS_FILE.read_text().strip()
        if saved_address:
            return saved_address, DEVICE_NAME_PREFIX

    print("Scanning for QuietCool fan...")

    devices = await BleakScanner.discover(timeout=10.0)

    for device in devices:
        name = device.name or ""
        if name.startswith(DEVICE_NAME_PREFIX):
            DEVICE_ADDRESS_FILE.write_text(device.address + "\n")
            print(f"Found {name} at {device.address}")
            return device.address, name

    raise RuntimeError("No ATTICFAN device found")


async def connect_and_authenticate(
    *,
    require_pairing: bool = False,
) -> tuple[BleakClient, str]:
    address, name = await find_fan()
    phone_id = load_or_create_phone_id()

    print(f"Connecting to {name} at {address}...")

    client = BleakClient(address, timeout=20.0)
    await client.connect()

    if not client.is_connected:
        raise RuntimeError("BLE connection failed")

    if require_pairing:
        print("Sending QuietCool pairing request...")
        paired = await pair(client, phone_id)

        if not paired:
            await client.disconnect()
            raise RuntimeError(
                "Pairing failed. Confirm the fan is actively in Pair Mode."
            )

        print("Pairing successful.")

    authenticated = await login(client, phone_id)

    if not authenticated:
        await client.disconnect()
        raise RuntimeError(
            "Login failed. Put the fan in Pair Mode and run the pair command."
        )

    return client, phone_id


async def command_pair() -> None:
    client, _ = await connect_and_authenticate(require_pairing=True)

    try:
        info = await get_fan_info(client)
        print(json.dumps(asdict(info), indent=2))
    finally:
        await client.disconnect()


async def command_status() -> None:
    client, _ = await connect_and_authenticate()

    try:
        info = await get_fan_info(client)
        state = await get_work_state(client, protocol=info.protocol)
        version = await get_version_info(client, protocol=info.protocol)
        parameters = await get_parameters(client, protocol=info.protocol)
        remaining = await get_remain_time(client, protocol=info.protocol)

        result = {
            "info": asdict(info),
            "state": asdict(state),
            "version": asdict(version),
            "parameters": asdict(parameters),
            "remaining_time": remaining,
        }


        print(json.dumps(result, indent=2))
    finally:
        await client.disconnect()


async def command_off() -> None:
    client, _ = await connect_and_authenticate()

    try:
        info = await get_fan_info(client)
        await set_mode_idle(client, protocol=info.protocol)
        print("Fan turned off.")
    finally:
        await client.disconnect()


async def command_speed(speed: str, hours: int, minutes: int) -> None:
    client, _ = await connect_and_authenticate()

    try:
        info = await get_fan_info(client)

        await set_mode_timer(
            client,
            speed=speed,
            hours=hours,
            minutes=minutes,
            protocol=info.protocol,
        )

        print(
            f"Fan running at {speed} for "
            f"{hours} hour(s), {minutes} minute(s)."
        )
    finally:
        await client.disconnect()


async def command_th() -> None:
    client, _ = await connect_and_authenticate()

    try:
        info = await get_fan_info(client)
        await set_mode_th(client, protocol=info.protocol)
        print("Fan set to TH smart mode.")
    finally:
        await client.disconnect()


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Standalone QuietCool BLE controller"
    )

    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable detailed BLE logging",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("pair")
    subparsers.add_parser("status")
    subparsers.add_parser("off")
    subparsers.add_parser("th")

    for command in ("low", "medium", "high"):
        speed_parser = subparsers.add_parser(command)
        speed_parser.add_argument("--hours", type=int, default=8)
        speed_parser.add_argument("--minutes", type=int, default=0)

    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    if args.command == "pair":
        await command_pair()
    elif args.command == "status":
        await command_status()
    elif args.command == "off":
        await command_off()
    elif args.command == "th":
        await command_th()
    elif args.command == "low":
        await command_speed(FanSpeed.LOW, args.hours, args.minutes)
    elif args.command == "medium":
        await command_speed(FanSpeed.MEDIUM, args.hours, args.minutes)
    elif args.command == "high":
        await command_speed(FanSpeed.HIGH, args.hours, args.minutes)


if __name__ == "__main__":
    asyncio.run(main())
