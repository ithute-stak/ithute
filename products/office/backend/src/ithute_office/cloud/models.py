"""Validated editable documents and version requests."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Cell = Annotated[
    str, StringConstraints(pattern=r"^[A-Z](?:[1-9]\d?|1\d\d|2[0-4]\d|250)$")
]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Style(Model):
    bold: bool = False
    italic: bool = False
    underline: bool = False
    highlight: bool = False
    size: int = Field(default=12, ge=8, le=48)
    color: str = Field(default="172D29", pattern="^[0-9A-F]{6}$")


class Page(Model):
    title: str = Field(max_length=4000)
    text: str = Field(max_length=240000)
    cells: dict[Cell, Annotated[str, StringConstraints(max_length=512)]] = Field(
        max_length=6500
    )
    fx: dict[Cell, bool] = Field(default_factory=dict, max_length=6500)
    formats: list[Style] = Field(default_factory=list, max_length=1200)
    align: Literal["left", "center", "right", "both"] = "left"
    theme: int = Field(default=0, ge=0, le=3)
    layout: int = Field(default=0, ge=0, le=2)


class Library(Model):
    address: str = Field(min_length=1, max_length=320)
    kind: Literal["docx", "xlsx", "pptx"]


class Document(Library):
    scope: str = Field(pattern="^[0-9a-f]{64}$")
    document: str = Field(pattern="^[0-9a-f]{32}$")


class Revision(Document):
    revision: int = Field(ge=1, le=2147483646)


class Snapshot(Document):
    previous: int = Field(ge=0, le=2147483645)
    title: str = Field(
        min_length=1, max_length=140, pattern=r'^[^\\/:*?"<>|\x00-\x1f\x7f]+$'
    )
    pages: list[Page] = Field(min_length=1, max_length=80)

    @model_validator(mode="after")
    def check_shape(self):
        if (
            not self.title.strip()
            or len(self.pages) > {"docx": 1, "xlsx": 20, "pptx": 80}[self.kind]
        ):
            raise ValueError("Invalid Office document")
        for page in self.pages:
            if page.formats and (
                self.kind != "docx" or len(page.formats) != page.text.count("\n") + 1
            ):
                raise ValueError("Invalid paragraph data")
            if (page.cells or page.fx) and self.kind != "xlsx":
                raise ValueError("Unexpected cells")
            if any(
                not page.cells.get(k, "").startswith("=")
                for k, enabled in page.fx.items()
                if enabled
            ):
                raise ValueError("Invalid formula flag")
        return self
