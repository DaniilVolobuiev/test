from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    upstream_url: str = "http://httpbin:8080"
    connect_timeout: float = 3.0
    read_timeout: float = 10.0


settings = Settings()
