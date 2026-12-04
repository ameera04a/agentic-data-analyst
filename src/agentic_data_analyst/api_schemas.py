from pydantic import BaseModel, Field, ConfigDict


class AskRequest(BaseModel):
    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    question: str = Field(
        min_length=1,
        max_length=2000,
    )


class AskResponse(BaseModel):
    answer: str
    sql: str
    execution_success: bool
    retry_count: int


class HealthResponse(BaseModel):
    status: str