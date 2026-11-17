"""Keep one recent route in this browser without server-side chat storage."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any, Optional

import streamlit as st

from src.ai.conversation_context import ChatContext
from src.schemas.pipeline_schemas import VehicleType


STORAGE_KEY = "floodaware:last-route:v1"
MAX_AGE = timedelta(days=7)

_BRIDGE_JS = r"""
export default function({ parentElement, data, setStateValue }) {
  const marker = parentElement.querySelector('[data-route-memory]');
  if (!marker || marker.dataset.request === String(data.request_id)) return;
  marker.dataset.request = String(data.request_id);
  let route = null;
  let available = true;
  try {
    if (data.command === 'clear') localStorage.removeItem('floodaware:last-route:v1');
    if (data.command === 'save' && data.route) {
      localStorage.setItem('floodaware:last-route:v1', JSON.stringify({
        origin: data.route.origin,
        destination: data.route.destination,
        vehicle_type: data.route.vehicle_type,
        saved_at: Date.now()
      }));
    }
    const raw = localStorage.getItem('floodaware:last-route:v1');
    if (raw) {
      const parsed = JSON.parse(raw);
      if (typeof parsed.saved_at === 'number' &&
          parsed.saved_at <= Date.now() &&
          Date.now() - parsed.saved_at <= 7 * 24 * 60 * 60 * 1000) {
        route = parsed;
      } else {
        localStorage.removeItem('floodaware:last-route:v1');
      }
    }
  } catch (_) {
    available = false;
  }
  setStateValue('snapshot', { request_id: data.request_id, route, available });
}
"""


@lru_cache(maxsize=1)
def _component() -> Any:
    """Register the small browser bridge once per Python process."""
    return st.components.v2.component(
        "floodaware.route_memory",
        html='<span data-route-memory hidden></span>',
        js=_BRIDGE_JS,
    )


def browser_route_memory(
    request_id: int,
    command: str = "read",
    route: Optional[dict[str, str]] = None,
) -> Optional[dict[str, Any]]:
    """Read, save, or clear one browser-local route and return its latest snapshot."""
    result = _component()(key="floodaware-route-memory", data={
        "request_id": request_id, "command": command, "route": route,
    })
    snapshot = result.get("snapshot")
    return snapshot if isinstance(snapshot, dict) else None


def parse_saved_route(value: Any, now: Optional[datetime] = None) -> Optional[ChatContext]:
    """Reject expired, malformed, or oversized browser data before using it."""
    if not isinstance(value, dict):
        return None
    origin = value.get("origin")
    destination = value.get("destination")
    vehicle = value.get("vehicle_type")
    timestamp = value.get("saved_at")
    if not (isinstance(origin, str) and 1 < len(origin) <= 200
            and isinstance(destination, str) and 1 < len(destination) <= 200
            and isinstance(timestamp, (int, float)) and not isinstance(timestamp, bool)):
        return None
    try:
        vehicle_type = VehicleType(vehicle)
        saved_at = datetime.fromtimestamp(timestamp / 1000, tz=timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None
    current = now or datetime.now(timezone.utc)
    if saved_at > current or current - saved_at > MAX_AGE:
        return None
    return ChatContext(origin=origin.strip(), destination=destination.strip(),
                       vehicle_type=vehicle_type)


def route_to_store(context: ChatContext) -> Optional[dict[str, str]]:
    """Persist only the route endpoints and vehicle, never raw chat or weather."""
    if not context.origin or not context.destination:
        return None
    return {
        "origin": context.origin,
        "destination": context.destination,
        "vehicle_type": (context.vehicle_type or VehicleType.SCOOTER).value,
    }
