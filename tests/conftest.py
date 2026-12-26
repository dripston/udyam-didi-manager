import os
import tempfile
from pathlib import Path

import pytest

_tmp = Path(tempfile.mkdtemp()) / "test.db"
os.environ["DIDI_DB_PATH"] = str(_tmp)
os.environ["DIDI_DISABLE_SCHEDULER"] = "1"
os.environ["DIDI_TOOL_KEY"] = "test-key"
# Never place real calls or send real WhatsApp messages from tests.
for k in ("SARVAM_WORKSPACE_API_KEY", "WHATSAPP_TOKEN"):
    os.environ[k] = ""


@pytest.fixture()
def seeded():
    from app import config
    config.DB_PATH = _tmp
    config.DIDI_TOOL_KEY = "test-key"
    config.SARVAM_WORKSPACE_API_KEY = ""
    config.WHATSAPP_TOKEN = ""
    from scripts.seed_demo import seed
    seed("+919111111111", reset=True)
    yield "lakshmi"
