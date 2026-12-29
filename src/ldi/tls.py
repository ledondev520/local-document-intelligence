"""Explizite private CA zusätzlich zu den System-Vertrauensankern."""

import ssl


def remote_tls(cfg):
    context = ssl.create_default_context()
    if cfg.remote_ca:
        context.load_verify_locations(cafile=str(cfg.remote_ca))
    return context
