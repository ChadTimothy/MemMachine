"""Utility functions and constants for MemMachine installation scripts."""

from enum import Enum

LINUX_JDK_TAR_NAME = "jdk-21_linux-x64_bin.tar.gz"
LINUX_JDK_URL = f"https://download.oracle.com/java/21/latest/{LINUX_JDK_TAR_NAME}"
WINDOWS_JDK_ZIP_NAME = "jdk-21_windows-x64_bin.zip"
WINDOWS_JDK_URL = f"https://download.oracle.com/java/21/latest/{WINDOWS_JDK_ZIP_NAME}"


MACOS_JDK_TAR_NAME_X64 = "jdk-21_macos-x64_bin.tar.gz"
MACOS_JDK_URL_X64 = (
    f"https://download.oracle.com/java/21/latest/{MACOS_JDK_TAR_NAME_X64}"
)
MACOS_JDK_TAR_NAME_ARM64 = "jdk-21_macos-aarch64_bin.tar.gz"
MACOS_JDK_URL_ARM64 = (
    f"https://download.oracle.com/java/21/latest/{MACOS_JDK_TAR_NAME_ARM64}"
)




DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
DEFAULT_BEDROCK_MODEL = "openai.gpt-oss-20b-1:0"
DEFAULT_OLLAMA_MODEL = "llama3"
DEFAULT_OPENAI_EMBEDDING_MODEL = "text-embedding-3-small"
DEFAULT_BEDROCK_EMBEDDING_MODEL = "amazon.titan-embed-text-v2:0"
DEFAULT_OLLAMA_EMBEDDING_MODEL = "nomic-embed-text"
DEFAULT_OLLAMA_EMBEDDING_DIMENSIONS = 768



DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"


class ScriptType(Enum):
    """Enumeration of supported script types."""

    BASH = "bash"
    POWERSHELL = "powershell"


class ModelProvider(Enum):
    """Enumeration of supported language model providers."""

    OPENAI = "openai"
    BEDROCK = "bedrock"
    OLLAMA = "ollama"

    @classmethod
    def parse(cls, raw: str) -> "ModelProvider":
        """
        Parse user-provided input (case-insensitive) and map it to a ModelProvider.

        Falls back to OPENAI on invalid input.
        """
        if not raw:
            return cls.OPENAI

        raw = raw.strip().lower()

        mapping = {
            "openai": cls.OPENAI,
            "bedrock": cls.BEDROCK,
            "ollama": cls.OLLAMA,
        }

        return mapping.get(raw, cls.OPENAI)
