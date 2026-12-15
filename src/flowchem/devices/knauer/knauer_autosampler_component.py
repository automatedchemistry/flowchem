# ruff: noqa: F403, F405
from __future__ import annotations
from flowchem import ureg
from typing import TYPE_CHECKING, Optional
from loguru import logger
import pint

if TYPE_CHECKING:
    from .knauer_autosampler import KnauerAutosampler

from flowchem.components.meta_components.gantry3D import Gantry3D
from flowchem.components.reachability import ReachabilityStatus
from flowchem.components.pumps.syringe_pump import SyringePump
from flowchem.components.valves.distribution_valves import FourPortDistributionValve
from flowchem.components.valves.injection_valves import SixPortTwoPositionValve

try:
    from NDA_knauer_AS.knauer_AS import *

    HAS_AS_COMMANDS = True
except ImportError:
    HAS_AS_COMMANDS = False


class AutosamplerGantry3D(Gantry3D):
    """
    Control a Knauer Autosampler component .

    Attributes:
        hw_device (KnauerAutosampler): The hardware device for the Knauer CNC component.
    """

    tray_config = {
        "x": {"mode": "discrete", "positions": [1, 2, 3, 4, 5, 6, 7, 8]},
        "y": {"mode": "discrete", "positions": ["a", "b", "c", "d", "e", "f"]},
        "z": {"mode": "discrete", "positions": ["UP", "DOWN"]},
    }

    hw_device: KnauerAutosampler  # for typing's sake

    def __init__(self, name: str, hw_device: KnauerAutosampler) -> None:
        """Initialize component."""
        super().__init__(name, hw_device, axes_config=self.tray_config)
        # Read-only: the decoded AS error / state. Without these the platform only sees a bare
        # "500 Internal Server Error" when a command fails and cannot say WHY (e.g. ERROR_317,
        # "stripper did not detect plate", i.e. no vial at that position).
        self.add_api_route("/errors", self.get_errors, methods=["GET"])
        self.add_api_route("/status", self.get_status, methods=["GET"])
        self.add_api_route("/reset_errors", self.reset_errors, methods=["PUT"])
        self.add_api_route(
            "/needle_position", self.set_needle_position, methods=["PUT"]
        )
        self.add_api_route(
            "/is_needle_running", self.is_needle_running, methods=["GET"]
        )
        self.add_api_route(
            "/tray_temperature", self.get_tray_temperature, methods=["GET"]
        )
        self.add_api_route("/set_xy_position", self.set_xy_position, methods=["PUT"])
        self.add_api_route(
            "/connect_to_position", self.connect_to_position, methods=["PUT"]
        )
        self.add_api_route("/tray_temperature", self.tray_temperature, methods=["PUT"])
        self.add_api_route(
            "/tray_temperature_control", self.tray_temperature_control, methods=["PUT"]
        )
        self.add_api_route("/compressor", self.compressor, methods=["PUT"])
        self.add_api_route(
            "/needle_vertical_offset", self.needle_vertical_offset, methods=["PUT"]
        )
        self.add_api_route("/tray_position", self.tray_position, methods=["PUT"])

    async def set_needle_position(self, position: str = "") -> bool:
        """
        Move the needle to one of the predefined positions.

        Argument:
            position (str):
                        WASH
                        WASTE
                        EXCHANGE
                        TRANSPORT
        """
        await self.set_z_position("UP")
        await self.hw_device._move_needle_horizontal(needle_position=position)
        logger.info(f"Needle moved successfully to position: {position}")
        return True

    async def connect_to_position(
        self,
        row: Optional[int] = None,
        column: str = "",
        tray: str = "",
    ) -> bool:
        """
        Move the 3D gantry to a plate position or a predefined needle position and connect.

        plate (str):
                    LEFT_PLATE
                    RIGHT_PLATE

        column: ["a", "b", "c", "d", "e", "f"].
        row: [1, 2, 3, 4, 5, 6, 7, 8]

        Alternatively, ``tray`` may be one of the predefined needle positions:
                    WASH
                    WASTE
                    EXCHANGE
                    TRANSPORT
        """
        await self.set_z_position("UP")
        if tray.upper() in {"WASH", "WASTE", "EXCHANGE", "TRANSPORT"}:
            await self.set_needle_position(tray)
            await self.set_z_position("DOWN")
            logger.info(f"Needle connected successfully to predefined position: {tray}")
            return True

        if row is None or not column:
            raise ValueError(
                "row and column are required unless tray is a predefined needle position."
            )

        await self.set_xy_position(tray=tray, row=row, column=column)
        await self.set_z_position("DOWN")
        logger.info(
            f"Needle connected successfully to row: {row}, column: {column} on tray: {tray}"
        )
        return True

    async def set_xy_position(self, row: int, column: str, tray: str = "") -> bool:
        """
        Move the 3D gantry to the specified (x, y) coordinate of a specific plate.

        plate (str):
                    LEFT_PLATE
                    RIGHT_PLATE

        column: ["a", "b", "c", "d", "e", "f"].
        row: [1, 2, 3, 4, 5, 6, 7, 8]
        """

        await super().set_x_position(position=row)
        await super().set_y_position(position=column)
        column_num = ord(column.upper()) - 64  # change column to int

        if await self.is_needle_running():
            logger.warning("Needle already moving!")

        # traytype = self.hw_device.tray_type.upper()
        await self.hw_device._move_needle_vertical("UP")
        await self.hw_device._move_tray(tray, row)
        success = await self.hw_device._move_needle_horizontal(
            "PLATE", plate=tray, well=column_num
        )
        if success:
            logger.info(
                f"Needle moved successfully to row: {row}, column: {column} on tray: {tray}"
            )
            return True
        else:
            return False

    async def set_z_position(self, position: int | float | str) -> bool:
        """
        Move the 3D gantry along the Z axis.

        direction (str):
            DOWN
            UP
        """
        await super().set_z_position(position=position)
        if await self.is_needle_running():
            logger.warning("Needle already moving!")
        success = await self.hw_device._move_needle_vertical(move_to=str(position))
        if success:
            logger.info(f"Needle moved successfully to {position} direction.")
            return True
        else:
            return False

    async def get_errors(self) -> str:
        """Decoded error the AS currently reports ("No Error." when there is none).

        Never raises: this is the call made to explain ANOTHER failure, so it must not add a
        failure of its own. An undocumented code (the ErrorCodes enum has gaps) is returned raw,
        same policy as get_status below.
        """
        try:
            return await self.hw_device.get_errors()
        except KeyError as exc:
            logger.warning(f"AS returned an error code not in ErrorCodes: {exc}")
            return f"unknown AS error code {exc}"
        except Exception as exc:
            logger.warning(f"Could not read the AS error state: {exc!r}")
            return f"AS error state unreadable ({exc.__class__.__name__})"

    async def get_status(self) -> str:
        """The AS state (e.g. NEEDLE_RUNNING), as reported by the device. Never raises."""
        try:
            return str(await self.hw_device.get_status())
        except Exception as exc:
            logger.warning(f"Could not read the AS status: {exc!r}")
            return f"AS status unreadable ({exc.__class__.__name__})"

    async def reset_errors(self) -> bool:
        """Resets AS error"""
        errors = await self.hw_device.get_errors()
        if errors and errors != "No Error.":
            logger.info(f"Error: {errors} was present")
            await self.hw_device.reset_errors()
            logger.info("Errors reset")
            return True
        else:
            return False

    async def is_needle_running(self) -> bool:
        """ "Checks if Auto-sampler is running"""
        if await self.hw_device.get_status() == "NEEDLE_RUNNING":
            return True
        else:
            return False

    async def is_idle(self) -> bool:
        """Check whether the 3D gantry/needle has finished moving."""
        return not await self.is_needle_running()

    async def tray_temperature(
        self, temperature: int | float | str | None = None
    ) -> bool:
        """
        Enable tray temperature control and set the tray temperature.

        Control is turned ON *before* the setpoint is written: the autosampler NAKs a setpoint
        programmed into a thermostat that is still switched off (the reply parser turns that into
        CommandOrValueError, surfacing as a 500). The previous order - setpoint first, enable second
        - therefore failed on any platform that had explicitly turned tray cooling off beforehand.

        Args:
            temperature: tray temperature setpoint.
                Examples:
                    10
                    "10"
                    "10 °C"
                    "10 degree_Celsius"

        Returns:
            bool: True if command was sent successfully.
        """
        if temperature is None or temperature == "":
            raise ValueError("temperature must be provided")

        if isinstance(temperature, str):
            try:
                parsed_temp = ureg(temperature)
                setpoint = int(parsed_temp.to("degC").magnitude)
            except Exception:
                setpoint = int(float(temperature))
        else:
            setpoint = int(temperature)

        control_success = await self.hw_device.set_tray_temperature_control(onoff="on")
        if not control_success:
            logger.warning(
                f"Tray temperature control could not be turned on; not writing the {setpoint} °C "
                f"setpoint (the autosampler rejects a setpoint while control is off)."
            )
            return False

        success = await self.hw_device.set_tray_temperature(setpoint=setpoint)
        if success:
            logger.info(
                f"Tray temperature control turned on and setpoint set successfully to {setpoint} °C"
            )
            return True
        else:
            logger.warning(
                f"Tray temperature control was turned on, but the {setpoint} °C setpoint was "
                f"rejected (check it is within the range this tray accepts)."
            )
            return False

    async def get_tray_temperature(self) -> str:
        """Return the measured tray temperature as a numeric string in degC."""
        temperature = await self.hw_device.measure_tray_temperature()
        return str(temperature)

    async def tray_temperature_control(self, onoff: str | None = None) -> bool:
        """
        Enable or disable tray temperature control.

        Args:
            onoff: "on" or "off"

        Returns:
            bool: True if command was sent successfully.
        """
        if onoff is None or onoff == "":
            raise ValueError("onoff must be provided")

        success = await self.hw_device.set_tray_temperature_control(onoff=onoff)

        if success:
            logger.info(f"Tray temperature control set to: {onoff}")
            return True
        else:
            return False

    async def compressor(self, onoff: str | None = None) -> bool:
        """Enable or disable the autosampler compressor."""
        if onoff is None or onoff == "":
            raise ValueError("onoff must be provided")

        success = await self.hw_device.compressor(onoff=onoff)
        if success:
            logger.info(f"Compressor set to: {onoff}")
            return True
        return False

    async def needle_vertical_offset(
        self, offset: int | float | str | None = None
    ) -> bool:
        """
        Set the needle vertical offset.

        Allowed values: 2.0 to 6.0 mm in steps of 0.5 mm.

        Examples:
            2
            2.5
            "2 mm"
            "2.5 mm"
        """
        if offset is None or offset == "":
            raise ValueError("offset must be provided")

        if isinstance(offset, str):
            try:
                parsed_offset = ureg(offset)
                offset_mm = float(parsed_offset.to("mm").magnitude)
            except Exception:
                offset_mm = float(offset)
        else:
            offset_mm = float(offset)

        if not (2.0 <= offset_mm <= 6.0):
            raise ValueError("offset must be between 2.0 and 6.0 mm")

        # check 0.5 mm increments
        if (offset_mm * 2) % 1 != 0:
            raise ValueError("offset must be in increments of 0.5 mm")

        success = await self.hw_device.set_needle_vertical_offset(offset=offset_mm)

        if success:
            logger.info(
                f"Needle vertical offset set successfully to {offset_mm:.1f} mm"
            )
            return True
        else:
            return False

    async def is_reachable(self) -> ReachabilityStatus:
        """Return ONLINE if the Knauer autosampler responds to a status query."""
        try:
            await self.hw_device.get_status()
            return ReachabilityStatus.ONLINE
        except Exception:
            return ReachabilityStatus.OFFLINE

    async def tray_position(self, position: str = "") -> bool:
        """
        Move the tray to a predefined tray position.

        position:
            HOME
            EXCHANGE_NEEDLE
            TRAY_FRONT
        """
        if position is None or position == "":
            raise ValueError("position must be provided")
        success = await self.hw_device._move_tray("NO_PLATE", position)
        if success:
            logger.info(f"Tray moved successfully to position: {position}")
            return True
        return False


class AutosamplerPump(SyringePump):
    """
    Control a Knauer Auto-sampler component .
    Attributes:
        hw_device (KnauerAutosampler): The hardware device for the Knauer CNC component.
    """

    hw_device: KnauerAutosampler

    def __init__(self, name: str, hw_device: KnauerAutosampler) -> None:
        """Initialize component."""
        super().__init__(name, hw_device)
        self.add_api_route("/set_to_position", self.set_to_position, methods=["PUT"])

    async def infuse(
        self, rate: Optional[str] = None, volume: Optional[str] = None
    ) -> bool:
        """
        Dispense with built in syringe.
        Args:
            volume: volume to dispense in mL

        Returns: None
        """
        if volume is None:
            volume = "0 mL"
            logger.warning("the volume to infuse is not provided. set to 0 ml")
        parsed_volume: pint.Quantity = ureg.Quantity(volume)
        success = await self.hw_device.dispense(volume=parsed_volume.m_as("mL"))
        if success:
            logger.info(f"Syringe pump successfully infused {volume} ml")
            return True
        else:
            return False

    async def withdraw(self, rate: Optional[str] = None, volume: Optional[str] = None) -> bool:  # type: ignore
        """
        Aspirate with built-in syringe.
        Args:
            rate: Volume flow rate ml/min
            volume: volume to aspirate in mL

        Returns: None
        """
        if volume is None:
            volume = await self.hw_device.syringe_volume()
            logger.warning(
                f"the volume to withdraw is not provided. set to {self.hw_device.syringe_volume}"
            )
        parsed_volume: pint.Quantity = ureg.Quantity(volume)
        success = await self.hw_device.aspirate(volume=parsed_volume.m_as("mL"))
        if success:
            logger.info(f"Syringe pump successfully withdrew {volume} ml")
            return True
        else:
            return False

    async def set_to_position(self, position: str) -> bool:
        """
        Move the built-in syringe to an absolute position.

        Returns when the command is acknowledged, not when the move is complete:
        poll is_idle() to wait for the end of the move.

        Args:
            position (str):
            HOME: plunger fully in.
            END: plunger fully out.
            EXCHANGE: service position to swap the syringe.
        """
        success = await self.hw_device._move_syringe(position)
        if success:
            logger.info(f"Syringe pump successfully moved to {position} position")
            return True
        return False

    @staticmethod
    def is_withdrawing_capable() -> bool:  # type: ignore
        """Can the pump reverse its normal flow direction?"""
        return True

    @staticmethod
    def is_flowrate_capable() -> bool:
        """The built-in syringe has no queryable flow rate (fixed firmware rate)."""
        return False

    _BUSY_STATUSES = frozenset(
        {
            "SYRINGE_OR_SYRINGE_VALVE_RUNNING",
            "MOVING_SYRINGE_TO_HOME_POSITION",
            "MOVING_SYRINGE_TO_END_POSITION",
            "MOVING_SYRINGE_TO_EXCHANGE_POSITION",
        }
    )

    async def is_pumping(self) -> bool:
        """Checks if the syringe or syringe valve is busy: running an
        aspirate/dispense, or moving to an absolute HOME/END/EXCHANGE position."""
        status = await self.hw_device.get_status()
        return status in self._BUSY_STATUSES

    async def is_idle(self) -> bool:
        """Check whether the built-in syringe/syringe valve has finished moving."""
        status = await self.hw_device.get_status()
        return status not in self._BUSY_STATUSES

    async def stop(self) -> bool:
        """Stop the simulated pump operation."""
        return True


class AutosamplerInjectionValve(SixPortTwoPositionValve):
    """
    Control a Knauer Autosampler 6-Port Distribution Valve.

    Attributes:
        hw_device (KnauerValve): The hardware device for the Knauer valve.
    """

    hw_device: KnauerAutosampler  # for typing's sake
    identifier = "injection_valve"

    def __init__(self, name: str, hw_device: KnauerAutosampler) -> None:
        super().__init__(name, hw_device)
        self.add_api_route(
            "/monitor_position", self.get_monitor_position, methods=["GET"]
        )
        self.add_api_route(
            "/monitor_position", self.set_monitor_position, methods=["PUT"]
        )

    def _change_connections(self, raw_position: str | int, reverse: bool = False):
        """
        Change connections based on the valve's raw position.

        Args:
            raw_position (str | int): The raw position of the valve.
            reverse (bool): Whether to reverse the mapping.

        Returns:
            str | int: The mapped position.
        """
        position_mapping = {0: "LOAD", 1: "INJECT"}
        if reverse:
            return str(
                [
                    key
                    for key, value in position_mapping.items()
                    if value == raw_position
                ][0]
            )
        else:
            if type(raw_position) is int:
                return position_mapping[raw_position]
            else:
                raise TypeError

    async def get_monitor_position(self) -> str:
        """
        Gets the current valve position.

        Returns:
            position (str):
                LOAD (position 0)
                INJECT (position 1)
        """
        position = await self.hw_device.injector_valve_position(port=None)
        if position:
            logger.info(f"Injection valve is in position: {position}")
        return position

    async def set_monitor_position(self, position: str):
        """
        Set the valve to a specified position.

        Args:
            position (str):
            LOAD (position 0)
            INJECT (position 1)
        """
        try:
            success = await self.hw_device.injector_valve_position(port=position)
            if success:
                logger.info(
                    f"Injection valve moved successfully to position: {position}"
                )
        except KeyError as e:
            raise Exception(f"Please give allowed positions {[pos.name for pos in InjectorValvePositions]}") from e  # type: ignore


class AutosamplerSyringeValve(FourPortDistributionValve):
    """
    Control a Knauer Autosampler 4-Port Distribution syringe Valve.

    Attributes:
        hw_device (KnauerAutosampler): The hardware device for the 4-Port Distribution syringe Valve.
    """

    hw_device: KnauerAutosampler  # for typing's sake
    identifier = "syringe_valve"

    def __init__(self, name: str, hw_device: KnauerAutosampler) -> None:
        super().__init__(name, hw_device)
        self.add_api_route(
            "/monitor_position", self.get_monitor_position, methods=["GET"]
        )
        self.add_api_route(
            "/monitor_position", self.set_monitor_position, methods=["PUT"]
        )

    def _change_connections(self, raw_position: str | int, reverse: bool = False):
        """
        Change connections based on the valve's raw position.

        Args:
            raw_position (int): The raw position of the valve.
            reverse (bool): Whether to reverse the mapping.

        Returns:
            int: The mapped position.
        """
        position_mapping = {0: "NEEDLE", 1: "WASH_PORT2", 2: "WASTE", 3: "WASH"}
        if reverse:
            return str(
                [
                    key
                    for key, value in position_mapping.items()
                    if value == raw_position
                ][0]
            )
        else:
            if type(raw_position) is int:
                return position_mapping[raw_position]
            else:
                raise TypeError

    async def get_monitor_position(self) -> str:
        """
        Gets the current valve position.

        Returns:
            position (str): The current position:
            NEEDLE (position 1).
            WASH (position 4).
            WASH_PORT2 (position 2).
            WASTE (position 3).
        """
        position = await self.hw_device.syringe_valve_position(port=None)
        if position:
            logger.info(f"Syringe valve is in position: {position}")
        return position

    async def set_monitor_position(self, position: str):
        """
        Set the valve to a specified position.

        Args:
            position (str): The desired position:
            NEEDLE (position 1).
            WASH (position 4).
            WASH_PORT2 (position 2).
            WASTE (position 3).
        """
        success = await self.hw_device.syringe_valve_position(port=position)
        if success:
            logger.info(f"Syringe valve moved successfully to position: {position}")

    async def is_idle(self) -> bool:
        """Check whether the syringe valve has finished switching.

        No status distinct from the syringe pump exists on this hardware -
        the same combined status bit covers both.
        """
        status = await self.hw_device.get_status()
        return status != "SYRINGE_OR_SYRINGE_VALVE_RUNNING"
