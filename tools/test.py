"""Offline tests for Duo Tracker. Run every test with:

    python tools/test.py

Two copies of the addon run in Lua 5.1 (the version WoW uses) with a small fake of
the WoW API, joined by a fake Battle.net link, on a simulated clock. Each test logs
both players in, lets them play, and checks what each one sees of the other.

Needs `pip install lupa`. Older versions of the addon are read from git, so mixed
versions (one player updated, the other not) are tested against the real old code.
"""
import os
import re
import subprocess
import sys

from lupa import lua51

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON = os.path.join(ROOT, "DuoTracker")
# Versions players may still be running, by the commit that released them.
OLD_VERSIONS = {"1.6.1": "48961e0", "1.7.0": "0e9e8a9", "1.8.0": "3097c76", "1.9.0": "5e6d839",
                "1.10.0": "0827575", "1.11.0": "514d114", "1.11.1": "368c7d8",
                "1.12.2": "c712dc2"}

FAKE_WOW = r"""
local clock = 1800000000
local timers = {}
local frames = {}
errors = {}
printed = {}

skew = 0 -- this PC's clock against the server's
function time() return math.floor(clock + skew) end
function GetServerTime() return math.floor(clock) end
function GetTime() return clock end

local function run(f, ...)
    local ok, err = pcall(f, ...)
    if not ok then errors[#errors + 1] = tostring(err) end
end

function advance(seconds)
    local stop = clock + seconds
    while true do
        local best
        for _, t in ipairs(timers) do
            if not t.cancelled and t.at <= stop and (not best or t.at < best.at) then best = t end
        end
        if not best then break end
        clock = best.at
        if best.every then best.at = best.at + best.every else best.cancelled = true end
        run(best.f, best)
    end
    clock = stop
end

C_Timer = {
    After = function(s, f) timers[#timers + 1] = { at = clock + s, f = f } end,
    NewTicker = function(s, f)
        local t = { at = clock + s, every = s, f = f }
        t.Cancel = function() t.cancelled = true end
        timers[#timers + 1] = t
        return t
    end,
}

-- Every widget is one stub: any method works and returns another stub.
local stubMeta = {}
local function stub() return setmetatable({}, stubMeta) end
stubMeta.__index = function(self, key)
    -- Game methods start with a capital letter; anything else is a field the addon sets itself.
    if type(key) ~= "string" or not key:match("^%u") then return nil end
    if key == "RegisterEvent" then
        return function(f, e) f._events = f._events or {}; f._events[e] = true end
    elseif key == "UnregisterEvent" then
        return function(f, e) if f._events then f._events[e] = nil end end
    elseif key == "SetScript" then
        return function(f, name, fn) f["_" .. name] = fn end
    elseif key == "GetScript" then
        return function(f, name) return f["_" .. name] end
    elseif key == "IsShown" then
        return function(f) return f._shown == true end
    elseif key == "Show" then
        return function(f) f._shown = true end
    elseif key == "Hide" then
        return function(f) f._shown = false end
    elseif key == "GetHeight" or key == "GetWidth" or key == "GetStringWidth" then
        return function() return 10 end
    elseif key == "GetText" then
        return function(f) return f._text or "" end
    elseif key == "SetText" then
        return function(f, t) f._text = t end
    end
    return function() return stub() end
end
function CreateFrame()
    local f = stub()
    frames[#frames + 1] = f
    return f
end
function fire(event, ...)
    for _, f in ipairs(frames) do
        if f._events and f._events[event] and f._OnEvent then run(f._OnEvent, f, event, ...) end
    end
end
UIParent, Minimap, GameTooltip = stub(), stub(), stub()
UISpecialFrames = {}
RAID_CLASS_COLORS = setmetatable({}, { __index = function() return { r = 1, g = 1, b = 1 } end })
LOCALIZED_CLASS_NAMES_MALE = {}
NUM_BAG_SLOTS = 4
BNET_CLIENT_WOW = "WoW"
SlashCmdList = {}
function print(...)
    local t = {}
    for i = 1, select("#", ...) do t[#t + 1] = tostring(select(i, ...)) end
    printed[#printed + 1] = table.concat(t, " ")
end
function hooksecurefunc() end
function IsInGroup() return link.party end
function GetMoney() return player.gold end
function UnitName(unit)
    if unit == "player" then return player.first, player.last end
    if unit == "party1" and link.party then return link.partyFirst, link.partyLast end
    if unit == "questnpc" and quests.giver then return quests.giver[1], quests.giver[2] end
end
function UnitClass(unit) return player.class, player.class end
function UnitRace(unit) return "Orc", "Orc", 2 end
function UnitLevel(unit) return player.level end
function UnitXP(unit) return player.xp end
function UnitXPMax(unit) return player.xpmax end
function GetXPExhaustion() return player.rested end
function IsResting() return player.resting == true end
function GetProfessions()
    if not player.profs then return nil end
    local t = {}
    for i = 1, #player.profs do t[i] = i end
    return (table.unpack or unpack)(t)
end
function GetProfessionInfo(i)
    local p = player.profs[i]
    return p[1], nil, p[2], p[3]
end
-- The game's own party allowance: 10 messages at once, then one per second; past it a send is refused.
Enum = { SendAddonMessageResult = { Success = 0, AddonMessageThrottle = 3, NotInGroup = 5 } }
local allowance, filledAt = 10, 0
C_ChatInfo = {
    RegisterAddonMessagePrefix = function() return true end,
    SendAddonMessage = function(prefix, text, channel)
        if not link.party then return 5 end
        allowance, filledAt = math.min(10, allowance + (clock - filledAt)), clock
        if allowance < 1 then
            link.throttled = (link.throttled or 0) + 1
            return 3
        end
        allowance = allowance - 1
        link.partyOut[#link.partyOut + 1] = { prefix, text }
        return 0
    end,
}
C_QuestLog = {
    GetAllCompletedQuestIDs = function() return player.quests end,
    GetTitleForQuestID = function(id) return "Quest " .. id end,
    RequestLoadQuestByID = function() end,
}
C_Container = { GetContainerNumSlots = function() return 0 end }

-- The quest log, and sharing over the party link.
quests = { log = {}, selected = 0, unshareable = {}, combat = false, offered = 0, giver = nil, accepted = {} }
C_QuestLog.GetLogIndexForQuestID = function(id)
    for i, q in ipairs(quests.log) do if q == id then return i end end
end
C_QuestLog.GetSelectedQuest = function() return quests.selected end
C_QuestLog.SetSelectedQuest = function(id) quests.selected = id end
C_QuestLog.IsPushableQuest = function(id) return not quests.unshareable[id] end
function QuestLogPushQuest()
    if link.party then link.pushes[#link.pushes + 1] = quests.selected end
end
function InCombatLockdown() return quests.combat end
function GetQuestID() return quests.offered end
function QuestGetAutoAccept() return false end
function ConfirmAcceptQuest() pickUp(quests.confirm) end
function confirm(id, name)
    quests.confirm = id
    fire("QUEST_ACCEPT_CONFIRM", name, "Quest " .. id, id)
end
function pickUp(id)
    quests.log[#quests.log + 1] = id
    fire("QUEST_ACCEPTED", id)
end
function AcceptQuest()
    quests.accepted[#quests.accepted + 1] = quests.offered
    pickUp(quests.offered)
end
function offer(id, first, last)
    quests.offered, quests.giver = id, { first, last }
    fire("QUEST_DETAIL")
end
C_Item = { GetItemInfo = function() return nil end }

-- The Battle.net link: what the other player looks like from here, and the wire.
link = { online = false, party = false, outbox = {}, partyOut = {}, pushes = {} }
function BNGetNumFriends() return 1 end
C_BattleNet = {
    GetFriendAccountInfo = function(i) return { battleTag = link.tag } end,
    GetFriendNumGameAccounts = function(i) return link.online and 1 or 0 end,
    GetFriendGameAccountInfo = function(i, j)
        return { isOnline = link.online, gameAccountID = link.id, clientProgram = "WoW",
            characterName = link.character }
    end,
}
function UnitGUID(unit)
    if unit == "party1" and link.party then return "Player-party1" end
end
C_BattleNet.GetAccountInfoByGUID = function(guid)
    if guid == "Player-party1" and link.partyTag then return { battleTag = link.partyTag } end
end
function BNSendGameData(id, prefix, text)
    if id == link.id and link.online then link.outbox[#link.outbox + 1] = { prefix, text } end
end
"""


class Player:
    """One copy of the addon, on one account, with its own saved variables."""

    def __init__(self, name, version, battle_tag, account_id):
        self.lua = lua51.LuaRuntime(unpack_returned_tuples=True)
        self.version, self.tag, self.account_id = version, battle_tag, account_id
        self.lua.execute(FAKE_WOW)
        self.g = self.lua.globals()
        self.g.player = self.lua.table_from({"first": "", "last": "", "class": "WARRIOR", "level": 1,
                                             "xp": 0, "xpmax": 400, "gold": 0,
                                             "quests": self.lua.table()})
        files = self.files()
        toc = files["DuoTracker.toc"]
        meta = dict(re.findall(r"(?m)^## ([^:]+):\s*(.*?)\s*$", toc))
        self.g.GetAddOnMetadata = lambda addon, key: meta.get(key)
        self.lua.execute("C_AddOns = { GetAddOnMetadata = GetAddOnMetadata }")
        self.ns = self.lua.table()
        load = self.lua.eval("function(src, name) return assert(loadstring(src, '@' .. name)) end")
        for line in toc.splitlines():
            line = line.strip()
            if line.endswith(".lua"):
                load(files[line], line)("DuoTracker", self.ns)
        self.name = name
        self.sent = []  # every raw message this side put on the wire

    def files(self):
        if self.version == "current":
            return {f: open(os.path.join(ADDON, f), encoding="utf-8").read()
                    for f in os.listdir(ADDON) if f.endswith((".lua", ".toc"))}
        commit = OLD_VERSIONS[self.version]
        names = subprocess.run(["git", "-C", ROOT, "ls-tree", "--name-only", commit, "DuoTracker/"],
                               capture_output=True, text=True, check=True).stdout.split()
        out = {}
        for path in names:
            if path.endswith((".lua", ".toc")):
                out[os.path.basename(path)] = subprocess.run(
                    ["git", "-C", ROOT, "show", commit + ":" + path],
                    capture_output=True, text=True, check=True, encoding="utf-8").stdout
        return out

    def play(self, character, cls, level, xp, xpmax):
        first, last = character.split(" ", 1)
        p = self.g.player
        p.first, p.last = first, last
        p["class"], p.level, p.xp, p.xpmax = cls, level, xp, xpmax

    def login(self):
        self.lua.eval("fire")("PLAYER_LOGIN")

    def db(self):
        return self.g.DuoTrackerDB

    def char(self, key):
        chars = self.db().chars
        return chars[key] if chars else None

    def errors(self):
        return list(self.g.errors.values())


def connect(a, b, a_char, b_char, transport="bn"):
    """Puts both players online and visible to each other, over Battle.net or in a party."""
    for me, other, other_char in ((a, b, b_char), (b, a, a_char)):
        link = me.g.link
        if transport == "bn":
            link.online = True
            link.id = other.account_id
            link.tag = other.tag
            link.character = other_char.split(" ")[0]
        else:
            link.party = True
            link.partyFirst, link.partyLast = other_char.split(" ", 1)
            link.partyTag = other.tag
        me.sender = a_char if me is a else b_char


def run(a, b, seconds, step=0.25):
    """Advances both clocks together, delivering messages as they are sent."""
    t = 0.0
    while t < seconds:
        for me, other in ((a, b), (b, a)):
            me.lua.eval("advance")(step)
            fire = other.lua.eval("fire")
            for box, deliver in (("outbox", lambda m: fire("BN_CHAT_MSG_ADDON", m[1], m[2], "WHISPER", me.account_id)),
                                 ("partyOut", lambda m: fire("CHAT_MSG_ADDON", m[1], m[2], "PARTY", me.sender + "-Forever"))):
                out = me.g.link[box]
                msgs = [out[i] for i in range(1, len(out) + 1)]
                me.lua.execute("link.%s = {}" % box)
                me.sent.extend(m[2] for m in msgs)
                for m in msgs:
                    deliver(m)
            pushes = me.g.link.pushes
            ids = [pushes[i] for i in range(1, len(pushes) + 1)]
            me.lua.execute("link.pushes = {}")
            first, last = me.sender.split(" ", 1)
            for qid in ids:
                other.lua.eval("offer")(qid, first, last)
        t += step


FAILURES = []


def check(label, ok, detail=""):
    print(("  ok    " if ok else "  FAIL  ") + label + ("" if ok else "  (" + detail + ")"))
    if not ok:
        FAILURES.append(label)


def start(version_a, version_b, transport="bn", reji_db=None, reji_lua=None, mark_lua=None,
          reji_char=("Reji Planty", "WARRIOR", 20, 9352, 23200),
          mark_char=("Marjorie Dawes", "ROGUE", 18, 13961, 19400), mark_skew=0):
    """reji_lua / mark_lua: Lua run before login, to set up saved variables."""
    reji = Player("Reji", version_a, "Reji#1111", 101)
    mark = Player("Mark", version_b, "Mark#2222", 202)
    if reji_db:
        reji.g.DuoTrackerDB = reji.lua.table_from(reji_db)
    if reji_lua:
        reji.lua.execute(reji_lua)
    if mark_lua:
        mark.lua.execute(mark_lua)
    mark.g.skew = mark_skew
    reji.play(*reji_char)
    mark.play(*mark_char)
    reji.login()
    mark.login()
    connect(reji, mark, reji_char[0], mark_char[0], transport)
    run(reji, mark, 30)
    return reji, mark


def xp_of(p, key):
    c = p.char(key)
    return None if c is None else (c.level, c.xp)


def sync_pair(version_a, version_b, transport="bn", break_mark_refresh=False):
    """Reji on `version_a` and Mark on `version_b` play a pair together."""
    print("Reji on %s, Mark on %s, over %s%s" % (version_a, version_b, transport,
                                                ", Mark's window refresh broken" if break_mark_refresh else ""))
    reji, mark = start(version_a, version_b, transport)
    if break_mark_refresh:
        mark.ns.RefreshUI = mark.lua.eval("function() error('refresh broke') end")

    check("Reji sees Mark's character after logging in", xp_of(reji, "marjoriedawes") == (18, 13961),
          "got %r" % (xp_of(reji, "marjoriedawes"),))
    check("Mark sees Reji's character after logging in", xp_of(mark, "rejiplanty") == (20, 9352),
          "got %r" % (xp_of(mark, "rejiplanty"),))

    # Mark kills things for a while; Reji should see each change within half a minute.
    for xp in (14500, 15200, 16100):
        mark.g.player.xp = xp
        run(reji, mark, 30)
        check("Reji sees Mark's XP reach %d within 30 s" % xp, xp_of(reji, "marjoriedawes") == (18, xp),
              "got %r" % (xp_of(reji, "marjoriedawes"),))

    mark.g.player.level, mark.g.player.xp, mark.g.player.xpmax = 19, 200, 21300
    mark.lua.eval("fire")("PLAYER_LEVEL_UP", 19)
    run(reji, mark, 30)
    check("Reji sees Mark's level-up within 30 s", xp_of(reji, "marjoriedawes") == (19, 200),
          "got %r" % (xp_of(reji, "marjoriedawes"),))

    reji.g.player.xp = 12000
    run(reji, mark, 30)
    check("Mark sees Reji's XP change within 30 s", xp_of(mark, "rejiplanty") == (20, 12000),
          "got %r" % (xp_of(mark, "rejiplanty"),))

    if break_mark_refresh:
        err = mark.db().sync.refreshError
        check("Mark's addon recorded the refresh error", err is not None and "refresh broke" in str(err.err))
    else:
        for p in (reji, mark):
            errs = p.errors()
            check("%s's addon raised no Lua errors" % p.name, not errs, "; ".join(errs[:3]))
    for p in (reji, mark):
        if p.version == "current" and not (break_mark_refresh and p is mark):
            p.ns.ToggleUI()
            p.ns.RefreshUI()
            opened = p.lua.eval("function(ns) return pcall(function() ns.OpenPicker(nil, 1, 1, true); "
                                "ns.OpenPicker(nil, 1, 2, false); ns.RefreshUI() end) end")(p.ns)
            opened = opened if isinstance(opened, tuple) else (opened,)
            check("%s's character picker opens for both sides" % p.name, opened[0] is True, str(opened))
            err = p.db().sync.refreshError
            if not break_mark_refresh or p is reji:
                check("%s's window draws" % p.name, err is None, str(err and err.err))
            st = p.db().sync
            check("%s's addon recorded the last message in" % p.name, st.lastIn is not None)
            drops = [k for k in st.drops] if st.drops else []
            check("%s's addon dropped nothing" % p.name, not drops, "dropped %s" % drops)


def wrong_partner():
    """Reji's saved BattleTag is someone else's: every message from Mark is turned away."""
    print("Reji's saved partner BattleTag is wrong")
    reji, mark = start("current", "current", reji_db={"schema": 2, "partnerTag": "Someone#9999"})
    d = reji.db().sync.drops["unknown_sender"]
    check("Reji's addon records Mark's messages as from an unknown sender", d is not None and d.n > 0)
    check("the record names who sent them", d is not None and "Mark#2222" in str(d.detail),
          "got %r" % (None if d is None else d.detail,))
    report = " / ".join(reji.ns.SyncReport().values())
    check("/duo sync explains it", "isn't your partner" in report and "Mark#2222" in report, report)


def lst(t):
    return [t[i] for i in range(1, len(t) + 1)] if t else []


def quest_sharing():
    """In a party, a quest one picks up is shared and the other accepts it; nothing is shared back."""
    print("Quest sharing in a party")
    reji, mark = start("current", "current", transport="party")
    reji.lua.eval("pickUp")(101)
    run(reji, mark, 2)
    check("Mark accepted the quest Reji picked up", lst(mark.g.quests.accepted) == [101],
          "got %r" % lst(mark.g.quests.accepted))
    check("Reji's record says it was shared", reji.db().share.last.cause == "shared", str(reji.db().share.last.cause))
    check("Mark's record says it came from Reji and wasn't shared back",
          mark.db().share.last.cause == "accepted" and mark.db().share.counts["shared"] is None
          and lst(reji.g.quests.accepted) == [])
    check("/duo sync shows it", "Quest sharing on" in " / ".join(reji.ns.SyncReport().values()))

    reji.g.quests.combat = True
    reji.lua.eval("pickUp")(102)
    run(reji, mark, 2)
    check("in combat the quest waits", 102 not in lst(mark.g.quests.accepted) and reji.db().share.last.cause == "combat")
    reji.g.quests.combat = False
    reji.lua.eval("fire")("PLAYER_REGEN_ENABLED")
    run(reji, mark, 2)
    check("it is shared once combat ends", 102 in lst(mark.g.quests.accepted), "got %r" % lst(mark.g.quests.accepted))

    reji.lua.execute("quests.unshareable[103] = true")
    reji.lua.eval("pickUp")(103)
    run(reji, mark, 2)
    check("a quest the game can't share is recorded, not sent",
          reji.db().share.last.cause == "not_shareable" and 103 not in lst(mark.g.quests.accepted))

    mark.lua.eval("offer")(104, "Random", "Stranger")
    check("a quest shared by someone not paired isn't accepted", 104 not in lst(mark.g.quests.accepted))

    mark.lua.eval("confirm")(106, "Reji Planty")
    run(reji, mark, 2)
    check("an escort quest Reji starts is confirmed for Mark, not shared back",
          106 in lst(mark.g.quests.log) and mark.db().share.last.cause == "accepted")
    mark.lua.eval("confirm")(107, "Random Stranger")
    check("an escort quest a stranger starts isn't confirmed", 107 not in lst(mark.g.quests.log))

    mark.ns.ToggleShare()
    reji.lua.eval("pickUp")(105)
    run(reji, mark, 2)
    check("with sharing off on Mark's side, Mark doesn't accept", 105 not in lst(mark.g.quests.accepted))
    mark.ns.ToggleShare()
    for p in (reji, mark):
        errs = p.errors()
        check("%s's addon raised no Lua errors" % p.name, not errs, "; ".join(errs[:3]))


def quest_sharing_bn_only():
    """Synced over Battle.net but not grouped: nothing to share with."""
    print("Quest sharing while not in a party")
    reji, mark = start("current", "current")
    reji.lua.eval("pickUp")(201)
    run(reji, mark, 2)
    check("not shared when the partner isn't in the party", reji.db().share.last.cause == "no_partner"
          and lst(mark.g.quests.accepted) == [])


def pairs_of(p):
    return p.ns.EncodePairs(p.db().pairs)


def pair_editing():
    """A pair changed on one side shows on the other; the later edit wins even when PC clocks differ."""
    print("Editing pairs, with Mark's PC clock an hour behind")
    reji, mark = start("current", "current", mark_skew=-3600)
    i = reji.ns.FindPair("Marks Uncle")
    reji.ns.AssignSlot(i, 2, "Burt Bacharach")
    run(reji, mark, 30)
    check("Mark sees the pair Reji changed", pairs_of(mark) == pairs_of(reji), pairs_of(mark))
    check("the character moved out of its old pair, leaving that side empty",
          mark.db().pairs[1][2] == "" and mark.db().pairs[i][2] == "Burt Bacharach",
          "%r / %r" % (mark.db().pairs[1][2], mark.db().pairs[i][2]))
    run(reji, mark, 5)
    mark.ns.RemovePair(1)
    run(reji, mark, 30)
    check("Mark's later edit wins on Reji's side despite his slow clock",
          pairs_of(reji) == pairs_of(mark) and len(lst(reji.db().pairs)) == 7, pairs_of(reji))
    reji.lua.execute("DuoTrackerDB.pairs[1][1] = 'Tie A'; DuoTrackerDB.pairsRev = 1900000000")
    mark.lua.execute("DuoTrackerDB.pairs[1][1] = 'Tie B'; DuoTrackerDB.pairsRev = 1900000000")
    reji.ns.Sync()
    run(reji, mark, 30)
    check("two edits in the same second end up the same on both sides", pairs_of(reji) == pairs_of(mark),
          "%s vs %s" % (pairs_of(reji), pairs_of(mark)))
    report = " / ".join(reji.ns.SyncReport().values())
    check("/duo sync shows pairs and sharing", "pairs, last changed" in report and "Sharing" in report, report)
    for p in (reji, mark):
        errs = p.errors()
        check("%s's addon raised no Lua errors" % p.name, not errs, "; ".join(errs[:3]))


PRIVATE_SETUP = """DuoTrackerDB = { schema = 2, chars = {
    rejiplanty = { mine = true, name = "Reji Planty", class = "WARRIOR", level = 20, xp = 9352, xpmax = 23200, rev = 5 },
    bankymcbank = { mine = true, name = "Banky Mcbank", class = "MAGE", level = 5, xp = 0, xpmax = 400, rev = 6 },
} }"""
MARK_KNEW_BANK = """DuoTrackerDB = { schema = 3, partnerTag = "Reji#1111", chars = {
    bankymcbank = { name = "Banky Mcbank", class = "MAGE", level = 5, rev = 6 },
} }"""


def leaks(p, words, since=0):
    """Raw messages after `since` naming any of `words`, other than requests to forget."""
    out = []
    for text in p.sent[since:]:
        low = text.lower().replace(" ", "")
        if any(w in low for w in words) and not re.match(r"M#\d+#1#1#F~", text):
            out.append(text[:60])
    return out


def private_characters():
    """Bank and solo characters stay on Reji's PC; ticking and unticking takes effect right away."""
    print("Private characters")
    reji, mark = start("current", "current", reji_lua=PRIVATE_SETUP, mark_lua=MARK_KNEW_BANK,
                       reji_char=("Solo Dolo", "PRIEST", 12, 100, 9000))
    check("Mark still gets Reji's paired character", xp_of(mark, "rejiplanty") == (20, 9352),
          "got %r" % (xp_of(mark, "rejiplanty"),))
    check("Mark never gets the solo character Reji is playing", mark.char("solodolo") is None)
    check("Mark's addon forgot the bank character it had from before", mark.char("bankymcbank") is None)
    check("no message from Reji names a private character", not leaks(reji, ("banky", "solodolo")),
          "%r" % leaks(reji, ("banky", "solodolo"))[:2])
    reji.ns.Sync()
    run(reji, mark, 30)
    check("Reji stops asking once Mark has forgotten", reji.db().forget["bankymcbank"] is None)
    report = " / ".join(reji.ns.SyncReport().values())
    check("/duo sync lists what's private", "Sharing 1 of your 3" in report and "Banky Mcbank" in report, report)

    reji.ns.SetShared("solodolo", True)
    run(reji, mark, 30)
    check("ticking the solo character sends it within 30 s", xp_of(mark, "solodolo") == (12, 100),
          "got %r" % (xp_of(mark, "solodolo"),))
    reji.ns.SetShared("solodolo", False)
    run(reji, mark, 10)
    check("unticking it removes it from Mark's addon", mark.char("solodolo") is None)
    reji.ns.AssignSlot(reji.ns.FindPair("Marks Uncle"), 2, "Solo Dolo")
    run(reji, mark, 30)
    check("picking a private character into a pair shares it within 30 s", xp_of(mark, "solodolo") == (12, 100),
          "got %r" % (xp_of(mark, "solodolo"),))
    reji.ns.SetShared("solodolo", False)
    run(reji, mark, 10)

    since = len(reji.sent)
    reji.ns.SetShared("rejiplanty", False)
    run(reji, mark, 10)
    i = mark.ns.FindPair("Marjorie Dawes")
    check("unticking a paired character removes it from Mark's addon and from the pair",
          mark.char("rejiplanty") is None and mark.db().pairs[i][1] == "",
          "pair %r" % ((mark.db().pairs[i][1], mark.db().pairs[i][2]),))
    check("its name stops going out", not leaks(reji, ("rejiplanty",), since), "%r" % leaks(reji, ("rejiplanty",), since)[:2])
    for p in (reji, mark):
        errs = p.errors()
        check("%s's addon raised no Lua errors" % p.name, not errs, "; ".join(errs[:3]))


def rested_xp():
    """Reji logs out in an inn with rested XP; Mark sees it, and sees it grow while Reji is away."""
    print("Rested XP")
    reji_char = ("Reji Planty", "WARRIOR", 20, 9352, 23200)
    reji = Player("Reji", "current", "Reji#1111", 101)
    mark = Player("Mark", "current", "Mark#2222", 202)
    mark.g.skew = -500  # Mark's PC clock is wrong; the estimate must not care
    reji.play(*reji_char)
    reji.g.player.rested, reji.g.player.resting = 4640, True  # 20% of a level
    mark.play("Marjorie Dawes", "ROGUE", 18, 13961, 19400)
    reji.login()
    mark.login()
    connect(reji, mark, reji_char[0], "Marjorie Dawes")
    run(reji, mark, 30)
    c = mark.char("rejiplanty")
    check("Mark gets Reji's rested XP", c is not None and c.rested == 4640, "got %r" % (c and c.rested))
    check("Reji's own window shows 20% rested", reji.ns.RestedPercent(reji.char("rejiplanty"))[0] == 20,
          str(reji.ns.RestedPercent(reji.char("rejiplanty"))[0]))
    def away(seconds):
        """Reji is logged off: time passes on both PCs and nothing goes between them."""
        for p in (reji, mark):
            p.g.link.online = False
        for p in (reji, mark):
            p.lua.eval("advance")(seconds)
        for p in (reji, mark):
            p.g.link.online = True
            p.lua.eval("fire")("BN_FRIEND_INFO_CHANGED")  # what the game fires when a friend comes online
    away(8 * 3600)  # Reji is logged out in the inn for 8 hours
    check("Reji's own figure is read from the game, not counted", reji.ns.RestedPercent(reji.char("rejiplanty"))[1] is False)
    check("after 8 hours in an inn Mark sees 25% rested", mark.ns.RestedPercent(c)[0] == 25,
          str(mark.ns.RestedPercent(c)[0]))
    check("and knows it was counted", mark.ns.RestedPercent(c)[1] is True)
    away(30 * 24 * 3600)
    check("rested XP stops at one and a half levels", mark.ns.RestedNow(c)[0] == 23200 * 1.5, str(mark.ns.RestedNow(c)[0]))
    reji.g.player.rested, reji.g.player.resting = None, False  # used it all up, out in the world
    run(reji, mark, 30)
    check("rested XP used up shows as none", mark.ns.RestedPercent(c)[0] == 0, str(mark.ns.RestedPercent(c)[0]))
    away(8 * 3600)
    check("8 hours logged out outside an inn adds a quarter as much", mark.ns.RestedNow(c)[0] == 290,
          str(mark.ns.RestedNow(c)[0]))
    # Reji walks into an inn and logs out a second later: the inn rate must still apply.
    reji.g.player.rested = 1000
    run(reji, mark, 30)
    reji.g.player.resting = True
    reji.lua.eval("fire")("PLAYER_UPDATE_RESTING")
    run(reji, mark, 1)
    reji.lua.eval("fire")("PLAYER_LOGOUT")
    away(8 * 3600)
    check("logging out right after walking into an inn counts at the inn rate", mark.ns.RestedNow(c)[0] == 1000 + 1160,
          str(mark.ns.RestedNow(c)[0]))
    reji.g.player.rested = 2500  # what the game says when Reji logs back in
    reji.lua.eval("fire")("PLAYER_LOGIN")
    report = " / ".join(reji.ns.SyncReport().values())
    check("/duo sync compares the counted rested XP with the game's", "counted 2160" in report and "game says 2500" in report,
          report)
    band = lambda p: {(1, 0.3, 0.3): "red", (1, 0.82, 0): "yellow", (0.25, 1, 0.25): "green"}.get(
        tuple(round(x, 2) for x in mark.ns.RestedColor(p)))
    got = [band(p) for p in (1, 49, 50, 99, 100, 150)]
    check("rested XP colour: red 1-49%, yellow 50-99%, green 100-150%",
          got == ["red", "red", "yellow", "yellow", "green", "green"], "got %r" % (got,))
    mark.ns.ToggleUI()
    err = mark.db().sync.refreshError
    check("Mark's window draws with rested XP", err is None, str(err and err.err))
    errs = reji.errors() + mark.errors()
    check("no Lua errors", not errs, "; ".join(errs[:3]))


def logout_keeps_readings():
    """At logout the game has already cleared XP and rested XP; the saved copy must keep the real figures,
    and an alt on the same PC is counted forward while another character is played, as Altoholic does."""
    print("Logging out keeps the last real reading")
    reji = Player("Reji", "current", "Reji#1111", 101)
    reji.play("Reji Planty", "WARRIOR", 20, 9352, 23200)
    reji.g.player.rested, reji.g.player.resting = 4640, True
    reji.login()
    reji.lua.eval("advance")(60)
    out_at = reji.lua.eval("GetServerTime")()
    p = reji.g.player
    p.xp, p.xpmax, p.rested, p.resting = 0, 0, None, False  # what the game answers during PLAYER_LOGOUT
    reji.lua.eval("fire")("PLAYER_LOGOUT")
    c = reji.char("rejiplanty")
    got = (c.xp, c.xpmax, c.rested, c.resting)
    check("the saved copy keeps XP, rested XP and the inn", got == (9352, 23200, 4640, 1), "got %r" % (got,))
    check("and counts from the moment of logout", c.restedAt == out_at, "%r vs %r" % (c.restedAt, out_at))
    reji.play("Holy Cowabunga", "DRUID", 27, 100, 38900)
    reji.g.player.rested, reji.g.player.resting = 0, False
    reji.login()
    reji.lua.eval("advance")(8 * 3600)
    got = tuple(reji.ns.RestedPercent(reji.char("rejiplanty")))
    check("8 hours later, playing another character, the alt shows ~25% rested", got == (25, True), "got %r" % (got,))
    c = reji.char("holycowabunga")
    check("the character being played still reads the game", c.xpmax == 38900 and c.xp == 100,
          "got %r" % ((c.xp, c.xpmax),))
    errs = reji.errors()
    check("no Lua errors", not errs, "; ".join(errs[:3]))


def gold_and_professions():
    """The one-screen overview shows each character's main professions (gold is not shown), also from an older partner."""
    for mark_version in ("current", "1.9.0", "1.11.1"):
        print("Gold and professions, Mark on %s" % mark_version)
        reji, mark = start("current", mark_version)
        mark.g.player.gold = 155125
        mark.lua.execute('player.profs = { { "Leatherworking", 114, 150 }, { "Skinning", 87, 150 }, { "Cooking", 27, 75 } }')
        mark.lua.eval("fire")("PLAYER_MONEY")
        mark.lua.eval("fire")("SKILL_LINES_CHANGED")
        run(reji, mark, 90)
        line = reji.ns.ExtraLine(reji.char("marjoriedawes"))
        check("Reji sees Mark's main professions, no gold", line == "Leatherworking 114 · Skinning 87",
              "got %r" % line)
        reji.ns.ToggleUI()
        err = reji.db().sync.refreshError
        check("the window draws with them", err is None, str(err and err.err))
        errs = reji.errors() + mark.errors()
        check("no Lua errors", not errs, "; ".join(errs[:3]))


def party_on_unpaired_alt():
    """Mark joins Reji's party on an alt that isn't in any pair: his BattleTag identifies him."""
    print("Partner in the party on an unpaired, private alt")
    reji, mark = start("current", "current", transport="party", reji_db={"schema": 2, "partnerTag": "Mark#2222"},
                       mark_char=("Mark Alt", "MAGE", 9, 50, 5000))
    st = reji.db().sync
    check("Reji's addon takes Mark's party messages", st.lastIn is not None and st.drops["party_not_paired"] is None,
          "drops %r" % (st.drops["party_not_paired"],))
    check("Mark gets Reji's character", xp_of(mark, "rejiplanty") == (20, 9352), "got %r" % (xp_of(mark, "rejiplanty"),))
    check("Reji doesn't get Mark's private alt", reji.char("markalt") is None)


def invisible_in_party(mark_version):
    """Reji shows offline on Battle.net and is in Mark's party: Reji still sees Mark on Battle.net,
    Mark doesn't see Reji there, so the party is the only way both can hear each other."""
    print("Reji invisible on Battle.net, grouped with Mark on %s" % mark_version)
    reji = Player("Reji", "current", "Reji#1111", 101)
    mark = Player("Mark", mark_version, "Mark#2222", 202)
    reji.play("Reji Planty", "WARRIOR", 20, 9352, 23200)
    mark.play("Marjorie Dawes", "ROGUE", 18, 13961, 19400)
    mark.g.player.rested, mark.g.player.resting = 3880, True  # 20% of a level
    reji.login()
    mark.login()
    connect(reji, mark, "Reji Planty", "Marjorie Dawes", "party")
    rl = reji.g.link  # Reji sees Mark online on Battle.net; Mark's link.online stays false
    rl.online, rl.id, rl.tag, rl.character = True, mark.account_id, mark.tag, "Marjorie"
    run(reji, mark, 30)
    c = reji.char("marjoriedawes")
    got = c and (c.level, c.xp, c.rested)
    check("Reji gets Mark's character and rested XP", got == (18, 13961, 3880), "got %r" % (got,))
    check("Mark gets Reji's character", xp_of(mark, "rejiplanty") == (20, 9352), "got %r" % (xp_of(mark, "rejiplanty"),))
    for xp in (14500, 15200):
        mark.g.player.xp = xp
        run(reji, mark, 30)
        check("Reji sees Mark's XP reach %d within 30 s" % xp, xp_of(reji, "marjoriedawes") == (18, xp),
              "got %r" % (xp_of(reji, "marjoriedawes"),))
    reji.g.player.xp = 12000
    run(reji, mark, 30)
    check("Mark sees Reji's XP change within 30 s", xp_of(mark, "rejiplanty") == (20, 12000),
          "got %r" % (xp_of(mark, "rejiplanty"),))
    drops = reji.db().sync.drops
    got = {k: drops[k].n for k in drops}
    check("Reji's addon throws none of Mark's messages away", not got, "dropped %r" % got)
    check("both sides talk in the party", reji.db().sync.found.how == "party" and mark.db().sync.found.how == "party",
          "%s / %s" % (reji.db().sync.found.how, mark.db().sync.found.how))
    if mark_version == "current":
        run(reji, mark, 1800)
        d = mark.db().sync.drops["unknown_sender"]
        n = d.n if d else 0
        check("Mark's addon gets at most one hello it can't place every 5 minutes", n <= 2100 // 300 + 1, "got %d" % n)
        check("and doesn't call it a sync problem while messages come in",
              mark.db().sync.lastIn.at >= (d.at if d else 0), "drop at %r, last in %r" % (d and d.at, mark.db().sync.lastIn.at))
    # Reji turns visible again: both sides see each other on Battle.net and in the party.
    ml = mark.g.link
    ml.online, ml.id, ml.tag, ml.character = True, reji.account_id, reji.tag, "Reji"
    run(reji, mark, 400)
    if mark_version == "current":
        check("both sides move back to Battle.net", reji.db().sync.found.how == "bn" and mark.db().sync.found.how == "bn",
              "%s / %s" % (reji.db().sync.found.how, mark.db().sync.found.how))
    mark.g.player.xp = 16100
    run(reji, mark, 30)
    check("after turning visible again Reji still sees Mark's XP within 30 s", xp_of(reji, "marjoriedawes") == (18, 16100),
          "got %r" % (xp_of(reji, "marjoriedawes"),))
    reji.g.player.xp = 13000
    run(reji, mark, 30)
    check("and Mark still sees Reji's", xp_of(mark, "rejiplanty") == (20, 13000), "got %r" % (xp_of(mark, "rejiplanty"),))
    errs = reji.errors() + mark.errors()
    check("no Lua errors", not errs, "; ".join(errs[:3]))


def invisible_mid_session():
    """Grouped and both visible on Battle.net, then Reji switches to showing offline."""
    print("Reji goes invisible on Battle.net while grouped with Mark")
    reji, mark = start("current", "current")
    connect(reji, mark, "Reji Planty", "Marjorie Dawes", "party")
    run(reji, mark, 60)
    mark.g.link.online = False
    mark.lua.eval("fire")("BN_FRIEND_INFO_CHANGED")
    mark.g.player.xp = 14500
    run(reji, mark, 30)
    check("Reji sees Mark's XP within 30 s", xp_of(reji, "marjoriedawes") == (18, 14500),
          "got %r" % (xp_of(reji, "marjoriedawes"),))
    reji.g.player.xp = 12000
    run(reji, mark, 30)
    check("Mark sees Reji's XP within 30 s", xp_of(mark, "rejiplanty") == (20, 12000),
          "got %r" % (xp_of(mark, "rejiplanty"),))
    errs = reji.errors() + mark.errors()
    check("no Lua errors", not errs, "; ".join(errs[:3]))


def party_throttle(reji_version="current"):
    """Reji shares many characters with Mark over the party: the game refuses party messages past
    10 at once and one a second, and none of them may be lost."""
    print("Many characters over the party, Reji on %s" % reji_version)
    alts = ["Alt%s Name" % chr(97 + i) for i in range(14)]
    setup = "DuoTrackerDB = { schema = 3, chars = {} }\n" + "".join(
        'DuoTrackerDB.chars["%s"] = { name = "%s", mine = true, shared = true, rev = 5, level = 10, xp = 1, xpmax = 100 }\n'
        % (n.lower().replace(" ", ""), n) for n in alts)
    reji, mark = start(reji_version, "current", transport="party", reji_lua=setup)
    run(reji, mark, 120)
    got = sum(1 for n in alts if mark.char(n.lower().replace(" ", "")) is not None)
    check("Mark gets all %d of Reji's characters within 2 minutes" % len(alts), got == len(alts), "got %d" % got)
    d = reji.db().sync.drops
    check("no party message refused and dropped", d["send_error"] is None, str(d["send_error"] and d["send_error"].detail))
    e = mark.db().sync.drops["expired"]
    check("none arrives incomplete", e is None, str(e and e.detail))


def main():
    sync_pair("current", "current")
    for old in OLD_VERSIONS:
        sync_pair("current", old)
        sync_pair(old, "current")
    sync_pair("current", "current", transport="party")
    sync_pair("current", "current", break_mark_refresh=True)
    wrong_partner()
    quest_sharing()
    quest_sharing_bn_only()
    pair_editing()
    private_characters()
    party_on_unpaired_alt()
    for v in ("current", "1.11.1", "1.11.0"):
        invisible_in_party(v)
    party_throttle()
    invisible_mid_session()
    rested_xp()
    logout_keeps_readings()
    gold_and_professions()
    print()
    if FAILURES:
        print("%d check(s) failed." % len(FAILURES))
        sys.exit(1)
    print("All checks passed.")


if __name__ == "__main__":
    main()
