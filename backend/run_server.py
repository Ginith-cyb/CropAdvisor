import argparse
import os
import ipaddress
import uvicorn

from environment_config import load_backend_environment


def proxy_options(environ=None):
    env = os.environ if environ is None else environ

    raw = env.get(
        "CROPADVISOR_TRUSTED_PROXIES", ""
    ).strip()

    if not raw:
        return {
            "proxy_headers": False,
            "forwarded_allow_ips": ""
        }

    addresses = []

    for item in raw.split(","):
        item = item.strip()

        try:
            if "%" in item:
                raise ValueError()

            address = ipaddress.ip_address(item)

            if address.is_unspecified or address.is_multicast:
                raise ValueError()

        except ValueError:
            raise RuntimeError(
                "Trusted proxies must be explicit IP addresses"
            ) from None

        addresses.append(str(address))

    if len(addresses) > 32:
        raise RuntimeError("Too many trusted proxies")

    return {
        "proxy_headers": True,
        "forwarded_allow_ips": ",".join(
            dict.fromkeys(addresses)
        )
    }


def main():
    parser = argparse.ArgumentParser(
        description="CropAdvisor backend server"
    )

    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)

    args = parser.parse_args()

    load_backend_environment()

    uvicorn.run(
        "app:app",
        host=args.host,
        port=args.port,
        workers=1,
        **proxy_options()
    )


if __name__ == "__main__":
    main()
