"""This module is used to control Vici Valco Universal Electronic Actuators.

Protocol reference: "Universal Electric Actuator Instruction Manual", models EUH, EUD and EUT
(Valco Instruments, Rev 1/20), section "Optional Serial Interfaces (RS-232/485)".

Only the two position modes (actuator mode 1, with stops, and mode 2, without stops) are supported,
i.e. positions are named "A" and "B". RS-485 (which needs a leading "/") is not supported.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

import aioserial
from loguru import logger

from flowchem import ureg
from flowchem.components.device_info import DeviceInfo
from flowchem.devices.flowchem_device import FlowchemDevice
from flowchem.devices.vicivalco.vici_valve_component import ViciInjectionValve
from flowchem.utils.exceptions import DeviceError, InvalidConfigurationError
from flowchem.utils.people import dario, jakob, wei_hsin

# Positions of a two position valve, as named by the actuator.
VALID_POSITIONS = ("A", "B")
# DT accepts 0 - 65535 ms, but DT0 disables the TT command, so 0 is not a usable delay.
MIN_DELAY_MS = 1
MAX_DELAY_MS = 65535


@dataclass
class ViciCommand:
    """This class represent a command. Its bytes() method is transmitted to the valve."""

    command: str
    valve_id: int | str | None = None
    value: str = ""
    reply_lines: int = 1

    def __str__(self) -> str:
        """Provide a string representation of the command used, nice for logs."""
        address = str(self.valve_id) if self.valve_id is not None else ""
        return f"{address}{self.command}{self.value}\r"

    def __bytes__(self) -> bytes:
        """Byte representation of the command used for serial communication."""
        return str(self).encode("ascii")


class ViciValcoValveIO:
    """Setup with serial parameters, low level IO."""

    DEFAULT_CONFIG = {
        "timeout": 0.5,
        "baudrate": 9600,
        "parity": aioserial.PARITY_NONE,
        "stopbits": aioserial.STOPBITS_ONE,
        "bytesize": aioserial.EIGHTBITS,
    }

    def __init__(self, aio_port: aioserial.Serial) -> None:
        """Initialize communication on the serial port where the valves are located and initialize them.

        Args:
        ----
            aio_port: aioserial.Serial() object
        """
        self._serial = aio_port
        # Valves daisy-chained on one port share this object: one command/reply exchange at a time.
        self._lock = asyncio.Lock()

    @classmethod
    def from_config(cls, port, **serial_kwargs):
        """Create ViciValcoValveIO from config."""
        # Merge default serial settings with provided ones.
        configuration = dict(ViciValcoValveIO.DEFAULT_CONFIG, **serial_kwargs)

        try:
            serial_object = aioserial.AioSerial(port, **configuration)
        except aioserial.SerialException as serial_exception:
            raise InvalidConfigurationError(
                f"Could not open serial port {port} with configuration {configuration}"
            ) from serial_exception

        return cls(serial_object)

    async def _read_reply(self, lines: int) -> str:
        """Read up to `lines` lines of the valve reply. Lines are joined with a newline.

        The actuator terminates every reply line with a carriage return (0x0D), not a line feed, so
        the read stops on "\\r". A read that times out means the reply is over: multi-line replies
        (VR) can therefore be requested with a generous `lines`.
        """
        reply_lines = []
        for _ in range(lines):
            raw = await self._serial.read_until_async(b"\r")
            if not raw:
                break  # Timeout: nothing more to read.
            # Some actuators prepend a NULL byte to each message, and may add a line feed.
            text = raw.decode("ascii", errors="ignore").replace("\x00", "").strip()
            if text:
                reply_lines.append(text)

        if not reply_lines:
            # No log here: callers retry while the valve is busy; an uncaught raise still surfaces.
            logger.debug("No response received from valve (busy, or wrong address).")
            raise InvalidConfigurationError(
                "No response received from valve! Check valve address?"
            )

        reply_string = "\n".join(reply_lines)
        logger.debug(f"Reply received: {reply_string!r}")
        return reply_string

    async def write_and_read_reply(self, command: ViciCommand) -> str:
        """Write command to valve and read reply."""
        async with self._lock:
            # Make sure input buffer is empty
            self._serial.reset_input_buffer()
            logger.debug(f"Command {bytes(command)!r} sent!")
            # Send command
            await self._serial.write_async(bytes(command))

            if command.reply_lines == 0:
                return ""
            else:
                return await self._read_reply(command.reply_lines)

    @property
    def name(self) -> str:
        """Provide a nice-looking default name to valve based on its serial connection."""
        try:
            return self._serial.name
        except AttributeError:
            return ""


class ViciValve(FlowchemDevice):
    """ViciValco injection valves."""

    # This class variable is used for daisy chains (i.e. multiple valves on the same serial connection). Details below.
    _io_instances: set[ViciValcoValveIO] = set()
    # When several valves are daisy-chained on the same serial port, they need to all access the *same* Serial object,
    # because access to the serial port is exclusive by definition.
    # The mutable object _io_instances as class variable creates a shared state across all the instances.

    # How long a move may take before it is reported as failed.
    MOVE_TIMEOUT_S = 3.0
    # LRN searches for both mechanical stops at reduced speed.
    LEARN_TIMEOUT_S = 20.0
    # How long DT may take to be read back before TT is sent.
    DELAY_ACCEPT_TIMEOUT_S = 3.0

    def __init__(
        self,
        valve_io: ViciValcoValveIO,
        name: str = "",
        address: int | str | None = None,
        learn_positions: bool = False,
    ) -> None:
        """Create instance from an existing ViciValcoValveIO object. This allows dependency injection.

        See from_config() class method for config-based init.

        Args:
        ----
            valve_io: An ViciValcoValveIO w/ serial connection to the daisy chain w/ target valve.
            address: device ID of the actuator (0-9 or A-Z), None if the ID feature is disabled.
            name: 'cause naming stuff is important.
            learn_positions: send LRN during initialize(). Only needed after the valve head has been
                installed or reinstalled on the actuator.
        """
        self.valve_io = valve_io
        ViciValve._io_instances.add(self.valve_io)

        # The valve name is used for logs and error messages.
        super().__init__(name=name if name else f"Valve {self.valve_io.name}:{address}")

        self.address = address
        self.learn_positions_on_init = learn_positions
        self.device_info = DeviceInfo(
            authors=[dario, jakob, wei_hsin],
            manufacturer="Vici-Valco",
            model="Universal Valve Actuator",
        )

    @classmethod
    def from_config(
        cls,
        port: str,
        address: int | str | None = None,
        name: str = "",
        learn_positions: bool = False,
        **serial_kwargs,
    ):
        """Create instances via provided parameters to enable programmatic instantiation."""
        existing_io = [v for v in ViciValve._io_instances if v._serial.port == port]

        # If no existing serial object are available for the port provided, create a new one
        valve_io = (
            existing_io.pop()
            if existing_io
            else ViciValcoValveIO.from_config(port, **serial_kwargs)
        )

        return cls(
            valve_io, address=address, name=name, learn_positions=learn_positions
        )

    async def initialize(self):
        """Must be called after init before anything else."""
        # Test connectivity by querying the valve's firmware version (raises if nothing answers).
        self.device_info.version = await self.version()
        logger.info(f"Connected to {self.name} - FW ver.: {self.device_info.version}!")

        # This driver names positions A/B, which only exist in the two position modes.
        mode = await self.get_actuator_mode()
        if mode == "3":
            raise InvalidConfigurationError(
                f"{self.name} is in multiposition mode (AM3), but this driver controls two position "
                f"valves. Set the actuator mode to 1 (or 2) first, see the manufacturer manual."
            )

        # Learning positions is only needed if the valve head has been reinstalled.
        if self.learn_positions_on_init:
            if mode == "1":
                await self.learn_positions()
            else:
                logger.warning(
                    f"{self.name}: LRN is only available in actuator mode 1 (mode is {mode!r}), skipped."
                )

        # Start from a known position.
        await self.home()

        # Add component
        self.components.append(ViciInjectionValve("injection-valve", self))

    async def _query(self, command: str) -> str:
        """Send a command without value and return the setting the actuator reports for it.

        The reply echoes the command, e.g. "CP" -> "CPA", or "0CPA" when a device ID is set
        ("CP = A" in the legacy response mode LG1). Anything else is an error message.
        """
        reply = await self.valve_io.write_and_read_reply(
            ViciCommand(valve_id=self.address, command=command)
        )
        _, found, value = reply.upper().partition(command)
        value = value.strip(" =\r\n\t")
        if not found or not value:
            raise DeviceError(
                f"{self.name}: unexpected reply to {command!r}: {reply!r}"
            )
        return value

    async def _wait_for_position(self, position: str, timeout: float) -> None:
        """Poll the current position until the valve reports `position`, raise on timeout."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        last_seen: str | None = None
        while True:
            try:
                last_seen = await self.get_raw_position()
            except DeviceError as error:
                # The actuator may not answer (or not with a position) while it is moving.
                logger.debug(f"{self.name}: no position yet ({error})")
            if last_seen == position:
                return
            if loop.time() >= deadline:
                raise DeviceError(
                    f"{self.name} did not reach position {position} within {timeout} s "
                    f"(last reported position: {last_seen!r})."
                )
            await asyncio.sleep(0.1)

    async def get_actuator_mode(self) -> str | None:
        """Return the actuator mode: "1" two position with stops, "2" without stops, "3" multiposition."""
        try:
            return await self._query("AM")
        except DeviceError as error:
            logger.warning(f"{self.name}: could not read the actuator mode ({error})")
            return None

    async def learn_positions(self) -> None:
        """Find the mechanical stops of a (re)installed valve. Mode 1 only; the valve ends in position A."""
        learn = ViciCommand(valve_id=self.address, command="LRN", reply_lines=0)
        await self.valve_io.write_and_read_reply(learn)
        await self._wait_for_position("A", timeout=self.LEARN_TIMEOUT_S)

    async def home(self) -> None:
        """Move to position A.

        The HM command exists in multiposition mode only; position A is the two position equivalent.
        """
        await self.set_raw_position("A")

    async def version(self) -> str:
        """Return the current firmware version reported by the valve."""
        # The reply spans several lines (date, time, firmware name); reading stops at the first timeout.
        version = ViciCommand(valve_id=self.address, command="VR", reply_lines=5)
        return await self.valve_io.write_and_read_reply(version)

    async def get_raw_position(self) -> str:
        """Represent the position of the valve: "A" or "B"."""
        position = await self._query("CP")
        if position not in VALID_POSITIONS:
            raise DeviceError(
                f"{self.name}: unexpected position reported: {position!r}"
            )
        return position

    async def set_raw_position(self, position: str):
        """Set valve position ("A" or "B") and wait until the valve reports it."""
        position = str(position).strip().upper()
        if position not in VALID_POSITIONS:
            raise DeviceError(
                f"{self.name}: invalid position {position!r}, valid positions are {VALID_POSITIONS}."
            )
        # Action commands get no reply in the default interface response mode (IFM0).
        go_to_position = ViciCommand(
            valve_id=self.address,
            command="GO",
            value=position,
            reply_lines=0,
        )
        await self.valve_io.write_and_read_reply(go_to_position)
        await self._wait_for_position(position, timeout=self.MOVE_TIMEOUT_S)

    async def timed_toggle(self, injection_time: str):
        """Switch valve to the opposite position for a given time, then back.

        Returns as soon as TT is sent: the valve switches back on its own.
        """
        delay_ms = round(ureg.Quantity(injection_time).m_as("ms"))
        if not MIN_DELAY_MS <= delay_ms <= MAX_DELAY_MS:
            raise DeviceError(
                f"{self.name}: injection time {injection_time!r} is {delay_ms} ms, "
                f"it must be between {MIN_DELAY_MS} and {MAX_DELAY_MS} ms."
            )
        set_delay = ViciCommand(
            valve_id=self.address, command="DT", value=str(delay_ms), reply_lines=0
        )
        await self.valve_io.write_and_read_reply(set_delay)

        # The actuator drops commands while it processes DT (~0.5-0.7 s, measured 2026-11-30):
        # a TT sent straight after is lost. Wait until it reads the new delay back.
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.DELAY_ACCEPT_TIMEOUT_S
        while True:
            try:
                if (await self._query("DT")).lstrip("0") == str(delay_ms):
                    break
            except (DeviceError, InvalidConfigurationError):
                pass  # still busy, no answer yet
            if loop.time() >= deadline:
                raise DeviceError(
                    f"{self.name}: delay {delay_ms} ms was not accepted (DT not read back)."
                )
            await asyncio.sleep(0.1)

        # No answers to anything until ~delay + 2 moves after TT.
        time_toggle = ViciCommand(valve_id=self.address, command="TT", reply_lines=0)
        await self.valve_io.write_and_read_reply(time_toggle)


if __name__ == "__main__":

    async def main():
        valve1 = ViciValve.from_config(port="COM20", address=0, name="test1")
        await valve1.initialize()
        await valve1.timed_toggle("2500 ms")

    asyncio.run(main())

    # asyncio.run(valve1.set_raw_position("B"))
