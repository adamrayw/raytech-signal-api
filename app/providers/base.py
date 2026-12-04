from abc import ABC, abstractmethod


class MarketDataProvider(ABC):

    @abstractmethod
    def get_stock(self, symbol: str):
        pass

    @abstractmethod
    def get_history(
        self,
        symbol: str,
        period: str = "6mo",
        interval: str = "1d",
    ):
        pass
