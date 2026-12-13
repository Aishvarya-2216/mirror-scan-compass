"""Run once on the private host. Never print service secrets or write them to Git."""

import hashlib
import os
import secrets
from getpass import getpass

password = getpass("Owner password (at least 24 random characters): ")
if len(password) < 24 or password != getpass("Repeat password: "):
    raise SystemExit("Use matching passwords of at least 24 random characters.")
with os.fdopen(
    os.open(".env", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w"
) as output:
    print("MIRROR_OWNER=owner", file=output)
    print(
        "MIRROR_PASSWORD_HASH=" + hashlib.sha256(password.encode()).hexdigest(),
        file=output,
    )
    for key in ("MIRROR_SERVICE_TOKEN", "MIRROR_GATEWAY_KEY"):
        print(f"{key}={secrets.token_hex(32)}", file=output)
