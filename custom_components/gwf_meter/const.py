DOMAIN = "gwf_meter"
PLATFORMS = ["sensor", "number", "button", "binary_sensor"]
WATER_CONSUMPTION_ID = f"{DOMAIN}:water_consumption"
WATER_COST_ID = f"{DOMAIN}:water_cost"

DEFAULT_ALARM_MINUTES = 120
MAX_ALARM_MINUTES = 7 * 24 * 60
