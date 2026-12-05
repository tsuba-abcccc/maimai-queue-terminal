"""Writes a new VAPID key for the website's push notifications.

    python generate_vapid_key.py /etc/maimai-q/vapid-private.pem

The file is created with mode 600 and never overwritten; point QUEUE_VAPID_PRIVATE_KEY_PATH at it.
Only the public key is printed (the applicationServerKey the browsers subscribe with); the server
hands it out itself at GET /api/player-account/push/public-key.

A new key makes every existing browser subscription useless: the browsers have to subscribe again.
"""

import os
import sys

from webpush import VapidKey, generate_private_key_pem


def main(arguments: list[str]) -> int:
    if len(arguments) != 1 or arguments[0].startswith("-"):
        print("用法：python generate_vapid_key.py <私钥文件路径>", file=sys.stderr)
        return 2
    path = arguments[0]
    pem = generate_private_key_pem()
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        print("文件已经存在，没有覆盖。", file=sys.stderr)
        return 1
    with os.fdopen(descriptor, "wb") as file:
        file.write(pem)
    os.chmod(path, 0o600)
    print(VapidKey.from_pem(pem).application_server_key)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
