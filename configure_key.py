from getpass import getpass
from pathlib import Path

value = getpass("Sarvam API key (hidden, blank to cancel): ").strip()
if value and value.isascii() and not any(c.isspace() for c in value):
    path = Path(__file__).with_name(".env")
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    lines = [line for line in lines if not line.startswith("SARVAM_API_KEY=")]
    path.write_text("\n".join(lines + ["SARVAM_API_KEY=" + value, ""]), encoding="utf8")
    print("Saved locally in .env. Refresh the app. Never share this file.")
else:
    print("No changes made.")
