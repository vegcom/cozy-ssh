#!/usr/bin/env python

import argparse
import getpass
import json
import logging
import logging.config
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

DEFAULT_SPECS = [
    ("id_rsa", "rsa"),
    ("id_ecdsa", "ecdsa"),
    ("id_ed25519", "ed25519"),
    ("git_ed25519", "ed25519"),
]


try:
    _script_dir = os.path.dirname(os.path.abspath(__file__))
    with open(f"{_script_dir}/log_config.json", "r", encoding="utf-8") as _f:
        logging.config.dictConfig(json.load(_f))
except Exception as e:
    logging.basicConfig(level=logging.DEBUG)
    logging.getLogger("cozy_ssh").error(getattr(e, "__dict__", str(e)))

log = logging.getLogger("cozy_ssh")


def read_passphrase() -> str:
    first = getpass.getpass("passphrase: ")
    second = getpass.getpass("confirm: ")
    if first != second:
        raise SystemExit("passphrases did not match")
    if not first:
        raise SystemExit("empty passphrase")
    return first


def infer_type(name: str) -> str:
    for key_type in ("ed25519", "ecdsa", "rsa"):
        if name == f"id_{key_type}" or name.endswith(f"_{key_type}"):
            return key_type
    raise SystemExit(f"cannot infer key type from {name!r}; pass --type")


def rotate_key(key_dir, archive_dir, key_name, key_type, authorize, passphrase) -> None:
    key_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")

    key = key_dir / key_name
    pub = key.with_name(f"{key.name}.pub")
    new_key = key_dir / f"{key_name}"
    new_pub = new_key.with_name(f"{new_key.name}.pub")

    if key.exists():
        shutil.copy2(key, key.with_name(f"{key.name}.bak"))
        if pub.exists():
            shutil.copy2(pub, pub.with_name(f"{pub.name}.bak"))

        archive_dir.mkdir(parents=True, exist_ok=True)

        log.info(f"moving {key} -> {archive_dir}/{key_name}.{timestamp}")
        shutil.copy2(key, archive_dir / f"{key_name}.{timestamp}")
        os.remove(key)
        if pub.exists():
            log.info(f"moving {pub} -> {archive_dir}/{key_name}.pub.{timestamp}")
            shutil.copy2(pub, archive_dir / f"{key_name}.pub.{timestamp}")
            os.remove(pub)

    else:
        log.debug(f"no existing {key_name}; generating only")

    log.info(f"generating {key_type} key at {key}")

    subprocess.run(
        [
            "ssh-keygen",
            "-t",
            key_type,
            "-f",
            str(new_key),
            "-C",
            key_name,
            "-N",
            str(passphrase),
        ],
        check=True,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )

    shutil.move(new_key, key)
    if not new_pub.exists():
        raise SystemExit(f"public key not found: {new_pub}")
    shutil.move(new_pub, pub)

    os.chmod(key, 0o600)
    os.chmod(pub, 0o644)

    if not authorize:
        return

    authorized_keys = key_dir.parent / "authorized_keys"
    authorized_keys.touch(mode=0o600, exist_ok=True)
    new_key_text = pub.read_text().strip()
    if new_key_text not in authorized_keys.read_text():
        with authorized_keys.open("a") as ak:
            ak.write(new_key_text + "\n")
        log.info(f"added {pub.name} to authorized_keys")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate or rotate one SSH key in ~/.ssh/keys"
    )
    parser.add_argument("name", nargs="?", help="key name, e.g. git_ed25519")
    parser.add_argument("--type", dest="key_type", choices=("rsa", "ecdsa", "ed25519"))
    parser.add_argument("--all", action="store_true", help="rotate the default set")
    parser.add_argument("--key-dir", type=Path, default=Path.home() / ".ssh" / "keys")
    parser.add_argument("--authorize", action="store_true")
    args = parser.parse_args()

    if args.all and args.name:
        parser.error("pass a key name or --all, not both")
    if not args.all and not args.name:
        parser.error("pass a key name, or --all")

    archive_dir = args.key_dir.parent / "keys-archive"

    specs = (
        DEFAULT_SPECS
        if args.all
        else [(args.name, args.key_type or infer_type(args.name))]
    )

    passphrase = read_passphrase()

    for key_name, key_type in specs:
        rotate_key(
            args.key_dir, archive_dir, key_name, key_type, args.authorize, passphrase
        )

    log.info("rotation complete")


if __name__ == "__main__":
    main()
