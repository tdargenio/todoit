"""Microsoft Store trial / subscription status, with a dev fallback.

status(settings_get, settings_set, now) -> {"state":"trial|active|expired|dev","days_left":int,
"price":"$4.99/month"}

* Inside an MSIX package: Windows.Services.Store (winrt). The subscription
  add-on (SUBSCRIPTION_STORE_ID) being active -> "active". A Store trial on the
  app license -> "trial" with TrialTimeRemaining. Otherwise the app's own
  7-day trial from settings.first_run -> "trial" or "expired".
* Unpackaged (dev): "dev" with days_left from the 7-day trial. A mock state
  (env TODOIT_LICENSE_MOCK) is honoured ONLY when neither packaged nor frozen.
* Every winrt call is wrapped; on failure the last cached status is returned.
"""
from __future__ import annotations

import asyncio
import math
import os
import sys
from datetime import datetime, timedelta
from typing import Any, Callable

SUBSCRIPTION_STORE_ID = ""  # optional: the add-on Store ID (e.g. "9P..."); empty = auto-discover the subscription add-on
PRICE = "$4.99/month"
TRIAL_DAYS = 7
CACHE_KEY = "license_cache"
FIRST_RUN_KEY = "first_run"
APPMODEL_ERROR_NO_PACKAGE = 15700
ERROR_INSUFFICIENT_BUFFER = 122

# Work access codes: a valid code unlocks everything for free (company PCs). Only salted hashes
# live here, so the code can't be read out of the app. New code: tools/make_access_code.py.
ACCESS_CODE_KEY = "access_code"
ACCESS_SALT = "5bf6a434d66eb5cf"
ACCESS_HASHES = {
    "064ddf56daa2d7ee3d84c4fb677d31140f22178f1acb75213d40d79aa2e2bd5b",  # work code 1
    "5698a74db38a1b9c3f7fafd185aaa35a512e6a8d844af466124c476321f4c92d",  # simple code (5 taps on the version)
}

Getter = Callable[[str], Any]
Setter = Callable[[str, Any], Any]


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def is_mac_store() -> bool:
    """The Mac App Store app (mac/ToDoIt sets TODOIT_MAS before Python starts)."""
    return sys.platform == "darwin" and os.environ.get("TODOIT_MAS") == "1"


def is_packaged() -> bool:
    """True when running with MSIX package identity, or as the Mac App Store app."""
    if is_mac_store():
        return True
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        from ctypes import wintypes

        fn = ctypes.windll.kernel32.GetCurrentPackageFullName
        fn.argtypes = [ctypes.POINTER(wintypes.UINT), wintypes.LPWSTR]
        fn.restype = wintypes.LONG
        length = wintypes.UINT(0)
        rc = fn(ctypes.byref(length), None)
        return rc != APPMODEL_ERROR_NO_PACKAGE
    except Exception:
        return False


def _first_run(get: Getter, set_: Setter, now: datetime) -> datetime:
    value = get(FIRST_RUN_KEY)
    try:
        if value:
            return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        pass
    set_(FIRST_RUN_KEY, now.isoformat(timespec="seconds"))
    return now


def local_trial_days_left(get: Getter, set_: Setter, now: datetime) -> int:
    first = _first_run(get, set_, now)
    used = (now.date() - first.date()).days
    return max(0, min(TRIAL_DAYS, TRIAL_DAYS - used))


def _result(state: str, days_left: int) -> dict:
    return {"state": state, "days_left": int(max(0, days_left)), "price": PRICE}


def normalize_code(code: Any) -> str:
    return "".join(ch for ch in str(code or "").upper() if ch.isalnum())


def code_valid(code: Any) -> bool:
    import hashlib
    if is_mac_store():  # App Store rule 3.1.1: unlocking only through Apple's in-app purchase
        return False
    c = normalize_code(code)
    return bool(c) and hashlib.sha256((ACCESS_SALT + c).encode()).hexdigest() in ACCESS_HASHES


async def _query_store_async() -> dict:
    from winrt.windows.services.store import StoreContext  # type: ignore

    ctx = StoreContext.get_default()
    lic = await ctx.get_app_license_async()
    out: dict[str, Any] = {
        "is_active": bool(lic.is_active),
        "is_trial": bool(lic.is_trial),
        "trial_seconds": 0.0,
        "addon_active": False,
    }
    try:
        remaining = lic.trial_time_remaining
        out["trial_seconds"] = remaining.total_seconds() if isinstance(remaining, timedelta) else float(remaining or 0)
    except Exception:
        pass
    try:
        for key, addon in lic.add_on_licenses.items():
            sku = str(getattr(addon, "sku_store_id", "") or key)
            # The subscription is the app's only add-on; with no id configured, any active add-on counts.
            if not SUBSCRIPTION_STORE_ID or sku.startswith(SUBSCRIPTION_STORE_ID) or str(key).startswith(SUBSCRIPTION_STORE_ID):
                if bool(addon.is_active):
                    out["addon_active"] = True
    except Exception:
        pass
    return out


def query_store() -> dict:
    """Run the async winrt query synchronously. Raises on any failure."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(_query_store_async())
    raise RuntimeError("store query needs to run outside a running event loop")


def status(settings_get: Getter, settings_set: Setter, now: datetime, *,
           packaged: bool | None = None, frozen: bool | None = None,
           store_query: Callable[[], dict] | None = None) -> dict:
    """License status. Never raises."""
    try:
        try:
            if code_valid(settings_get(ACCESS_CODE_KEY)):  # re-checked every time; a stored value alone proves nothing
                return {**_result("active", 0), "via": "code"}
        except Exception:
            pass
        if is_mac_store() and store_query is None:
            # Mac App Store: the free week is Apple's introductory offer on the subscription, so
            # there's no countdown here. Not subscribed = "offer": look around, start the free week.
            info = settings_get("apple_store")
            if isinstance(info, dict) and info.get("addon_active"):
                return _result("active", 0)
            return {**_result("expired", 0), "offer": True}
        packaged = is_packaged() if packaged is None else packaged
        frozen = is_frozen() if frozen is None else frozen
        days_left = local_trial_days_left(settings_get, settings_set, now)

        if not packaged:
            mock = os.environ.get("TODOIT_LICENSE_MOCK", "").strip().lower()
            if mock in ("trial", "active", "expired", "dev") and not frozen:
                return _result(mock, days_left)
            if frozen and days_left == 0:
                return _result("expired", 0)
            return _result("dev", days_left)

        try:
            info = (store_query or query_store)()
        except Exception:
            cached = settings_get(CACHE_KEY)
            if isinstance(cached, dict) and cached.get("state") in ("trial", "active", "expired"):
                return _result(cached["state"], cached.get("days_left", 0))
            return _result("trial" if days_left > 0 else "expired", days_left)

        if info.get("addon_active"):
            res = _result("active", 0)
        elif info.get("is_active") and info.get("is_trial"):
            secs = float(info.get("trial_seconds") or 0)
            res = _result("trial", math.ceil(secs / 86400) if secs > 0 else 0)
        else:
            res = _result("trial" if days_left > 0 else "expired", days_left)
        try:
            settings_set(CACHE_KEY, {**res, "checked_at": now.isoformat(timespec="seconds")})
        except Exception:
            pass
        return res
    except Exception:
        try:
            cached = settings_get(CACHE_KEY)
            if isinstance(cached, dict) and cached.get("state") in ("trial", "active", "expired", "dev"):
                return _result(cached["state"], cached.get("days_left", 0))
        except Exception:
            pass
        return _result("expired" if (packaged or frozen) else "dev", 0)


# --------------------------------------------------------------------------- purchase
# StorePurchaseStatus: 0 Succeeded, 1 AlreadyPurchased, 2 NotPurchased, 3 NetworkError, 4 ServerError
_PURCHASE_STATUS = {0: "succeeded", 1: "already", 2: "canceled", 3: "network_error", 4: "server_error"}


async def _find_subscription_id(ctx) -> str:
    """The configured add-on id, or the first subscription add-on found in the Store listing."""
    if SUBSCRIPTION_STORE_ID:
        return SUBSCRIPTION_STORE_ID
    res = await ctx.get_associated_store_products_async(["Durable"])
    for store_id, product in res.products.items():
        try:
            if any(bool(s.is_subscription) for s in product.skus):
                return str(store_id)
        except Exception:
            continue
    return ""


async def _purchase_async(hwnd: int) -> dict:
    from winrt._winrt import initialize_with_window  # type: ignore
    from winrt.windows.services.store import StoreContext  # type: ignore

    ctx = StoreContext.get_default()
    initialize_with_window(ctx, hwnd)  # desktop apps must give the Store dialog an owner window
    store_id = await _find_subscription_id(ctx)
    if not store_id:
        return {"status": "not_configured"}
    result = await ctx.request_purchase_async(store_id)
    status = _PURCHASE_STATUS.get(int(result.status), "error")
    out = {"status": status, "store_id": store_id}
    if result.extended_error and status not in ("succeeded", "already", "canceled"):
        out["message"] = str(result.extended_error)
    return out


def purchase(hwnd: int, *, packaged: bool | None = None) -> dict:
    """Show the Store purchase dialog for the subscription. Blocking: call it off the UI thread.

    Returns {"status": succeeded|already|canceled|network_error|server_error|not_configured|not_packaged|error}.
    """
    if not (is_packaged() if packaged is None else packaged):
        return {"status": "not_packaged"}
    try:
        return asyncio.run(_purchase_async(hwnd))
    except Exception as exc:  # never raise into the UI
        return {"status": "error", "message": str(exc)}
