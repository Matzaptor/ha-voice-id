"""Voice profiles: embeddings per person. Audio is never stored."""

from collections.abc import Sequence
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .matching import centroid, normalise

STORAGE_VERSION = 1
STORAGE_KEY = f"{DOMAIN}.profiles"
MAX_SAMPLES = 20


class ProfileStore:
    """Persisted voice profiles, keyed by person id."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Prepare the storage."""
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, STORAGE_KEY, private=True, atomic_writes=True
        )
        self._profiles: dict[str, dict[str, Any]] = {}
        self._cache: dict[str, dict[str, tuple[float, ...]]] = {}

    async def async_load(self) -> None:
        """Read the profiles from disk."""
        data = await self._store.async_load()
        self._profiles = dict(data["profiles"]) if data else {}
        self._cache.clear()

    @property
    def person_ids(self) -> list[str]:
        """Return who has a profile."""
        return sorted(self._profiles)

    def has(self, person_id: str) -> bool:
        """Return whether a person has a voice profile, of any model."""
        return person_id in self._profiles

    def summary(self) -> dict[str, dict[str, Any]]:
        """Describe the profiles without their biometric data."""
        return {
            person_id: {
                "model": profile["model"],
                "samples": len(profile["samples"]),
                "updated": profile["updated"],
            }
            for person_id, profile in self._profiles.items()
        }

    def voices(self, model: str) -> dict[str, tuple[float, ...]]:
        """Return the reference embedding of everyone enrolled with this model."""
        if model not in self._cache:
            self._cache[model] = {
                person_id: centroid(profile["samples"])
                for person_id, profile in self._profiles.items()
                if profile["model"] == model and profile["samples"]
            }
        return self._cache[model]

    async def async_add(
        self, person_id: str, model: str, samples: Sequence[Sequence[float]]
    ) -> None:
        """Add samples to a profile. Samples of another model are replaced."""
        old = self._profiles.get(person_id)
        kept = old["samples"] if old and old["model"] == model else []
        new = [[round(value, 6) for value in normalise(sample)] for sample in samples]
        self._profiles[person_id] = {
            "model": model,
            "samples": [*kept, *new][-MAX_SAMPLES:],
            "updated": dt_util.utcnow().isoformat(),
        }
        await self._async_save()

    async def async_remove(self, person_id: str) -> bool:
        """Delete a profile, and say whether there was one."""
        if self._profiles.pop(person_id, None) is None:
            return False
        await self._async_save()
        return True

    async def async_delete_all(self) -> None:
        """Remove the file with every voice."""
        self._profiles = {}
        self._cache.clear()
        await self._store.async_remove()

    async def _async_save(self) -> None:
        self._cache.clear()
        # Saved at once: a deleted voice must not survive a crash.
        await self._store.async_save({"profiles": self._profiles})
