from fastapi import APIRouter
from pydantic import BaseModel, Field, StrictInt, field_validator

router = APIRouter()


class MatrixInput(BaseModel):
    matrix: list[list[StrictInt]] = Field(min_length=1, max_length=100)

    @field_validator("matrix")
    @classmethod
    def validate_matrix(cls, rows):
        width = len(rows[0])
        if not 1 <= width <= 100 or any(len(row) != width for row in rows):
            raise ValueError("Матрица должна быть прямоугольной, до 100×100")
        return rows


class Element(BaseModel):
    value: int
    row: int
    column: int


class MatrixResult(BaseModel):
    transposed: list[list[int]]
    minimum: Element
    maximum: Element


class MatrixResponse(BaseModel):
    data: MatrixResult


@router.post("/api/v1/tasks/matrix", response_model=MatrixResponse, tags=["Задание № 29"])
def analyze_matrix(payload: MatrixInput):
    """Транспонирование, минимум и максимум. Индексы от нуля, при равенстве — первое вхождение."""
    rows = payload.matrix
    minimum = maximum = Element(value=rows[0][0], row=0, column=0)
    for row_index, row in enumerate(rows):
        for column_index, value in enumerate(row):
            if value < minimum.value:
                minimum = Element(value=value, row=row_index, column=column_index)
            if value > maximum.value:
                maximum = Element(value=value, row=row_index, column=column_index)
    return {"data": MatrixResult(
        transposed=[list(column) for column in zip(*rows)],
        minimum=minimum,
        maximum=maximum,
    )}
