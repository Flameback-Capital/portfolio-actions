import os
from functools import lru_cache

from fb_data import DataServerClient


@lru_cache
def get_data_client() -> DataServerClient:
    return DataServerClient(
        base_url=os.environ["FBC_KITE_DATA_SERVICE_URL"],
        token=os.environ["FBC_KITE_DATA_SERVICE_TOKEN"],
    )
