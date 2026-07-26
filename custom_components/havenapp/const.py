"""Constants for the HavenApp integration."""

DOMAIN = "havenapp"

# Bump when the on-disk storage layout changes in a way needing migration.
STORAGE_VERSION = 1
STORAGE_KEY = f"{DOMAIN}.config"

# Advertised to clients via havenapp/info. Clients feature-gate on these strings
# rather than on version arithmetic, so an older app degrades a feature instead
# of hard-blocking against a newer integration.
CAPABILITIES: list[str] = ["config.v1"]

# Scopes. "shared" is the curated household config everyone sees; the other two
# exist so the client can decide, per feature, without another integration release.
SCOPE_SHARED = "shared"
SCOPE_USER_PREFIX = "user:"
SCOPE_DEVICE_PREFIX = "device:"

# Error codes — distinguishable so the client can explain *why* rather than
# showing a generic failure.
ERR_VERSION_CONFLICT = "version_conflict"
ERR_NOT_AUTHORIZED = "not_authorized"
ERR_INVALID_SCOPE = "invalid_scope"
ERR_NOT_FOUND = "not_found"
