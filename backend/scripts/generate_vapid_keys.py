"""Generate W3C Web Push VAPID ECDSA P-256 keypair for .env (prints ONLY on manual CLI execution)."""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.services.notification_service import generate_vapid_keypair  # noqa: E402


def main() -> int:
    pub, priv = generate_vapid_keypair()
    print("# Add these lines to your .env file (keep VAPID_PRIVATE_KEY secret):")
    print(f"VAPID_PUBLIC_KEY={pub}")
    print(f"VAPID_PRIVATE_KEY={priv}")
    print("VAPID_SUBJECT=mailto:admin@homeguard.local")
    return 0


if __name__ == "__main__":
    sys.exit(main())
