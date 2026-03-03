from __future__ import annotations

from dataclasses import dataclass
from typing import List

import pandas as pd


@dataclass(frozen=True)
class AlertCatalogItem:
    alerttype: str
    alert_name: str
    description: str
    source: str
    category: str


ALERT_CATALOG: List[AlertCatalogItem] = [
    AlertCatalogItem("cabinOccupancy", "Cabin Occupancy", "Number of people in cabin exceeds configured threshold", "Taabi", "misc"),
    AlertCatalogItem("occlusion", "Camera Blocked", "Camera view is blocked by some object", "Mettax", "hardware alerts"),
    AlertCatalogItem("dashcamOffline", "Dashcam Offline", "Check if dashcam went offline", "Taabi", "hardware alerts"),
    AlertCatalogItem("deviceConnected", "Device Connected", "Device connected after outage", "Mettax", "hardware alerts"),
    AlertCatalogItem("outage", "Device Disconnected", "Device disconnected due to voltage issue", "Mettax", "hardware alerts"),
    AlertCatalogItem(
        "longTimeWithoutLookingAhead",
        "Distracted Driving",
        "Driver distracted / not looking ahead",
        "Mettax",
        "dms",
    ),
    AlertCatalogItem("fatigueWarn", "Fatigue Warning", "Driver fatigued / drowsy detected", "Mettax", "dms"),
    AlertCatalogItem(
        "forwardCollisionWarning",
        "Forward Collision Warning",
        "Risk of collision with vehicle ahead",
        "Mettax",
        "adas",
    ),
    AlertCatalogItem("gpsBlindZone", "GPS Blind Zone", "GPS signal unavailable (e.g., tunnel)", "Mettax", "hardware alerts"),
    AlertCatalogItem(
        "gpsPositionStuck",
        "GPS Position Stuck",
        "Data coming but device stuck at same GPS position",
        "Taabi",
        "hardware alerts",
    ),
    AlertCatalogItem("accOff", "Ignition Off", "Ignition turned OFF", "Mettax", "misc"),
    AlertCatalogItem("accOn", "Ignition On", "Ignition turned ON", "Mettax", "misc"),
    AlertCatalogItem("laneShift", "Lane Departure Warning", "Unintentional lane departure detected", "Mettax", "adas"),
    AlertCatalogItem("videoSignalLost", "Loss of Video", "Video signal interrupted or not received", "Mettax", "hardware alerts"),
    AlertCatalogItem(
        "memoryCardFailure",
        "Memory Card Failure",
        "Failure to store videos even though vehicle running",
        "Taabi",
        "hardware alerts",
    ),
    AlertCatalogItem("badCameraAngle", "Misaligned Camera", "Camera not aligned properly", "Taabi", "hardware alerts"),
    AlertCatalogItem("handheldPhoneCall", "Mobile Distraction", "Driver detected using mobile phone", "Mettax", "dms"),
    AlertCatalogItem("sos", "Panic Pressed", "Manual emergency button pressed", "Mettax", "misc"),
    AlertCatalogItem(
        "pedestrianBang",
        "Pedestrian & 2W Warning",
        "Two-wheeler or pedestrian detected indicating collision risk",
        "Mettax",
        "adas",
    ),
    AlertCatalogItem("bang", "Possible Collision", "Impact or collision detected", "Mettax", "misc"),
    AlertCatalogItem("hardBraking", "Rollover Detection", "Sudden braking / rollover-type event detected", "Mettax", "misc"),
    AlertCatalogItem("mainMemoryFault", "SD Card Failure", "Internal memory/storage failure detected", "Mettax", "hardware alerts"),
    AlertCatalogItem("seatBelt", "Seatbelt Violation", "Driver not wearing seatbelt", "Mettax", "dms"),
    AlertCatalogItem("smoking", "Smoking Detection", "Driver detected smoking", "Mettax", "dms"),
    AlertCatalogItem(
        "overspeedWarning",
        "Speed Limit Violation",
        "Vehicle exceeding configured speed threshold",
        "Mettax",
        "misc",
    ),
    AlertCatalogItem("closeProximity", "Too Close", "Vehicle dangerously close to object/vehicle ahead", "Mettax", "adas"),
    AlertCatalogItem(
        "inactiveVTAlert",
        "Vehicle Inactive",
        "Vehicle traveled significant distance/time but no alerts present",
        "Taabi",
        "misc",
    ),
    AlertCatalogItem(
        "wrongTimezone",
        "Wrong Timezone",
        "Device timezone configuration incorrect",
        "Taabi",
        "hardware alerts",
    ),
    AlertCatalogItem(
        "batteryVoltageDrop",
        "Battery Voltage Drop",
        "External vehicle battery voltage below configured threshold",
        "Taabi",
        "hardware alerts",
    ),
]


def alert_catalog_df() -> pd.DataFrame:
    return pd.DataFrame([i.__dict__ for i in ALERT_CATALOG])


def all_alert_types() -> List[str]:
    return [i.alerttype for i in ALERT_CATALOG]

