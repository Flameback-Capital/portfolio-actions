import sys
from types import ModuleType
from unittest.mock import MagicMock

fb_mock = MagicMock()
sys.modules["fb_data"] = fb_mock

portfolio_actions_pkg = ModuleType("portfolio_actions")
portfolio_actions_pkg.__path__ = ["src"]
sys.modules["portfolio_actions"] = portfolio_actions_pkg

import src

sys.modules["portfolio_actions"] = src