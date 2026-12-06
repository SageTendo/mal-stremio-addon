from collections.abc import Mapping

import config


def resolve_library_settings(source: Mapping) -> dict[str, str]:
    """
    Return the library sync settings from a user record (or a submitted form),
    each checked against its allowed values. A missing key, a null value or an
    unrecognised value falls back to that setting's default.
    """
    settings = {}
    for key, default in config.LIBRARY_SYNC_DEFAULTS.items():
        value = source.get(key)
        allowed = config.LIBRARY_SYNC_OPTIONS[key].values()
        settings[key] = value if value in allowed else default
    return settings
