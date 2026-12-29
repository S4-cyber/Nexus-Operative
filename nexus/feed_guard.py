"""Fail-closed diagnostic checks on public read-only ticker snapshots.

This compares consecutive observations from ONE provider, not independent feeds,
and is NOT a volatility forecast or verified market-price oracle.
"""
from decimal import Decimal, InvalidOperation
import math
import threading
import time

MAX_SPREAD_BPS=Decimal("150")
MAX_QUOTE_AGE_SECONDS=10
MAX_JUMP_PCT=Decimal("15")
MAX_GAP_SECONDS=90
GAP_WAIT="FEED_GAP_REVALIDATION_REQUIRED"

class FeedGuard:
    def __init__(self):
        self._lock=threading.Lock()
        self._previous={}
        self._pending={}

    def interrupt(self,product=None):
        """Discard provisional prices without clearing a gap or accepted baseline."""
        with self._lock:
            for key in self._pending:
                if product is None or product==key:self._pending[key]=None

    @staticmethod
    def number(value):
        # Retained evidence canonicalizes decimals to exact built-in text.
        # Text subclasses remain rejected before comparison or conversion.
        if type(value) not in (int,float,Decimal,str):
            raise ValueError("BAD_NUMERIC_QUOTE")
        try: out=Decimal(str(value))
        except (InvalidOperation,ValueError,TypeError) as exc:
            raise ValueError("BAD_NUMERIC_QUOTE") from exc
        if not out.is_finite() or out<=0:
            raise ValueError("BAD_NUMERIC_QUOTE")
        return out

    def evaluate(self,quote,now=None,*,quarantine=False):
        now=time.time() if now is None else now
        reasons=[]
        if (type(now) not in (int,float) or
                type(now) is int and now.bit_length()>1023 or not math.isfinite(now)):
            self.interrupt()
            return self._report(["INVALID_RUNTIME_CLOCK"],"UNKNOWN")
        if quote is None:
            self.interrupt()
            return self._report(["MISSING_QUOTE"],"UNKNOWN")
        if type(quote) is not dict or any(type(key) is not str for key in quote):
            self.interrupt()
            return self._report(["INVALID_QUOTE_FIELDS"],"UNKNOWN")
        product=quote.get("product")
        if type(product) is not str or product not in ("BTC-USD","ETH-USD","SOL-USD"):
            self.interrupt()
            return self._report(["PRODUCT_NOT_ALLOWLISTED"],"UNKNOWN")
        provider=quote.get("provider")
        if (type(provider) is not str or provider!="coinbase_exchange_public" or
                quote.get("read_only") is not True or quote.get("orders_allowed") is not False):
            reasons.append("UNVERIFIED_READ_ONLY_PROVENANCE")
        try:
            bid=self.number(quote.get("bid"))
            ask=self.number(quote.get("ask"))
            last=self.number(quote.get("last"))
            received=quote["received_at"]
            if type(received) not in (int,float) or not math.isfinite(received):
                raise ValueError("BAD_RECEIPT_CLOCK")
            if not -2<=now-received<=MAX_QUOTE_AGE_SECONDS:
                reasons.append("QUOTE_TOO_OLD")
            if bid>ask:
                reasons.append("CROSSED_MARKET")
            if (ask-bid)/((ask+bid)/2)*10000>MAX_SPREAD_BPS:
                reasons.append("EXCESSIVE_SPREAD")
            # Coinbase last-traded can be outside current bid/ask; do NOT reject
            # that condition without independent timestamps and sequence IDs.
        except (ValueError,TypeError,KeyError,OverflowError):
            reasons.append("INVALID_QUOTE_FIELDS")
        with self._lock:
            previous=self._previous.get(product)
            prior=previous[0] if previous else None
            if previous and now<previous[1]:reasons.append("CLOCK_REGRESSION")
            if previous and now-previous[1]>MAX_GAP_SECONDS:
                self._pending.setdefault(product,None)
            # Replay can start mid-history with a recorded comparison sample.
            # It can only request a veto, never force acceptance.
            if quarantine and previous is None:self._pending.setdefault(product,None)
            if quarantine and product not in self._pending:
                reasons.append("UNEXPECTED_GAP_SAMPLE")
            if not reasons:
                prices=(bid,ask,last)
                if product in self._pending:
                    sample=self._pending[product]
                    if quarantine or sample is None or now-sample[1]>MAX_GAP_SECONDS:
                        self._pending[product]=(prices,now,received)
                        return self._report([GAP_WAIT],product)
                    prior,seen,receipt=sample
                    if now<=seen or received<=receipt:
                        reasons.append("NON_ADVANCING_GAP_SAMPLE")
                if prior and any(abs(current-prev)/prev*100>MAX_JUMP_PCT
                        for current,prev in zip(prices,prior)):
                    reasons.append("UNCONFIRMED_PRICE_JUMP")
            if not reasons:
                self._pending.pop(product,None)
                self._previous[product]=(prices,now)
            elif product in self._pending:
                self._pending[product]=None
        return self._report(reasons,product or "UNKNOWN")

    @staticmethod
    def _report(reasons,product):
        return {"component":"SINGLE_SOURCE_FEED_GUARD","product":product,
                "decision":"VETO" if reasons else "READ_ONLY_OBSERVATION",
                "reasons":reasons,"independent_price_verification":False,
                "live_orders_enabled":False,
                "note":"Public single-source integrity heuristics only; high-volatility price jumps require another source."}

feed_guard=FeedGuard()
