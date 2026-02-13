import logging
from pathlib import Path
from unittest.mock import patch

import pytest

from memmachine.installation.memmachine_configure import (
    ConfigurationWizard,
    LinuxEnvironment,
    LinuxInstaller,
    MacosEnvironment,
    MacosInstaller,
    WindowsEnvironment,
    WindowsInstaller,
)

MOCK_INSTALL_DIR = "C:\\Users\\TestUser\\MemMachine"
MOCK_LOCALDATA_DIR = "C:\\Users\\TestUser\\AppData\\Local"
MOCK_GPG_KEY_CONTENT = "mocked-gpg-key-content"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[logging.StreamHandler()],
)
logger = logging.getLogger("MemMachineInstaller")


def mock_wizard_run(self):
    Path(self.args.destination).mkdir(parents=True, exist_ok=True)
    Path(self.args.destination, "cfg.yml").touch()


def mock_wizard_init(self, args: ConfigurationWizard.Params):
    self.args = args


@pytest.fixture
def mock_wizard():
    with (
        patch.object(ConfigurationWizard, "__init__", mock_wizard_init),
        patch.object(ConfigurationWizard, "run_wizard", mock_wizard_run),
    ):
        yield


class MockWindowsEnvironment(WindowsEnvironment):
    def __init__(self):
        super().__init__()
        self.expected_install_dir = MOCK_INSTALL_DIR

    def download_file(self, url: str, dest: str):
        pass

    def extract_zip(self, zip_path: str, extract_to: str):
        pass


@patch("builtins.input")
def test_install_in_windows(mock_input, mock_wizard):
    mock_input.side_effect = [
        "y",  # Confirm installation
    ]
    environment = MockWindowsEnvironment()
    installer = WindowsInstaller(environment)
    installer.install_dir = MOCK_INSTALL_DIR
    installer.install()
    assert Path("~/.config/memmachine/cfg.yml").expanduser().exists()


@patch("builtins.input")
def test_install_in_windows_default_dir(mock_input, monkeypatch, mock_wizard):
    mock_input.side_effect = [
        "y",  # Confirm installation
        "",  # Use default install directory
    ]
    monkeypatch.setenv("LOCALAPPDATA", MOCK_LOCALDATA_DIR)
    environment = MockWindowsEnvironment()
    neo4j_path = Path(MOCK_LOCALDATA_DIR, "MemMachine", "Neo4j")
    environment.expected_install_dir = str(neo4j_path)
    installer = WindowsInstaller(environment)
    installer.install()
    assert Path("~/.config/memmachine/cfg.yml").expanduser().exists()


class MockMacOSEnvironment(MacosEnvironment):
    def __init__(self):
        super().__init__()
    def download_file(self, url: str, dest: str) -> None:
        pass

    def extract_tar(self, tar_path: str, extract_to: str) -> None:
        pass


@patch("builtins.input")
@patch("platform.machine")
def test_install_in_macos(mock_machine, mock_input, mock_wizard):
    mock_input.side_effect = [
        "y",  # Confirm installation
    ]
    mock_machine.return_value = "arm64"
    environment = MockMacOSEnvironment()
    installer = MacosInstaller(environment)
    installer.install()
    assert Path("~/.config/memmachine/cfg.yml").expanduser().exists()


@patch("builtins.input")
@patch("platform.machine")
def test_install_in_macos_x64(mock_machine, mock_input, mock_wizard):
    mock_input.side_effect = [
        "y",  # Confirm installation
    ]
    mock_machine.return_value = "x86_64"
    environment = MockMacOSEnvironment()
    installer = MacosInstaller(environment)
    installer.install()
    assert Path("~/.config/memmachine/cfg.yml").expanduser().exists()





class MockLinuxEnvironment(LinuxEnvironment):
    pass



@patch("builtins.input")
def test_install_in_linux(mock_input, mock_wizard):
    mock_input.side_effect = [
        "y",  # Confirm installation
    ]
    environment = MockLinuxEnvironment()
    installer = LinuxInstaller(environment)
    installer.install()
    assert Path("~/.config/memmachine/cfg.yml").expanduser().exists()

