import os


def is_social_audience_allowed(user_id: int) -> bool:

    public_enabled = (
        os.getenv(
            "SOCIAL_PUBLIC_ENABLED",
            "false",
        ).strip().lower() == "true"
    )

    if public_enabled:
        return True

    beta_ids = {
        value.strip()
        for value in os.getenv(
            "SOCIAL_BETA_USER_IDS", ""
        ).split(",")
        if value.strip()
    }

    return str(user_id) in beta_ids