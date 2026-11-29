"""Desktop application entry point."""

import logging

from core.agent import OSContextTunerAgent


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    OSContextTunerAgent().run()


if __name__ == "__main__":
    main()
