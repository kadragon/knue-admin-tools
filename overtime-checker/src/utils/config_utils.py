import os
import json
from typing import Any, Dict

from utils.file_utils import staged_output

# Configuration keys as constants to prevent typos
DOWNLOAD_DIR_KEY = "DOWNLOAD_DIR"
WORK_DIR_KEY = "WORK_DIR"
OFFICIAL_DATA_NAMES_STR_KEY = "OFFICIAL_DATA_NAMES_STR"

CONFIG_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "config.json")

DEFAULT_CONFIG: Dict[str, Any] = {
    DOWNLOAD_DIR_KEY: "",
    WORK_DIR_KEY: "",
    OFFICIAL_DATA_NAMES_STR_KEY: "",
}


def load_config(path: str = CONFIG_FILE) -> Dict[str, Any]:
    """Load the saved settings; a setting that was not saved has its default."""
    if os.path.isfile(path):
        with open(path, "r", encoding="utf-8") as f:
            try:
                return {**DEFAULT_CONFIG, **json.load(f)}
            except json.JSONDecodeError:
                # broken file fallback to defaults
                return DEFAULT_CONFIG.copy()
    return DEFAULT_CONFIG.copy()


def save_config(config: Dict[str, Any], path: str = CONFIG_FILE) -> None:
    """Save configuration to json file."""
    with staged_output(path) as temporary, open(temporary, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=4)
