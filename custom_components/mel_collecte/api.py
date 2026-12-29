"""Client HTTP pour l'API Publidata."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import aiohttp
from aiohttp import ClientSession

from .const import (
    GEO_URL,
    MAX_RETRIES,
    RETRY_BASE_DELAY,
    RETRY_MAX_DELAY,
    SEARCH_URL,
    PermanentError,
    TransientError,
)

LOGGER = logging.getLogger(__name__)


MAX_GEOCODE_CACHE_SIZE = 100
# Délai accordé à une requête, lecture de la réponse comprise
REQUEST_TIMEOUT = 20

# HTTP status codes that should never trigger a retry
_NON_RETRIABLE_STATUS = {400, 401, 403, 404, 422}


def _classify_http_error(status: int) -> None:
    """Lève TransientError ou PermanentError selon le code HTTP.

    Les erreurs 5xx et 429 sont transitoires (réseau, serveur surchargé).
    Les erreurs 4xx (sauf 429) sont permanentes.
    """
    if status in _NON_RETRIABLE_STATUS:
        raise PermanentError(f"HTTP {status} — erreur permanente, pas de nouvel essai")
    if status == 429 or status >= 500:
        raise TransientError(f"HTTP {status} — erreur transitoire, réessai en cours")
    # autres 4xx non listés → permanentes par défaut
    if status >= 400:
        raise PermanentError(f"HTTP {status} — erreur permanente, pas de nouvel essai")


def _sources(payload: Any) -> list[dict[str, Any]]:
    """Extrait les résultats d'une recherche, quelle que soit la forme de la réponse."""
    if not isinstance(payload, dict):
        return []
    hits = payload.get("hits")
    hits_list = hits.get("hits") if isinstance(hits, dict) else None
    if not isinstance(hits_list, list):
        return []
    return [
        hit["_source"]
        for hit in hits_list
        if isinstance(hit, dict) and isinstance(hit.get("_source"), dict)
    ]


class MelCollecteAPI:
    """Fournit les appels nécessaires à l'intégration."""

    def __init__(self, session: ClientSession) -> None:
        self._session = session
        self._geocode_cache: dict[str, dict[str, Any]] = {}
        self._last_error: str | None = None

    @property
    def last_error(self) -> str | None:
        """Retourne le dernier message d'erreur enregistré."""
        return self._last_error

    async def _request_with_retry(
        self,
        url: str,
        params: Any,
    ) -> Any:
        """Effectue une requête GET avec réessais et backoff exponentiel.

        Réessaie en cas d'erreur transitoire jusqu'à MAX_RETRIES fois.
        Respecte l'en-tête Retry-After en cas de HTTP 429.
        Lève UpdateFailed (via TransientError/PermanentError) après épuisement.
        """
        last_exc: Exception | None = None

        for attempt in range(MAX_RETRIES + 1):
            try:
                async with asyncio.timeout(REQUEST_TIMEOUT):
                    response = await self._session.get(url, params=params)
                    try:
                        retry_after_raw = response.headers.get("Retry-After")
                        status = response.status
                        payload = await response.json() if status < 400 else None
                    finally:
                        # rend la connexion, que la réponse ait été lue ou non
                        response.release()

                # Gestion HTTP 429 avec Retry-After
                if status == 429:
                    try:
                        delay = (
                            min(max(float(retry_after_raw), 0), RETRY_MAX_DELAY)
                            if retry_after_raw
                            else None
                        )
                    except (ValueError, TypeError):
                        delay = None

                    if delay is None:
                        delay = min(
                            RETRY_BASE_DELAY * (2**attempt),
                            RETRY_MAX_DELAY,
                        )

                    if attempt < MAX_RETRIES:
                        LOGGER.warning(
                            "HTTP 429 reçu (tentative %d/%d), attente %.1fs avant réessai",
                            attempt + 1,
                            MAX_RETRIES,
                            delay,
                        )
                        await asyncio.sleep(delay)
                        continue

                    raise TransientError(
                        f"HTTP 429 — limite de débit atteinte après {MAX_RETRIES} tentatives"
                    )

                # Gestion des autres erreurs HTTP
                if status >= 400:
                    _classify_http_error(status)

                return payload

            except PermanentError:
                # Ne pas réessayer : remonter immédiatement
                raise
            except TransientError as exc:
                last_exc = exc
                if attempt < MAX_RETRIES:
                    delay = min(RETRY_BASE_DELAY * (2**attempt), RETRY_MAX_DELAY)
                    LOGGER.warning(
                        "Erreur transitoire (tentative %d/%d): %s — réessai dans %.1fs",
                        attempt + 1,
                        MAX_RETRIES,
                        exc,
                        delay,
                    )
                    await asyncio.sleep(delay)
                else:
                    LOGGER.error(
                        "Erreur transitoire persistante après %d tentatives: %s",
                        MAX_RETRIES,
                        exc,
                    )
                    raise
            except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                last_exc = exc
                if attempt < MAX_RETRIES:
                    delay = min(RETRY_BASE_DELAY * (2**attempt), RETRY_MAX_DELAY)
                    LOGGER.warning(
                        "Erreur réseau (tentative %d/%d): %s — réessai dans %.1fs",
                        attempt + 1,
                        MAX_RETRIES,
                        exc,
                        delay,
                    )
                    await asyncio.sleep(delay)
                else:
                    LOGGER.error(
                        "Erreur réseau persistante après %d tentatives: %s",
                        MAX_RETRIES,
                        exc,
                    )
                    raise TransientError(
                        f"Erreur réseau après {MAX_RETRIES} tentatives : {exc}"
                    ) from exc

        # Ce point ne devrait pas être atteint, mais par sécurité
        raise TransientError(
            f"Requête échouée après {MAX_RETRIES} tentatives : {last_exc}"
        )

    async def geocode_address(
        self, address: str, citycode: str | None = None
    ) -> dict[str, Any] | None:
        """Retourne les détails géolocalisés d'une adresse."""
        cache_key = f"{address.lower()}|{citycode or ''}"
        if cache_key in self._geocode_cache:
            return self._geocode_cache[cache_key]

        params: dict[str, Any] = {
            "q": address,
            "limit": 1,
            "lookup": "publidata",
        }
        if citycode:
            params["citycode"] = citycode

        try:
            payload = await self._request_with_retry(GEO_URL, params)
            self._last_error = None
        except (TransientError, PermanentError) as exc:
            self._last_error = str(exc)
            raise

        if not payload or not isinstance(payload, list):
            return None
        first = payload[0]
        data = first.get("data") if isinstance(first, dict) else None
        features = data.get("features") if isinstance(data, dict) else None
        if not features or not isinstance(features, list):
            return None
        feature = features[0]
        if not isinstance(feature, dict):
            return None
        if len(self._geocode_cache) >= MAX_GEOCODE_CACHE_SIZE:
            self._geocode_cache.clear()
        self._geocode_cache[cache_key] = feature
        return feature

    async def fetch_waste_collections(
        self,
        instance_id: str,
        address_id: str,
        lat: float | None = None,
        lon: float | None = None,
    ) -> list[dict[str, Any]]:
        """Récupère les collectes associées à l'adresse."""
        params: list[tuple[str, str]] = [
            ("types[]", "Platform::Services::WasteCollection"),
            ("instances[]", instance_id),
            ("address_id", address_id),
            ("size", "999"),
        ]
        if lat is not None and lon is not None:
            params.extend(
                [
                    ("lat", str(lat)),
                    ("lon", str(lon)),
                ]
            )

        try:
            payload = await self._request_with_retry(SEARCH_URL, params)
            self._last_error = None
        except (TransientError, PermanentError) as exc:
            self._last_error = str(exc)
            raise

        return _sources(payload)

    async def fetch_alerts(
        self,
        instance_id: str,
        address_id: str,
        size: int = 5,
    ) -> list[dict[str, Any]]:
        """Récupère les alertes du service de collecte."""
        params: list[tuple[str, str]] = [
            ("types[]", "Alert"),
            ("states[]", "visible"),
            ("include[]", "*model_name"),
            ("instances[]", instance_id),
            ("order[desc]", "published_at"),
            ("address_id", address_id),
            ("size", str(size)),
        ]

        try:
            payload = await self._request_with_retry(SEARCH_URL, params)
            self._last_error = None
        except (TransientError, PermanentError) as exc:
            self._last_error = str(exc)
            raise

        return _sources(payload)

    async def fetch_facilities(
        self,
        instance_id: str,
        facility_type: int,
        query: str | None = None,
        size: int = 400,
    ) -> list[dict[str, Any]]:
        """Récupère les lieux (déchèteries, points d'apport) d'un type donné."""
        params: list[tuple[str, str]] = [
            ("types[]", "Facility"),
            ("instances[]", instance_id),
            ("facility_types[]", str(facility_type)),
            ("size", str(size)),
        ]
        if query:
            params.append(("q", query))

        try:
            payload = await self._request_with_retry(SEARCH_URL, params)
            self._last_error = None
        except (TransientError, PermanentError) as exc:
            self._last_error = str(exc)
            raise

        return _sources(payload)
