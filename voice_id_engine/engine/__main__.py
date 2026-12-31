"""Start the service: ``python -m engine``."""

import logging
import os
import sys

from aiohttp import web

from . import __version__
from .config import ConfigError, load
from .model import SherpaEmbedder
from .server import create_app

_LOGGER = logging.getLogger("engine")
# Unprivileged account the service switches to when it is started as root.
_UNPRIVILEGED_ID = 65534


def _drop_privileges() -> None:
    """Stop being root once the settings, readable by root only, have been read."""
    if os.geteuid() != 0:
        return
    try:
        os.setgroups([])
        os.setgid(_UNPRIVILEGED_ID)
        os.setuid(_UNPRIVILEGED_ID)
    except OSError as err:
        _LOGGER.warning("Still running as root: %s", err)


def main() -> None:
    """Load the model and serve."""
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    try:
        config = load(os.environ)
    except ConfigError as err:
        sys.exit(f"Configuration error: {err}")
    _drop_privileges()
    embedder = SherpaEmbedder(config.model, config.threads)
    if config.api_key is None:
        _LOGGER.warning(
            "Anonymous access is enabled: anyone on the network can use this"
        )
    _LOGGER.info(
        "Voice ID engine %s, model %s, port %s",
        __version__,
        embedder.model_id,
        config.port,
    )
    web.run_app(
        create_app(embedder, config.api_key),
        host=config.host,
        port=config.port,
        access_log=None,
        print=None,
    )


if __name__ == "__main__":
    main()
