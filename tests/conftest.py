import os, sys
os.environ["GROQ_API_KEY"] = ""
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import pytest
from halal_lens.knowledge import KnowledgeBase

@pytest.fixture(scope="session")
def kb(tmp_path_factory):
    return KnowledgeBase(tmp_path_factory.mktemp("chroma"))
