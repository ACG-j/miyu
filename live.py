"""Real CLI sessions. PROVIDER_URL and PROVIDER_KEY come from the environment."""

import json
import os

driver = os.environ.get("DRIVER", "openai-chat")
model = os.environ.get("MODEL", "deepseek-flash")
config = f"""[models]
chat = "synthetic/{model}"
[providers.synthetic]
driver = {json.dumps(driver)}
base_url = {json.dumps(os.environ.pop("PROVIDER_URL"))}
key = {{secret="fixture-credential"}}
[providers.synthetic.models."{model}"]
window = 128000
"""
if model == "deepseek-flash":
    config += (
        'price = {input = 0.15, cache_read = 0.003, output = 0.60, currency = "USD"}\n'
    )
credentials = (
    "fixture-credential = " + json.dumps(os.environ.pop("PROVIDER_KEY")) + "\n"
)
