import  os

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from app.providers.idx_edge import IDXEdgeProvider
from app.services.analysis import analyze_stock

from starlette.middleware.sessions import SessionMiddleware

from app.models import (
    User,
    WatchlistItem,
    Alert,
    Notification,
)

from app.database import Base, engine
from app.routes.auth import router as auth_router
from app.routes.alerts import router as alerts_router
from app.routes.watchlist import router as watchlist_router
from app.routes.notifications import router as notifications_router

from pydantic import BaseModel, Field

from app.services.chat_ai import (
    ChatAIService,
    ChatAIError,
)

from app.services.signal_ai import (
    SignalAIService,
    SignalAIError,
)

app = FastAPI(
    title="Raytech Signal API",
    description="Market intelligence backend for Raytech Signal.",
    version="0.1.0",
)

Base.metadata.create_all(
    bind=engine
)

app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ["SESSION_SECRET"],
    session_cookie="raytech_oauth_state",
    max_age=600,
    same_site="lax",
    https_only=True,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://stock.raytech.cloud",
        "http://localhost:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(watchlist_router)
app.include_router(alerts_router)
app.include_router(notifications_router)

provider = IDXEdgeProvider()
signal_ai = SignalAIService()
chat_ai = ChatAIService()

class ChatHistoryItem(BaseModel):
    role: str
    content: str


class StockChatRequest(BaseModel):
    message: str = Field(
        min_length=1,
        max_length=2000,
    )

    history: list[ChatHistoryItem] = Field(
        default_factory=list
    )

    mode: str = Field(default="chat")

@app.get("/")
def root():

    return {
        "service": "Raytech Signal API",
        "status": "online",
        "version": "0.1.0",
    }

@app.get("/stocks/search")
def search_stocks(q: str):

    try:
        results = provider.search(q)

    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        )

    return {
        "query": q,
        "count": len(results),
        "results": results,
    }

@app.get("/health")
def health():

    return {
        "status": "ok"
    }

@app.post("/stocks/{symbol}/chat")
def stock_chat(
    symbol: str,
    request: StockChatRequest,
):
    symbol = symbol.upper().strip()

    try:
        # =====================================================
        # STOCK
        # =====================================================

        stock = provider.get_stock(symbol)

        if not stock:
            raise HTTPException(
                status_code=404,
                detail="Data saham tidak tersedia.",
            )

        # =====================================================
        # TECHNICAL
        # =====================================================

        technical = None

        history = provider.get_history(
            symbol,
            period="1y",
            interval="1d",
        )

        if history is not None:
            technical = analyze_stock(history)

        # =====================================================
        # BROKER
        # =====================================================

        broker_summary = None

        try:
            broker_summary = (
                provider.get_broker_summary(
                    symbol=symbol,
                )
            )
        except RuntimeError:
            # Broker data optional.
            # Chat tetap dapat berjalan.
            broker_summary = None

        # =====================================================
        # COMPACT CONTEXT
        # =====================================================

        context = {
            "stock": {
                "symbol": stock.get("symbol"),
                "name": stock.get("name"),
                "price": stock.get("price"),
                "previous_close":
                    stock.get("previous_close"),
                "change":
                    stock.get("change"),
                "change_percent":
                    stock.get("change_percent"),
                "open":
                    stock.get("open"),
                "high":
                    stock.get("high"),
                "low":
                    stock.get("low"),
                "volume":
                    stock.get("volume"),
                "frequency":
                    stock.get("frequency"),
                "value":
                    stock.get("value"),
                "foreign_buy":
                    stock.get("foreign_buy"),
                "foreign_sell":
                    stock.get("foreign_sell"),
                "net_foreign":
                    stock.get("net_foreign"),
                "market_state":
                    stock.get("market_state"),
                "market_label":
                    stock.get("market_label"),
                "source_date":
                    stock.get("source_date"),
            },

            "technical": technical,

            "broker": None,
        }

        # Jangan kirim seluruh broker list.
        # Cukup yang relevan agar token tetap hemat.
        if broker_summary:
            context["broker"] = {
                "top_accumulation":
                    broker_summary.get(
                        "top_accumulation",
                        [],
                    )[:5],

                "top_distribution":
                    broker_summary.get(
                        "top_distribution",
                        [],
                    )[:5],
            }

        history_messages = [
            {
                "role": item.role,
                "content": item.content,
            }
            for item in request.history[-8:]
        ]

        result = chat_ai.chat(
            symbol=symbol,
            message=request.message.strip(),
            context=context,
            history=history_messages,
            mode=request.mode,
        )

        return {
            "symbol": symbol,
            "answer": result["answer"],
            "ai_assisted": True,
            "entry_plan": result.get("entry_plan"),
        }

    except ChatAIError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        )

    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        )

@app.get("/stocks/{symbol}")
def get_stock(symbol: str):

    try:
        data = provider.get_stock(symbol)

    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        )

    if not data:
        raise HTTPException(
            status_code=404,
            detail="Data saham tidak tersedia.",
        )

    return data

@app.get("/stocks/{symbol}/history")
def get_history(
    symbol: str,
    period: str = Query(default="6mo"),
    interval: str = Query(default="1d"),
):

    data = provider.get_history(
        symbol,
        period,
        interval,
    )

    if data is None:
        raise HTTPException(
            status_code=404,
            detail="Data historis tidak tersedia.",
        )

    result = []

    for index, row in data.iterrows():

        result.append({
            "date": index.isoformat(),
            "open": round(float(row["Open"]), 2),
            "high": round(float(row["High"]), 2),
            "low": round(float(row["Low"]), 2),
            "close": round(float(row["Close"]), 2),
            "volume": int(row["Volume"]),
        })

    return {
        "symbol": symbol.upper(),
        "period": period,
        "interval": interval,
        "data": result,
    }


@app.get("/stocks/{symbol}/analysis")
def get_analysis(symbol: str):

    try:
        history = provider.get_history(
            symbol,
            period="1y",
            interval="1d",
        )

    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        )

    if history is None:
        raise HTTPException(
            status_code=404,
            detail="Data saham tidak tersedia.",
        )

    analysis = analyze_stock(history)

    if analysis is None:
        raise HTTPException(
            status_code=422,
            detail="Data historis belum cukup untuk analisis.",
        )

    return {
        "symbol": symbol.upper(),
        "market": "IDX",
        **analysis,
    }

@app.get("/stocks/{symbol}/ai")
def get_ai_analysis(symbol: str):

    symbol = symbol.upper().strip()

    try:
        stock = provider.get_stock(symbol)

        if not stock:
            raise HTTPException(
                status_code=404,
                detail="Data saham tidak tersedia.",
            )

        history = provider.get_history(
            symbol,
            period="1y",
            interval="1d",
        )

        if history is None:
            raise HTTPException(
                status_code=404,
                detail="Data historis tidak tersedia.",
            )

        technical = analyze_stock(history)

        if technical is None:
            raise HTTPException(
                status_code=422,
                detail="Data belum cukup untuk analisis.",
            )

        result = signal_ai.generate(
            symbol=symbol,
            stock=stock,
            analysis=technical,
        )

        return result

    except SignalAIError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        )

    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        )

@app.get("/stocks/{symbol}/broker-summary")
def get_broker_summary(
    symbol: str,
    start_date: str | None = None,
    end_date: str | None = None,
):
    try:
        result = provider.get_broker_summary(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
        )

        return result

    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        )

@app.get("/stocks/{symbol}/broker-accumulation")
def get_broker_accumulation(
    symbol: str,
    start_date: str | None = None,
    end_date: str | None = None,
    top: int = 5,
    brokers: str | None = None,
):
    try:
        result = provider.get_broker_accumulation(
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            top=top,
            brokers=brokers,
        )

        return result

    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        )

@app.get("/market/movers")
def get_market_movers():

    try:
        return provider.get_movers()

    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        )

@app.get("/market/screener")
def get_market_screener():
    try:
        return provider.get_screener()

    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        )

@app.get("/market/quotes")
def get_market_quotes(codes: str):

    symbols = [
        item.strip()
        for item in codes.split(",")
        if item.strip()
    ]

    if not symbols:
        raise HTTPException(
            status_code=400,
            detail="Parameter codes wajib diisi.",
        )

    if len(symbols) > 20:
        raise HTTPException(
            status_code=400,
            detail="Maksimal 20 saham per request.",
        )

    try:
        return provider.get_price_list(symbols)

    except RuntimeError as exc:
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        )
