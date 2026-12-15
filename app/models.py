from pydantic import BaseModel, ConfigDict


class PatchedGet(BaseModel):
    model_config = ConfigDict(extra="allow")

    patched: bool = True


class PostResult(BaseModel):
    form: dict[str, str | list[str]]
    origin: str


class ErrorResponse(BaseModel):
    detail: str
