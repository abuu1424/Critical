# Location-aware weather and flood reports

## Goal

Let a user ask about rain near a named road or address, and report flooding at a
specific road segment without treating a whole road as flooded. A place name is
evidence of where to search, not proof of a precise position or flood depth.

## Behaviour

1. A road-name weather question uses a road reference point and says that the
   result is an Open-Meteo estimate near that point. An address is precise only
   when the geocoder verifies the house number; otherwise it stays a road-level
   estimate.
2. A road name without a confirmed point is saved as an unlocated report and
   does not change routing risk or display a precise map marker.
3. The database can attach a confirmed point only to a nearby routing segment
   of the named road. The map picker that lets users confirm that point is
   being developed separately and is not part of this release.
4. Recent reports show source, time, depth/status and whether the position has
   been confirmed. A report is community information, not a sensor reading.
5. A question about flood status never infers street flooding from rainfall.

## Safety and migration

- Add nullable position and location label fields to `user_feedback` without
  deleting existing rows. Existing name-only reports remain readable.
- Consensus can change routing risk only for an exact `sub_edge_id`; names and
  fuzzy matches cannot update all segments on a road.
- Reject out-of-area coordinates, distant road matches and ambiguous road names.
- Keep all routing and risk calculations deterministic; the LLM only extracts
  user intent and literal location phrases.

## Verification

- House numbers 15 and 999 on one road cannot silently become the same precise
  house coordinate; a known alley can remain a labeled alley-level estimate.
- A confirmed point near one segment reports only that segment; a name-only report
  cannot update any routing edge even after three matching reports.
- Road-level weather, address weather, report storage, and ordinary route/chat
  flows pass focused tests and the full offline suite.

## Using the feature

- Ask the chat about rain or weather on a named road. A house number is used as a
  point only when Google Geocoding returns a rooftop result with matching house
  number and road. Otherwise the answer names a reference point on the road.
  The optional `GOOGLE_MAPS_API_KEY` is already listed in `.env.example`.
- In **Trợ lý AI & Báo ngập**, enter the road or address and submit the observed
  flood level. Until the map picker is released, this is an unlocated report.
- A report with only a road name is retained in the community timeline as
  **chưa rõ đoạn**. It has no precise pin and cannot change route risk.
