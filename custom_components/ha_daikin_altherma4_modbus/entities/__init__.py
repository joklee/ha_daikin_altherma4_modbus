"""Entities module for Daikin Altherma 4 Modbus integration."""

from .binary_sensor import DaikinBinarySensor, DaikinDiscreteInputSensor
from .climate import DaikinDHWThermostat, DaikinThermostatClimate
from .number import DaikinNumber
from .select import DaikinSelect
from .sensor import (
    BshThermalHeatOutput,
    BuhThermalHeatOutput,
    CalculatedCoPSensor,
    CompressorCoPSensor,
    DaikinInputSensor,
    DeltaTSensor,
    ElectricalPowerSensor,
    ExternalElectricPowerSensor,
    LastTriggeredSensor,
    SystemCoPSensor,
    ThermalHeatOutput,
    TotalThermalHeatOutput,
)
from .switch import DaikinCoilSwitch, DaikinHoldingSwitch

__all__ = [
    "BshThermalHeatOutput",
    "BuhThermalHeatOutput",
    "CalculatedCoPSensor",
    "CompressorCoPSensor",
    "DaikinBinarySensor",
    "DaikinCoilSwitch",
    "DaikinDHWThermostat",
    "DaikinDiscreteInputSensor",
    "DaikinHoldingSwitch",
    "DaikinInputSensor",
    "DaikinNumber",
    "DaikinSelect",
    "DaikinThermostatClimate",
    "DeltaTSensor",
    "ElectricalPowerSensor",
    "ExternalElectricPowerSensor",
    "LastTriggeredSensor",
    "SystemCoPSensor",
    "ThermalHeatOutput",
    "TotalThermalHeatOutput",
]
