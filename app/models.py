"""Modelos (validação) dos projetos de teste."""

import re
import unicodedata
from typing import Literal, Optional, Union

from pydantic import BaseModel, Field, field_validator

StepType = Literal[
    "goto",
    "wait_for",
    "fill",
    "select",
    "click",
    "check",
    "press",
    "assert_visible",
    "assert_text",
    "assert_url",
    "screenshot",
    "save_session",
    "wait",
]


class Step(BaseModel):
    type: StepType
    name: Optional[str] = None          # rótulo opcional para o dashboard
    selector: Optional[str] = None      # CSS, text=..., [data-testid=...]
    value: Optional[str] = None         # texto, opção, tecla, trecho esperado
    url: Optional[str] = None
    timeout_ms: Optional[int] = Field(default=None, gt=0)
    # Em `wait`: duração da espera. Nos demais: espera DEPOIS do passo (None = usa step_delay_s do projeto).
    wait_s: Optional[float] = Field(default=None, ge=0, le=3600)
    # None = segue screenshot_every_step do projeto; True/False sobrescreve.
    screenshot: Optional[bool] = None


class Variable(BaseModel):
    value: str
    secret: bool = False


class Webhook(BaseModel):
    type: Literal["slack", "teams"]
    url: str
    notify_on: list[Literal["success", "failure"]] = ["success", "failure"]


class TestCase(BaseModel):
    __test__ = False  # evita coleta indevida pelo pytest
    name: str
    reuse_session: bool = False
    steps: list[Step] = []


class Project(BaseModel):
    name: str
    start_url: str
    headless: bool = False
    default_timeout_ms: int = Field(default=10000, gt=0)
    stop_on_first_failure: bool = False
    step_delay_s: float = Field(default=0, ge=0, le=3600)
    screenshot_every_step: bool = False
    screenshot_quality: int = Field(default=50, ge=10, le=95)   # JPEG
    keep_screenshots_runs: int = Field(default=20, ge=1, le=1000)
    webhook: Optional[Webhook] = None
    # aceita "chave": "valor" ou "chave": {"value": "...", "secret": true}
    variables: dict[str, Union[str, Variable]] = {}
    tests: list[TestCase] = []

    @field_validator("name")
    @classmethod
    def _name_not_empty(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("O nome do projeto não pode ser vazio.")
        return v.strip()

    def total_steps(self) -> int:
        return sum(len(t.steps) for t in self.tests)

    def resolved_variables(self) -> dict[str, Variable]:
        out: dict[str, Variable] = {}
        for key, val in self.variables.items():
            out[key] = val if isinstance(val, Variable) else Variable(value=val)
        return out


def slugify(name: str) -> str:
    """Nome -> slug seguro para nome de arquivo (sem path traversal)."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text or "projeto"


SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def is_valid_slug(slug: str) -> bool:
    return bool(SLUG_RE.match(slug))
