import os
from functools import lru_cache

from fb_data import DataServerClient


@lru_cache
def get_data_client() -> DataServerClient:
    return DataServerClient(
        base_url=os.environ.get("FB_DATA_BASE_URL", "https://kite.data.flameback.co.in/"),
        token=os.environ["FB_DATA_TOKEN"],
    )