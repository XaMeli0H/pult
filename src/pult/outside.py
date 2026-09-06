"""То, что живёт не в Docker: службы launchd и адреса в интернете."""

from __future__ import annotations

import subprocess

import httpx

from .config import Service, Site


async def check_site(client: httpx.AsyncClient, site: Site) -> dict:
    """Отвечает ли адрес. Что именно он ответил — хозяину не интересно."""
    try:
        answer = await client.get(site.url, timeout=5.0, follow_redirects=True)
        alive = answer.status_code < 500
    except httpx.HTTPError:
        alive = False
    return {"name": site.name, "url": site.url, "alive": alive}


def check_service(service: Service) -> dict:
    """Запущена ли служба launchd.

    `launchctl list <label>` отвечает нулём, когда служба загружена.
    """
    try:
        done = subprocess.run(
            ["launchctl", "list", service.label],
            capture_output=True, text=True, timeout=5,
        )
        alive = done.returncode == 0
    except (OSError, subprocess.SubprocessError):
        alive = False
    return {"name": service.name, "label": service.label, "alive": alive}
