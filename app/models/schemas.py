from pydantic import BaseModel


class StockResponse(BaseModel):

    symbol: str
    yahoo_symbol: str

    name: str

    market: str
    currency: str

    price: float

    previous_close: float

    change: float
    change_percent: float

    open: float
    high: float
    low: float

    volume: int
