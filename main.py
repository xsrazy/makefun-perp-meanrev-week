"""Sandbox entrypoint for predicted-perps-week-01.

Copies the bind receipt PREDICTED.json into /output so make.fun can
verify the predicted.gg agent bound to this entry. No network, no
secrets: the live bot in python/ runs outside the sandbox.
"""
import os


def find_receipt():
    candidates = [
        "/bot/PREDICTED.json",
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "PREDICTED.json"),
        os.path.join(os.getcwd(), "PREDICTED.json"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    raise FileNotFoundError("PREDICTED.json not found next to the entrypoint")


def main():
    src = find_receipt()
    os.makedirs("/output", exist_ok=True)
    os.chmod("/output", 0o755)
    dst = "/output/PREDICTED.json"
    with open(src, "rb") as f:
        payload = f.read()
    with open(dst, "wb") as f:
        f.write(payload)
    os.chmod(dst, 0o644)


if __name__ == "__main__":
    main()
