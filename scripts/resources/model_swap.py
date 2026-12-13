"""Replace a traffic model of a Crash event with a model used by other events.

Evidence (USA disc, all 100 Crash events):

* The game loads an event's traffic models from its six model groups: in
  savestates the runtime model table (manager +0x34390, up to 12 entries) is
  the concatenation of the groups in logical order.
* Every traffic model file is global (``PVEH/COMP/CARnn.BTV``,
  ``PVEH/HEVY/CARnn.BTV``), not stored per track.
* Inside an event block a model ID appears only in its group record and in the
  wave vehicle records that spawn it (checked for every model of every event).

A replacement therefore rewrites those 8-byte IDs and nothing else; sizes and
counts never change. A replacement must come from the same group in another
event (``CANDIDATES``), so the vehicle type the waves use stays valid. Models
never seen in a Crash event (lumber trailer HEVYCAR28) and the player cars from
the garage are not offered.

*Adding* a model (``add_models``) grows a group. In all 100 events the six
group arrays are the last referenced data of the block, and the game relocates
their start offsets when it loads the block (seen in savestate RAM), so the
writer copies the six arrays, with the new records, to the zero tail of the
block and points the group headers there. The old arrays are left untouched
(52 events keep unreferenced bytes right after them). Limits come from the
game: it allocates 12 model slots of 256 KB each (FUN_00166f50; in a Grand Slam
savestate the 12 slot buffers are exactly 0x40000 bytes apart), so an event loads at
most ``MAX_MODELS`` models and every model file must fit ``MODEL_SLOT_BYTES``.

The slots hold the six groups *and* the special models the event header enables:
when bit 1, 2, 4, 8 or 16 of block +0xB5 is set, the game also loads the model ID
stored at +0x00, +0x08, +0x10, +0x18 or +0x20 (``header_models``). 23 of the 100
events use one (a tram or another TSPC vehicle); Cool for Crash already fills all
12 slots that way. A 13th model overwrites the slot pointers and the event never
finishes loading, which is what the user saw after adding HEVYCAR19 to it.

*Adding the tram* (``add_tram``, or ``TRAM_MODEL`` in ``add_models``) writes its ID
in the header slot every original tram uses (+0x10, bit 0x04 of +0xB5) and adds one
to the header model count at +0xB6; then any wave vehicle can be a tram (type 8).
A play test loaded it in Grand Slam, a level of a track without trams, where the
trams drove along the roads and crashed like traffic (docs/trams-and-trains.md).
The trains are not offered: they run on rails outside the playable area.
"""
from __future__ import annotations

import struct

from editor.catalog import classify_model, encode_identifier
from resources.native_traffic import PHYSICAL_ORDER, RECORD, _layout, read_groups
from resources.traffic_waves import (  # noqa: F401 (HEADER_MODELS, header_models: used by importers)
    HEADER_COUNT, HEADER_FLAGS, HEADER_MODELS, TRAM_MODEL, TRAM_SLOT, TRAM_TYPE, _event_block, _used_ranges,
    header_models, read_waves, vehicle_record_offsets,
)

MAX_MODELS = 12              # model slots the game allocates (manager +0x343f0, table +0x34390)
MODEL_SLOT_BYTES = 0x40000   # size of each slot buffer; the largest model file is 260,096 bytes

# Models observed in each group across the 100 USA Crash events.
CANDIDATES = (
    ("COMPCAR11", "COMPCAR12", "COMPCAR13", "COMPCAR14", "COMPCAR15", "COMPCAR16",
     "COMPCAR17", "COMPCAR18", "COMPCAR19"),
    ("HEVYCAR11", "HEVYCAR12", "HEVYCAR13", "HEVYCAR14", "HEVYCAR15", "HEVYCAR16",
     "HEVYCAR31", "HEVYCAR33", "HEVYCAR34", "HEVYCAR35"),
    ("HEVYCAR19", "HEVYCAR20", "HEVYCAR21"),
    ("HEVYCAR17", "HEVYCAR18", "HEVYCAR32"),
    ("HEVYCAR22", "HEVYCAR23"),
    ("HEVYCAR24", "HEVYCAR25", "HEVYCAR26", "HEVYCAR27", "HEVYCAR29", "HEVYCAR30"),
)
GROUP_LABELS = ("Cars", "Big cars, pickups and vans", "Buses", "Vans and gritters (type 3)", "Truck cabs", "Trailers")


def candidates_for(groups, model: str) -> tuple[str, ...]:
    """Models that can replace ``model`` in this event (same group, not loaded yet)."""
    loaded = {name for names in groups for name in names}
    for index, names in enumerate(groups):
        if model in names:
            return tuple(name for name in CANDIDATES[index] if name not in loaded)
    raise ValueError(f"{model} is not loaded by this event.")


def group_of(model: str) -> int:
    """Group index whose candidates include ``model`` (each model belongs to one group)."""
    for index, names in enumerate(CANDIDATES):
        if model in names:
            return index
    raise ValueError(f"{model} is not a traffic model used by the Crash events.")


def model_file(root, model: str):
    """Path of a traffic model file in an extracted game folder (PVEH/COMP/CAR14.BTV)."""
    from pathlib import Path
    return Path(root) / "PVEH" / model[:4] / (model[4:] + ".BTV")


def tram_models(schedule) -> tuple[str, ...]:
    """Models the event's waves schedule as trams (type 8); each original one is a header model."""
    return tuple(sorted({v.model for w in schedule.waves for l in w.lanes for v in l.vehicles
                         if v.kind == TRAM_TYPE}))


def extra_models(bgd: bytes, event_offset: int, schedule=None) -> tuple[str, ...]:
    """Every model the event loads besides its six groups: header models, then scheduled trams.

    In the originals each scheduled tram is also a header model; a tram that is
    not would still need a slot, so it is counted once.
    """
    names = list(header_models(bgd, event_offset))
    schedule = read_waves(bgd, event_offset) if schedule is None else schedule
    names += [tram for tram in tram_models(schedule) if tram not in names]
    return tuple(names)


def budget(groups, extra=(), root=None) -> dict:
    """How many of the 12 model slots the event uses (``extra``: header models and trams).

    With ``root`` (the game folder) ``largest`` is the biggest model file, which
    must fit one slot.
    """
    names = [name for names in groups for name in names] + list(extra)
    result = {"models": len(names), "max_models": MAX_MODELS, "extra": tuple(extra),
              "largest": None, "slot_bytes": MODEL_SLOT_BYTES}
    if root is not None:
        try:
            result["largest"] = max((model_file(root, name).stat().st_size for name in names
                                     if not name.startswith("0x")), default=0)
        except OSError:
            result["largest"] = None
    return result


def can_add(groups, model: str, extra=(), root=None) -> str | None:
    """None when ``model`` can be added to the event, otherwise the reason it cannot.

    ``model`` belongs to one of the six groups (``CANDIDATES``) or is the tram
    (``TRAM_MODEL``), which the event header loads.
    """
    if model != TRAM_MODEL:
        try:
            group_of(model)
        except ValueError as error:
            return str(error)
    if any(model in names for names in groups) or model in extra:
        return f"{model} is already loaded by this event."
    room = budget(groups, extra)
    if room["models"] + 1 > MAX_MODELS:
        special = f", including {', '.join(extra)} loaded by the event header" if extra else ""
        return (f"All {MAX_MODELS} model slots are in use ({room['models']} models{special}). "
                "Replace a model instead: a 13th model stops the event from loading.")
    if root is not None:
        try:
            size = model_file(root, model).stat().st_size
        except OSError:
            return f"The file of {model} was not found in the game folder."
        if size > MODEL_SLOT_BYTES:
            return (f"{model} is {size // 1024} KB, larger than a model slot "
                    f"({MODEL_SLOT_BYTES // 1024} KB).")
    return None


def add_models(bgd: bytes, event_offset: int, models, *, extra=None) -> bytes:
    """Return a copy of the track file whose event also loads ``models``.

    Each model joins the group it belongs to (``CANDIDATES``). The six group
    arrays are rewritten, contiguous and in their physical order, into the zero
    tail of the event block; nothing else in the block changes. The tram
    (``TRAM_MODEL``) goes to the event header instead (``add_tram``). The header
    models and trams of the event are always counted (``extra`` adds to them).
    """
    models = list(models)
    if not models:
        return bytes(bgd)
    layout = _layout(bgd, event_offset)
    groups = [list(names) for _start, names in layout]
    loaded = list(extra_models(bgd, event_offset))
    loaded += [name for name in (extra or ()) if name not in loaded]
    for model in models:
        reason = can_add(groups, model, loaded)
        if reason:
            raise ValueError(reason)
        if model == TRAM_MODEL:
            loaded.append(model)
        else:
            groups[group_of(model)].append(model)
    result = add_tram(bgd, event_offset) if TRAM_MODEL in models else bytes(bgd)
    if all(model == TRAM_MODEL for model in models):
        return result
    return _write_groups(result, event_offset, layout, groups)


def _write_groups(bgd: bytes, event_offset: int, layout, groups) -> bytes:
    """The six group arrays rewritten with ``groups`` into the zero tail of the event block."""
    block = _event_block(bgd, event_offset)
    scripted, other = _used_ranges(block)
    last_used = max(stop for _start, stop in scripted + other)
    last_byte = max((i + 1 for i in range(block.size - 1, -1, -1) if block.data[i]), default=0)
    start = (max(last_used, last_byte) + 15) & ~15
    need = sum(len(names) for names in groups) * RECORD.size
    if start + need > block.size:
        raise ValueError(f"Not enough free space at the end of this event block for the model lists "
                         f"({start + need - block.size} more bytes needed).")
    auxiliary = RECORD.unpack_from(bgd, layout[0][0] if layout[0][1] else
                                   next(s for s, n in layout if n))[1:]
    result = bytearray(bgd)
    cursor = start
    for group in PHYSICAL_ORDER:
        names = groups[group]
        struct.pack_into("<3I", result, event_offset + 0x54 + group * 12, cursor, len(names), len(names))
        for name in names:
            RECORD.pack_into(result, event_offset + cursor, encode_identifier(name), *auxiliary)
            cursor += RECORD.size
    result = bytes(result)
    if read_groups(result, event_offset) != tuple(tuple(names) for names in groups):
        raise ValueError("Re-reading the enlarged model groups did not match the request.")
    if read_waves(result, event_offset).waves != read_waves(bgd, event_offset).waves:
        raise ValueError("Adding a model must not change the waves.")
    return result


def add_tram(bgd: bytes, event_offset: int) -> bytes:
    """Return a copy of the track file whose event header also loads the tram (``TRAM_MODEL``).

    The tram takes the header slot every original event keeps it in (``TRAM_SLOT``): its
    model ID at +0x10, bit 0x04 of the flags at +0xB5 and one more in the count at +0xB6.
    Nothing else changes. ``add_models`` checks the 12 model slots first.
    """
    bit, offset = TRAM_SLOT
    block = _event_block(bgd, event_offset)
    before = header_models(bgd, event_offset)
    if TRAM_MODEL in before:
        raise ValueError(f"The tram ({TRAM_MODEL}) is already loaded by this event.")
    flags, count = block.u8(HEADER_FLAGS), block.u8(HEADER_COUNT)
    if flags & bit or block.u64(offset):
        raise ValueError("The tram's slot in the event header holds another model.")
    if count != len(before):
        raise ValueError("The event header counts a different number of models than it loads.")
    result = bytearray(bgd)
    changed = range(event_offset + offset, event_offset + offset + 8)
    struct.pack_into("<Q", result, event_offset + offset, encode_identifier(TRAM_MODEL))
    result[event_offset + HEADER_FLAGS] = flags | bit
    result[event_offset + HEADER_COUNT] = count + 1
    result = bytes(result)
    after = header_models(result, event_offset)
    if sorted(after) != sorted(before + (TRAM_MODEL,)) or result[event_offset + HEADER_COUNT] != len(after):
        raise ValueError("Re-reading the event header did not show the tram.")
    if (read_groups(result, event_offset) != read_groups(bgd, event_offset)
            or read_waves(result, event_offset).waves != read_waves(bgd, event_offset).waves):
        raise ValueError("Adding the tram must not change the model lists or the waves.")
    restored = bytearray(result)
    for position in (*changed, event_offset + HEADER_FLAGS, event_offset + HEADER_COUNT):
        restored[position] = bgd[position]
    if bytes(restored) != bytes(bgd):
        raise ValueError("Adding the tram changed bytes outside the event header.")
    return result


def apply_to_groups(groups, swaps: dict) -> tuple[tuple[str, ...], ...]:
    """Group lists with ``swaps`` (original name -> new name) applied, after checking them."""
    _check(groups, swaps)
    return tuple(tuple(swaps.get(name, name) for name in names) for names in groups)


def _check(groups, swaps) -> None:
    if not isinstance(swaps, dict):
        raise ValueError("Give the replacements as original model -> new model.")
    where = {name: index for index, names in enumerate(groups) for name in names}
    for old, new in swaps.items():
        if old not in where:
            raise ValueError(f"{old} is not loaded by this event.")
        if not isinstance(new, str) or new not in CANDIDATES[where[old]]:
            raise ValueError(f"{new} cannot replace {old}: use a model from the same group "
                             f"({GROUP_LABELS[where[old]].lower()}) of another event.")
        if not classify_model(encode_identifier(new))["verified"]:
            raise ValueError(f"{new} is not a known traffic model.")
    final = [swaps.get(name, name) for names in groups for name in names]
    if len(set(final)) != len(final):
        raise ValueError("Each model can be loaded only once per event.")


def replace_models(bgd: bytes, event_offset: int, swaps: dict) -> bytes:
    """Return a copy of the track file with the event's models replaced.

    Only the 8-byte model IDs in the group records and in the wave records
    change. The result is re-read and compared before it is returned.
    """
    if not swaps:
        return bytes(bgd)
    groups = read_groups(bgd, event_offset)
    _check(groups, swaps)
    before = read_waves(bgd, event_offset)
    codes = {encode_identifier(old): encode_identifier(new) for old, new in swaps.items()}
    result = bytearray(bgd)
    changed = []
    for (start, names) in _layout(bgd, event_offset):
        for index, name in enumerate(names):
            if name in swaps:
                position = start + index * RECORD.size
                struct.pack_into("<Q", result, position, encode_identifier(swaps[name]))
                changed.append(position)
    for position in vehicle_record_offsets(bgd, event_offset):
        for field in (0, 8):
            value = struct.unpack_from("<Q", result, position + field)[0]
            if value in codes:
                struct.pack_into("<Q", result, position + field, codes[value])
                changed.append(position + field)
    result = bytes(result)
    expected_groups = apply_to_groups(groups, swaps)
    if read_groups(result, event_offset) != expected_groups:
        raise ValueError("Re-reading the replaced model groups did not match the request.")
    after = read_waves(result, event_offset)
    renamed = rename_schedule(before, swaps)
    if after.waves != renamed.waves:
        raise ValueError("Re-reading the waves after the replacement did not match.")
    if len(result) != len(bgd):
        raise ValueError("The track file size must not change.")
    # Put the original IDs back: everything else must be byte-identical.
    restored = bytearray(result)
    for position in changed:
        restored[position:position + 8] = bgd[position:position + 8]
    if bytes(restored) != bytes(bgd):
        raise ValueError("The replacement changed bytes other than model IDs.")
    return result


def rename_schedule(schedule, swaps: dict):
    """The same wave schedule with model and trailer names replaced (for the editor UI)."""
    from dataclasses import replace
    if not swaps:
        return schedule
    waves = tuple(replace(wave, lanes=tuple(replace(lane, vehicles=tuple(
        replace(vehicle, model=swaps.get(vehicle.model, vehicle.model),
                trailer=swaps.get(vehicle.trailer, vehicle.trailer) if vehicle.trailer else None)
        for vehicle in lane.vehicles)) for lane in wave.lanes)) for wave in schedule.waves)
    models = {swaps.get(name, name): group for name, group in schedule.models.items()}
    return replace(schedule, waves=waves, models=models)
