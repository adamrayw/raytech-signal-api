import hashlib
import json
import os
import re
import time
from typing import Any

import httpx


APPVERSE_BASE_URL = "https://ai.appverse.id/v1"
APPVERSE_MODEL = "tokenplan/deepseek-v4.1-flash-uncensored"
AI_TIMEOUT = 120.0
CACHE_TTL = 15 * 60

_cache: dict[str, dict[str, Any]] = {}


class SignalAIError(Exception):
    pass


class SignalAIService:
    def __init__(self):
        # Defensive cleanup: aman walaupun .env tidak sengaja memakai quote.
        self.api_key = (
            os.getenv("APPVERSE_API_KEY", "")
            .strip()
            .strip('"')
            .strip("'")
        )

        self.base_url = (
            os.getenv("APPVERSE_BASE_URL", APPVERSE_BASE_URL)
            .strip()
            .strip('"')
            .strip("'")
            .rstrip("/")
        )

        self.url = f"{self.base_url}/chat/completions"

        self.model = (
            os.getenv("APPVERSE_MODEL", APPVERSE_MODEL)
            .strip()
            .strip('"')
            .strip("'")
        )

        if not self.api_key:
            raise RuntimeError(
                "APPVERSE_API_KEY belum dikonfigurasi."
            )

    # =========================================================
    # CACHE
    # =========================================================

    @staticmethod
    def _cache_key(
        symbol: str,
        stock: dict,
        analysis: dict,
    ) -> str:
        payload = {
            "symbol": symbol,
            "source_date": stock.get("source_date"),
            "price": stock.get("price"),
            "market_state": stock.get("market_state"),
            "net_foreign": stock.get("net_foreign"),
            "trend": analysis.get("trend"),
            "momentum": analysis.get("momentum"),
            "rsi_14": analysis.get("rsi_14"),
            "ema_20": analysis.get("ema_20"),
            "ema_50": analysis.get("ema_50"),
            "volume_ratio": analysis.get("volume_ratio"),
            "support": analysis.get("support"),
            "resistance": analysis.get("resistance"),
        }

        raw = json.dumps(
            payload,
            sort_keys=True,
            ensure_ascii=False,
            default=str,
        )

        digest = hashlib.sha256(
            raw.encode("utf-8")
        ).hexdigest()[:20]

        return f"{symbol}:{digest}"

    @staticmethod
    def _get_cache(key: str):
        item = _cache.get(key)

        if not item:
            return None

        if time.time() - item["created_at"] > CACHE_TTL:
            del _cache[key]
            return None

        return item["data"]

    @staticmethod
    def _set_cache(key: str, data: dict):
        _cache[key] = {
            "created_at": time.time(),
            "data": data,
        }

    # =========================================================
    # HELPERS
    # =========================================================

    @staticmethod
    def _to_float(value, default=0.0) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default

    @staticmethod
    def _format_number_id(
        value: float,
        decimals: int = 0,
    ) -> str:
        formatted = f"{value:,.{decimals}f}"

        return (
            formatted
            .replace(",", "X")
            .replace(".", ",")
            .replace("X", ".")
        )

    # =========================================================
    # DETERMINISTIC FACT ENGINE
    # =========================================================

    def _build_facts(
        self,
        stock: dict,
        analysis: dict,
    ) -> dict:
        price = self._to_float(stock.get("price"))

        ema20 = self._to_float(
            analysis.get("ema_20")
        )

        ema50 = self._to_float(
            analysis.get("ema_50")
        )

        rsi = self._to_float(
            analysis.get("rsi_14")
        )

        volume_ratio = self._to_float(
            analysis.get("volume_ratio"),
            1.0,
        )

        net_foreign = self._to_float(
            stock.get("net_foreign")
        )

        support_distance = self._to_float(
            analysis.get("support_distance_percent"),
            999.0,
        )

        resistance_distance = self._to_float(
            analysis.get("resistance_distance_percent"),
            999.0,
        )

        # -----------------------------
        # Structure
        # -----------------------------

        if price > ema20 > ema50:
            structure = "bullish"

        elif price < ema20 < ema50:
            structure = "bearish"

        else:
            structure = "mixed"

        # -----------------------------
        # RSI state
        # -----------------------------

        if rsi >= 70:
            momentum_state = "overbought"

        elif rsi <= 30:
            momentum_state = "oversold"

        elif rsi < 45:
            momentum_state = "weak"

        elif rsi > 55:
            momentum_state = "strong"

        else:
            momentum_state = "neutral"

        # -----------------------------
        # Volume state
        # -----------------------------

        if volume_ratio >= 1.5:
            volume_state = "high"

        elif volume_ratio <= 0.7:
            volume_state = "low"

        else:
            volume_state = "normal"

        # -----------------------------
        # Foreign flow
        # -----------------------------

        if net_foreign > 0:
            foreign_state = "net_buy"

        elif net_foreign < 0:
            foreign_state = "net_sell"

        else:
            foreign_state = "neutral"

        market_state = (
            stock.get("market_state")
            or "unknown"
        )

        return {
            "structure": structure,
            "momentum": momentum_state,
            "volume": volume_state,
            "foreign_flow": foreign_state,
            "market_state": market_state,
            "near_support": support_distance <= 3.0,
            "near_resistance": resistance_distance <= 3.0,
        }

    # =========================================================
    # DETERMINISTIC TEXT
    # =========================================================

    def _fallback_ai(self, facts: dict) -> dict:
        structure = facts["structure"]
        momentum = facts["momentum"]
        market_state = facts["market_state"]

        structure_text = {
            "bullish":
                "Struktur teknikal masih cenderung bullish.",

            "bearish":
                "Struktur teknikal masih cenderung bearish.",

            "mixed":
                "Struktur teknikal masih bercampur dan belum menunjukkan arah yang dominan.",
        }[structure]

        momentum_text = {
            "overbought":
                "Momentum berada pada kondisi yang relatif tinggi dan perlu diperhatikan terhadap potensi perubahan kekuatan.",

            "oversold":
                "Momentum berada pada kondisi yang relatif rendah dan tekanan harga masih perlu diperhatikan.",

            "weak":
                "Momentum masih cenderung lemah dan belum menunjukkan penguatan yang jelas.",

            "strong":
                "Momentum menunjukkan penguatan dibanding kondisi netral.",

            "neutral":
                "Momentum berada pada kondisi relatif netral tanpa dominasi yang kuat.",
        }[momentum]

        if market_state == "closed":
            market_text = (
                "Pasar sudah tutup sehingga analisis menggunakan "
                "kondisi data perdagangan terakhir."
            )

        elif market_state == "open":
            market_text = (
                "Pasar sedang berlangsung sehingga kondisi teknikal "
                "masih dapat berubah selama sesi perdagangan."
            )

        else:
            market_text = (
                "Status sesi pasar tidak menjadi dasar utama "
                "dalam interpretasi teknikal ini."
            )

        return {
            "ringkasan": (
                f"{structure_text} {momentum_text}"
            ),
            "kondisi_pasar": market_text,
            "momentum": momentum_text,
        }

    def _foreign_flow_text(self, facts: dict) -> str:
        state = facts["foreign_flow"]

        if state == "net_buy":
            return (
                "Foreign flow pada data terakhir mencatat net buy asing. "
                "Informasi ini digunakan sebagai konteks aktivitas transaksi, "
                "bukan sebagai konfirmasi arah harga."
            )

        if state == "net_sell":
            return (
                "Foreign flow pada data terakhir mencatat net sell asing. "
                "Informasi ini digunakan sebagai konteks aktivitas transaksi, "
                "bukan sebagai konfirmasi arah harga."
            )

        return (
            "Foreign flow pada data terakhir relatif netral. "
            "Informasi ini tidak digunakan sebagai konfirmasi arah harga."
        )

    def _build_risks(self, facts: dict) -> list[str]:
        risks: list[str] = []

        if facts["structure"] == "bearish":
            risks.append(
                "Struktur harga masih berada dalam kondisi bearish."
            )

        elif facts["structure"] == "mixed":
            risks.append(
                "Struktur harga belum menunjukkan arah teknikal yang dominan."
            )

        if facts["momentum"] == "weak":
            risks.append(
                "Momentum belum menunjukkan penguatan yang jelas."
            )

        elif facts["momentum"] == "oversold":
            risks.append(
                "Momentum berada pada kondisi rendah sehingga volatilitas tetap perlu diperhatikan."
            )

        elif facts["momentum"] == "overbought":
            risks.append(
                "Momentum berada pada kondisi tinggi sehingga perubahan kekuatan perlu diperhatikan."
            )

        if facts["near_support"]:
            risks.append(
                "Harga berada dekat area support sehingga risiko breakdown perlu diperhatikan."
            )

        if facts["near_resistance"]:
            risks.append(
                "Harga berada dekat area resistance sehingga kemampuan breakout perlu dikonfirmasi."
            )

        if facts["volume"] == "high":
            risks.append(
                "Aktivitas volume berada di atas rata-rata sehingga pergerakan dapat menjadi lebih aktif."
            )

        if facts["foreign_flow"] == "net_sell":
            risks.append(
                "Foreign flow pada data terakhir mencatat net sell asing."
            )

        if not risks:
            risks.append(
                "Belum terdapat satu sinyal teknikal yang cukup dominan untuk dijadikan kesimpulan tunggal."
            )

        return risks[:4]

    # =========================================================
    # AI OUTPUT VALIDATION
    # =========================================================

    @staticmethod
    def _validate_ai_text(data: dict) -> bool:
        required = {
            "ringkasan",
            "kondisi_pasar",
            "momentum",
        }

        if set(data.keys()) != required:
            return False

        banned_patterns = [
            r"\bstrong buy\b",
            r"\bstrong sell\b",
            r"\bbuy\b",
            r"\bsell\b",
            r"\bbeli\b",
            r"\bjual\b",
            r"\btarget harga\b",
            r"\bpasti naik\b",
            r"\bpasti turun\b",
            r"\bakan naik\b",
            r"\bakan turun\b",
        ]

        for key in required:
            value = data.get(key)

            if not isinstance(value, str):
                return False

            value = value.strip()

            if not value:
                return False

            if len(value) > 500:
                return False

            # AI tidak boleh menghasilkan angka sama sekali.
            if any(char.isdigit() for char in value):
                return False

            lowered = value.lower()

            for pattern in banned_patterns:
                if re.search(pattern, lowered):
                    return False

        return True

    @staticmethod
    def _parse_json_content(content: str) -> dict:
        content = content.strip()

        if content.startswith("```"):
            content = re.sub(
                r"^```(?:json)?\s*",
                "",
                content,
                flags=re.IGNORECASE,
            )

            content = re.sub(
                r"\s*```$",
                "",
                content,
            )

        return json.loads(content)

    # =========================================================
    # APPVERSE
    # =========================================================

    def _request_ai(self, facts: dict) -> tuple[dict, str]:
        # AI hanya menerima fakta kategorikal.
        # Tidak ada harga, RSI, EMA, support, resistance,
        # volume absolut, foreign value, atau angka lainnya.

        ai_context = {
            "structure": facts["structure"],
            "momentum": facts["momentum"],
            "volume": facts["volume"],
            "market_state": facts["market_state"],
            "near_support": facts["near_support"],
            "near_resistance": facts["near_resistance"],
        }

        system_prompt = """
Kamu adalah Signal AI milik Raytech Signal.

Tugasmu hanya menjelaskan fakta kategorikal yang sudah ditentukan
oleh mesin analisis Raytech Signal.

ATURAN MUTLAK:

1. Jangan melakukan perhitungan.
2. Jangan membuat atau menyebut angka apa pun.
3. Jangan menyebut harga, RSI, EMA, support, resistance,
   volume numerik, target harga, atau nilai transaksi.
4. Jangan menambahkan fakta yang tidak tersedia.
5. Jangan membuat hubungan sebab-akibat yang tidak diberikan.
6. Jangan memberikan rekomendasi beli atau jual.
7. Jangan menggunakan Buy, Sell, Strong Buy, atau Strong Sell.
8. Jangan membuat prediksi pasti.
9. Jangan mengatakan harga pasti akan naik atau turun.
10. Jangan mengklaim foreign flow sebagai penyebab arah harga.
11. Jangan menyebut dirimu sebagai penasihat investasi.
12. Gunakan Bahasa Indonesia profesional, natural, dan singkat.
13. Interpretasikan kondisi sebagai keadaan teknikal saat ini,
    bukan sebagai rekomendasi investasi.

Kamu hanya boleh menghasilkan:
- ringkasan
- kondisi_pasar
- momentum

Balas HANYA dengan objek JSON valid tanpa markdown atau teks lain,
dengan kunci persis: ringkasan, kondisi_pasar, momentum.

Semua angka dan skenario harga akan dibuat sendiri oleh backend Raytech.
"""

        user_prompt = (
            "Jelaskan fakta teknikal berikut tanpa menambahkan "
            "angka atau fakta baru:\n\n"
            + json.dumps(
                ai_context,
                ensure_ascii=False,
                indent=2,
            )
        )

        payload = {
            "model": self.model,

            "messages": [
                {
                    "role": "system",
                    "content": system_prompt,
                },
                {
                    "role": "user",
                    "content": user_prompt,
                },
            ],

            "temperature": 0.1,
        }

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        try:
            response = httpx.post(
                self.url,
                headers=headers,
                json=payload,
                timeout=AI_TIMEOUT,
            )

        except httpx.RequestError as exc:
            raise SignalAIError(
                f"Gagal menghubungi Signal AI: {exc}"
            ) from exc

        if response.status_code == 429:
            raise SignalAIError(
                "Kuota Signal AI sedang penuh. "
                "Coba beberapa saat lagi."
            )

        if response.status_code != 200:
            raise SignalAIError(
                "Layanan AI mengembalikan HTTP "
                f"{response.status_code}: "
                f"{response.text[:300]}"
            )

        try:
            body = response.json()
            message = body["choices"][0]["message"]

            if not isinstance(message, dict):
                raise TypeError("message bukan objek")

        except (
            ValueError,
            KeyError,
            IndexError,
            TypeError,
            AttributeError,
        ) as exc:
            raise SignalAIError(
                "Respons AI tidak dapat diproses."
            ) from exc

        # Sebagian model reasoning mengisi content kosong dan
        # menaruh teks di reasoning_content.
        content = (
            message.get("content")
            or message.get("reasoning_content")
            or ""
        )

        try:
            if not isinstance(content, str) or not content.strip():
                raise ValueError("content kosong")

            result = self._parse_json_content(content)

        except (
            ValueError,
            json.JSONDecodeError,
        ) as exc:
            raise SignalAIError(
                "Respons AI tidak dapat diproses."
            ) from exc

        return result, body.get(
            "model",
            self.model,
        )

    # =========================================================
    # PUBLIC GENERATE
    # =========================================================

    def generate(
        self,
        symbol: str,
        stock: dict,
        analysis: dict,
    ):
        symbol = symbol.upper().strip()

        cache_key = self._cache_key(
            symbol,
            stock,
            analysis,
        )

        cached = self._get_cache(cache_key)

        if cached:
            return {
                **cached,
                "cached": True,
            }

        facts = self._build_facts(
            stock,
            analysis,
        )

        fallback_used = False

        try:
            ai_text, model_used = self._request_ai(
                facts
            )

            if not self._validate_ai_text(ai_text):
                ai_text = self._fallback_ai(facts)
                fallback_used = True

        except SignalAIError:
            # Core Signal tetap bekerja walaupun AI provider bermasalah.
            ai_text = self._fallback_ai(facts)
            model_used = None
            fallback_used = True

        # =====================================================
        # NUMERICAL TRUTH
        # Semua angka di bawah berasal dari backend, BUKAN AI.
        # =====================================================

        price = self._to_float(
            stock.get("price")
        )

        support = self._to_float(
            analysis.get("support")
        )

        resistance = self._to_float(
            analysis.get("resistance")
        )

        support_text = self._format_number_id(
            support
        )

        resistance_text = self._format_number_id(
            resistance
        )

        level_penting = (
            f"Support terdekat berada di {support_text}, "
            f"sedangkan resistance terdekat berada di "
            f"{resistance_text}."
        )

        skenario_bullish = (
            "Skenario bullish menjadi lebih relevan jika harga "
            f"menembus dan bertahan di atas resistance "
            f"{resistance_text}."
        )

        skenario_netral = (
            "Skenario netral berlaku selama harga tetap bergerak "
            f"di antara support {support_text} dan resistance "
            f"{resistance_text} tanpa konfirmasi breakout "
            "atau breakdown."
        )

        skenario_bearish = (
            "Skenario bearish menjadi lebih relevan jika harga "
            f"turun dan bertahan di bawah support "
            f"{support_text}."
        )

        metrics = {
            "price": price,
            "previous_close":
                self._to_float(
                    stock.get("previous_close")
                ),

            "rsi_14":
                self._to_float(
                    analysis.get("rsi_14")
                ),

            "ema_20":
                self._to_float(
                    analysis.get("ema_20")
                ),

            "ema_50":
                self._to_float(
                    analysis.get("ema_50")
                ),

            "volume_ratio":
                self._to_float(
                    analysis.get("volume_ratio")
                ),

            "support": support,
            "resistance": resistance,

            "support_distance_percent":
                self._to_float(
                    analysis.get(
                        "support_distance_percent"
                    )
                ),

            "resistance_distance_percent":
                self._to_float(
                    analysis.get(
                        "resistance_distance_percent"
                    )
                ),

            "net_foreign":
                self._to_float(
                    stock.get("net_foreign")
                ),

            "foreign_buy":
                self._to_float(
                    stock.get("foreign_buy")
                ),

            "foreign_sell":
                self._to_float(
                    stock.get("foreign_sell")
                ),
        }

        final_analysis = {
            # AI-assisted, sudah divalidasi
            "ringkasan":
                ai_text["ringkasan"],

            "kondisi_pasar":
                ai_text["kondisi_pasar"],

            "momentum":
                ai_text["momentum"],

            # Deterministic backend
            "level_penting":
                level_penting,

            "foreign_flow":
                self._foreign_flow_text(facts),

            "skenario_bullish":
                skenario_bullish,

            "skenario_netral":
                skenario_netral,

            "skenario_bearish":
                skenario_bearish,

            "risiko":
                self._build_risks(facts),
        }

        result = {
            "symbol": symbol,
            "source_date": stock.get("source_date"),

            "generated_at": int(time.time()),

            "model": model_used,

            "ai_assisted": not fallback_used,

            "ai_fallback": fallback_used,

            "facts": facts,

            "metrics": metrics,

            "analysis": final_analysis,

            "disclaimer": (
                "Analisis ini bersifat informatif dan bukan "
                "rekomendasi investasi."
            ),
        }

        self._set_cache(
            cache_key,
            result,
        )

        return {
            **result,
            "cached": False,
        }
