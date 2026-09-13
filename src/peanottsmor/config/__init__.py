"""Settings and path resolution. No absolute paths anywhere else."""
"""Runtime configuration."""

from .settings import Settings, SettingsError

__all__ = ["Settings", "SettingsError"]
