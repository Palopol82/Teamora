"""Substitution rules for the live match.

Football   : limited number of substitutions, a substituted player cannot come back.
Basketball : unlimited, players may come back.
Volleyball : 6 substitutions per set; a starter may leave once and return once - only for the player who took his place;
             a substitute may enter once per set and can only be replaced by the player he came on for.
             The libero is outside these limits: he may replace any player any number of times, is never counted, and can only be
             replaced by the player he replaced.
Floorball / ice hockey: players change on the fly (lines) - no substitution log.
"""


def court_state(cfg, positions, starters, events):
    """Replay the log: who is on the court now and what is used up. positions = {player id: position code}."""
    libero = cfg.get("libero")
    is_lib = lambda pid: libero is not None and positions.get(pid) == libero
    st = {"on": list(starters), "used": 0, "set": 1, "out_ever": set(), "replaced": {}, "closed": set(), "left": set(),
          "entered": set(), "lib_for": {}}
    for e in events:
        if e.get("type") == "SET":
            st.update(set=int(e.get("set", st["set"] + 1)), used=0, replaced={}, closed=set(), left=set(), entered=set(),
                      on=list(starters), lib_for={})
        elif e.get("type") == "SUB":
            o, i = e.get("outId"), e.get("playerId")
            if o in st["on"]:
                st["on"].remove(o)
            if i not in st["on"]:
                st["on"].append(i)
            if e.get("kind") == "libero":
                if is_lib(i):
                    st["lib_for"][i] = o
                else:
                    st["lib_for"].pop(o, None)
                continue
            st["used"] += 1
            st["out_ever"].add(o)
            if cfg.get("mode") == "volleyball":
                if st["replaced"].get(o) == i:                      # the starter came back: both are done for this set
                    st["closed"] |= {o, i}
                    del st["replaced"][o]
                else:
                    st["replaced"][i] = o
                    st["left"].add(o)
                    st["entered"].add(i)
    return st


def check_sub(cfg, positions, st, o, i):
    """Returns 'sub' or 'libero' when the substitution is allowed, else raises ValueError(message)."""
    if o == i:
        raise ValueError("Choose two different players.")
    if o not in st["on"]:
        raise ValueError("The player who goes off is not on the court.")
    if i in st["on"]:
        raise ValueError("The player who comes on is already on the court.")
    if cfg.get("mode") == "volleyball":
        libero = cfg["libero"]
        ol, il = positions.get(o) == libero, positions.get(i) == libero
        if ol and il:
            raise ValueError("A libero cannot replace a libero.")
        if il:
            return "libero"
        if ol:
            want = st["lib_for"].get(o)
            if want and want != i:
                raise ValueError("The libero can only be replaced by the player he replaced.")
            return "libero"
        if st["used"] >= cfg["maxPerSet"]:
            raise ValueError(f"No substitutions left in this set ({cfg['maxPerSet']}).")
        if o in st["replaced"]:
            if st["replaced"][o] != i:
                raise ValueError("A substitute can only be replaced by the player he came on for.")
        else:
            if o in st["closed"] or o in st["left"]:
                raise ValueError("That player has already left the court once in this set.")
            if i in st["closed"] or i in st["left"] or i in st["entered"]:
                raise ValueError("That player has already played in this set. A returning player may only replace the substitute who took his place.")
        return "sub"
    if not cfg.get("reenter", True) and i in st["out_ever"]:
        raise ValueError("A player who was substituted cannot come back.")
    if cfg.get("max") is not None and st["used"] >= cfg["max"]:
        raise ValueError(f"All {cfg['max']} substitutions are used.")
    return "sub"
