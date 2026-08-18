"""Install Argos Translate Chinese <-> English models once.

Usage:
    pip install -r requirements-offline-translate.txt
    python setup_offline_translation.py

After installation, Light TTS Studio's "auto" translation backend will prefer
these local models and will no longer need an online translation website.
"""
from __future__ import annotations

import sys


def main() -> int:
    try:
        import argostranslate.package as package
        import argostranslate.translate as translate
    except ImportError:
        print("[ERROR] argostranslate is not installed.")
        print("Run: pip install -r requirements-offline-translate.txt")
        return 1

    pairs = [("zh", "en"), ("en", "zh")]

    print("Updating Argos package index...")
    package.update_package_index()
    available = package.get_available_packages()

    def has_translation(from_code: str, to_code: str) -> bool:
        languages = translate.get_installed_languages()
        source = next((x for x in languages if x.code == from_code), None)
        target = next((x for x in languages if x.code == to_code), None)
        if source is None or target is None:
            return False
        try:
            return source.get_translation(target) is not None
        except Exception:
            return False

    failed = []
    for from_code, to_code in pairs:
        if has_translation(from_code, to_code):
            print(f"[OK] {from_code} -> {to_code} already installed")
            continue

        candidate = next(
            (
                item
                for item in available
                if item.from_code == from_code and item.to_code == to_code
            ),
            None,
        )
        if candidate is None:
            print(f"[ERROR] No package found for {from_code} -> {to_code}")
            failed.append((from_code, to_code))
            continue

        print(f"Downloading {from_code} -> {to_code} ...")
        model_path = candidate.download()
        print(f"Installing {model_path} ...")
        package.install_from_path(model_path)

        if has_translation(from_code, to_code):
            print(f"[OK] {from_code} -> {to_code} installed")
        else:
            print(f"[ERROR] {from_code} -> {to_code} installation not detected")
            failed.append((from_code, to_code))

    if failed:
        print("\nSome models failed to install:", failed)
        return 2

    print("\nDone. Restart app.py and choose '自动' or '离线 Argos' translation.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
