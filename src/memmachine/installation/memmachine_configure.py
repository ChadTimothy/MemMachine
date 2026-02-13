"""MemMachine installation and configuration script."""

import logging
import os
import platform
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from abc import ABC, abstractmethod
from pathlib import Path

import psutil
import requests

from memmachine import setup_nltk
from memmachine.installation.configuration_wizard import (
    ConfigurationWizard,
)
from memmachine.installation.utilities import (
    ScriptType,
)

logger = logging.getLogger("MemMachineInstaller")


def get_memmachine_config_dir() -> str:
    """Get the MemMachine configuration directory path."""
    return str(Path("~/.config/memmachine").expanduser())


class Installer(ABC):
    """Abstract base class for MemMachine installers."""

    def __init__(self) -> None:
        """Initialize Installer with default installation directory."""
        self.install_dir = str(Path("memmachine-dependencies").resolve())



    @abstractmethod
    def get_run_script_type(self) -> ScriptType:
        """Get the script type for the installer."""



    def install(self, prompt: bool = True) -> None:
        """Install and configure MemMachine."""
        wizard_args = ConfigurationWizard.Params(
            destination=get_memmachine_config_dir(),
            prompt=prompt,
        )
        wizard = ConfigurationWizard(wizard_args)
        wizard.run_wizard()

        logger.info("MemMachine installation and configuration completed.")


class LinuxEnvironment:
    """Environment utilities for Linux installation."""

    def download_file(self, url: str, dest: str) -> None:
        """Download file on Linux."""
        urllib.request.urlretrieve(url, dest)

    def extract_tar(self, tar_path: str, extract_to: str) -> None:
        """Extract a .tar.gz file on Linux or macOS."""
        with tarfile.open(tar_path, "r:gz") as tar_ref:
            tar_ref.extractall(extract_to)






class LinuxInstaller(Installer):
    """Installer for Linux using system package managers."""

    def __init__(self, environment: LinuxEnvironment | None = None) -> None:
        """Initialize LinuxInstaller with default installation directory."""
        super().__init__()
        self.environment = environment or LinuxEnvironment()

    def get_run_script_type(self) -> ScriptType:
        """Get the script type for Linux."""
        return ScriptType.BASH

    @staticmethod
    def find_jdk21_dir(install_dir: str) -> Path:
        """
        Find the JDK 21 directory whose name starts with 'jdk-21'.

        Falls back to install_dir/jdk-21 if nothing found.
        """
        base = Path(install_dir)

        for entry in base.iterdir():
            if entry.is_dir() and entry.name.startswith("jdk-21"):
                return entry

        # fallback if not found
        return base / "jdk-21"




class MacosEnvironment(LinuxEnvironment):
    """Environment utilities for macOS installation."""


class MacosInstaller(Installer):
    """Installer for macOS using manual download."""

    def __init__(self, environment: MacosEnvironment | None = None) -> None:
        """Initialize MacosInstaller with default installation directory."""
        super().__init__()
        self.environment = environment or MacosEnvironment()

    def get_run_script_type(self) -> ScriptType:
        """Get the script type for macOS."""
        return ScriptType.BASH




class WindowsEnvironment:
    """Environment utilities for Windows installation."""

    def download_file(self, url: str, dest: str) -> None:
        """Download file on Windows."""
        urllib.request.urlretrieve(url, dest)

    def extract_zip(self, zip_path: str, extract_to: str) -> None:
        """Extract zip file on Windows."""
        with zipfile.ZipFile(zip_path, "r") as zip_ref:
            zip_ref.extractall(extract_to)




class WindowsInstaller(Installer):
    """Installer for Windows using PowerShell."""

    def __init__(self, environment: WindowsEnvironment | None = None) -> None:
        """Initialize WindowsInstaller with default installation directory."""
        super().__init__()
        self.install_dir = os.environ.get("LOCALAPPDATA", "")
        self.install_dir = str(Path(self.install_dir, "MemMachine"))
        self.environment = environment or WindowsEnvironment()

    def get_run_script_type(self) -> ScriptType:
        """Get the script type for Windows."""
        return ScriptType.POWERSHELL




def install_memmachine() -> None:
    """Install and configure MemMachine based on the operating system."""
    system = platform.system()
    if system == "Windows":
        WindowsInstaller().install()
    elif system == "Darwin":
        MacosInstaller().install()
    elif system == "Linux":
        LinuxInstaller().install()
    else:
        raise RuntimeError(f"Unsupported operating system: {system}")


def main() -> None:
    """Execute the MemMachine installation and configuration script."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        handlers=[logging.StreamHandler()],
    )
    try:
        install_memmachine()
        setup_nltk()
        logger.info("MemMachine setup complete.")
        logger.info("Use 'memmachine-server' to start the API server.")
    except KeyboardInterrupt:
        logger.warning("Configuration cancelled by user.")
        sys.exit(130)  # Standard exit code for Ctrl+C
    except RuntimeError:
        logger.exception("Configuration failed")
        sys.exit(1)


if __name__ == "__main__":
    main()
