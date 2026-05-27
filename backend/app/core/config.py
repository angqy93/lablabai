from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    bright_data_api_key: str = ""
    bright_data_serp_zone: str = "serp_api1"
    bright_data_browser_wss: str = ""
    azure_api_key: str = ""
    azure_api_base: str = ""
    azure_api_version: str = "2024-12-01-preview"
    azure_deployment_name: str = "DeepSeek-R1"

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()
