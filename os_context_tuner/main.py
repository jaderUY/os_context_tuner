"""Punto de entrada de la aplicación de escritorio."""

import logging

from core.agent import OSContextTunerAgent

registrador = logging.getLogger(__name__)


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    registrador.info("Iniciando OS Context Tuner.")
    OSContextTunerAgent().run()

# uncion main() se ejecuta cuando el script se ejecuta directamente
if __name__ == "__main__":
    main()
