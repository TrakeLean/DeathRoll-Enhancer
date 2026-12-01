-- The Forever and Camelot manifests enable the table interface.
local DRE = LibStub("AceAddon-3.0"):GetAddon("DeathRollEnhancer")
if not DRE.devDuel then return end
local AceGUI = LibStub("AceGUI-3.0")
local UI = DRE.UI

-- The accepter introduces itself after observing the opener. Both clients echo
-- the other's per-game ID before exchanging a cosmetic result over addon whispers.
local syncPrefix = "DREEmote1"
local invitePrefix = "DREInvite2"
local roundSerial = 0
local modes = {classic = "Classic", twoLives = "Two Lives", cursed7 = "Cursed 7", highRoller = "High Roller"}
local modeOrder = {"classic", "twoLives", "cursed7", "highRoller"}
local setupHints = {twoLives = "Two lives per player", cursed7 = "A 1 or 7 loses", highRoller = "First to 2 points"}
local rules = {
    twoLives = "A 1 costs a life. The other player restarts at the opening range. Lose both lives and you're out.",
    cursed7 = "Roll a 1 or a 7 and you lose.",
    highRoller = "Both roll the opening range. Higher roll scores a point. Ties replay. First to two points wins.",
}
DRE.duelModes, DRE.duelModeOrder = modes, modeOrder

function DRE:DuelSeriesWagerText(wager)
    return "Series wager  " .. self:FormatGold(wager * 2)
end

-- Confirmed gold already transferred from the challenger to the other seat.
-- A comeback returns that gold. Another loss leaves the unpaid difference.
local function paidRematchTerms(prior, wager)
    local receipt = prior and prior.seriesPayment
    if not receipt then return end
    local paid = receipt.paid
    local remainder = 2 * wager - paid
    local challenger = prior.result == "Lost"
    return "If " .. DRE:FormatGold(paid) .. " is all that was paid, collect "
        .. DRE:FormatGold(challenger and paid or remainder) .. " if you win or pay "
        .. DRE:FormatGold(challenger and remainder or paid) .. " if you lose."
end

function DRE:DuelTermsText(terms)
    local mode = terms.mode or "classic"
    local text = rules[mode] and (modes[mode] .. " — " .. rules[mode]) or ""
    if terms.double then
        text = "Double or Nothing · " .. modes[mode] .. "\nChallenger wins: even. Challenger loses: "
            .. self:FormatGold(terms.wager * 2) .. " total."
        local payment = paidRematchTerms(UI.lastDuelResult, terms.wager)
        if payment then text = text .. "\n" .. payment end
    end
    return text
end

-- Both seats use the same transition, including practice and the invited opening roll.
function DRE:AdvanceDuelMode(game, playerName, roll, maximum, practice)
    local mine = game.playerTurn
    local seat = mine and "player" or "opponent"
    local other = mine and "opponent" or "player"
    local loser, detail
    game.rollCount = game.rollCount + 1
    if game.mode == "highRoller" then
        if game.firstFace == nil then
            game.duelRolls = {}
            game.firstFace = roll
            detail = "Score to beat: " .. roll
        else
            local first = game.firstFace
            game.firstFace = nil
            if first == roll then
                if not game.tiedPoint then
                    game.tiebreaks = (game.tiebreaks or 0) + 1
                    game.tiedPoint = true
                end
                detail = "Tie — replay the round"
            else
                local winner = roll > first and seat or other
                if game.tiedPoint and winner == "player" then game.tiebreakWins = (game.tiebreakWins or 0) + 1 end
                game.tiedPoint = nil
                game.score[winner] = game.score[winner] + 1
                detail = winner == "player" and "Your point" or "Opponent's point"
                if game.score[winner] == 2 then loser = winner == seat and other or seat end
            end
        end
    elseif game.mode == "twoLives" and roll == 1 then
        game.firstLifeLost = game.firstLifeLost or seat
        game.score[seat] = game.score[seat] - 1
        detail = mine and "You lost a life" or "Opponent lost a life"
        if game.score[seat] == 0 then loser = seat end
        game.currentRoll = game.initialRoll
    elseif game.mode == "cursed7" and (roll == 1 or roll == 7) then
        loser = seat
        detail = "Cursed roll"
    else
        game.currentRoll = roll
        detail = "Next roll 1–" .. roll
    end
    game.lastFace = roll
    self:AddRollToHistory(playerName, roll, maximum, practice, game.rollCount, detail)
    self:ChatPrint(playerName .. " rolled " .. roll .. ". " .. detail)
    if loser then
        local won = loser == "opponent"
        self:HandleGameEnd(won and game.target or self:GetUnitPlayerName("player"), won and "WIN" or "LOSS",
            game.wager, game.initialRoll, {opponent = game.target, recordedResult = won and "Won" or "Lost"})
    else
        game.playerTurn = not mine
        if game.playerTurn then self:PlayTurnSound() end
        self:UpdateGameUIState((practice or game.playerTurn) and "ROLLING" or "WAITING_FOR_OPPONENT")
    end
end

local function registerPrefix(prefix)
    local register = C_ChatInfo and C_ChatInfo.RegisterAddonMessagePrefix or RegisterAddonMessagePrefix
    if not register then return false end
    local ok, status = pcall(register, prefix)
    return ok and DRE:IsAccessibleValue(status) and (status == true or status == 0 or status == 1) -- Success or DuplicatePrefix
end

function DRE:EnableDuelMessages()
    self.groupMessagesEnabled = self.groupPrefix and registerPrefix(self.groupPrefix)
    self.inviteMessagesEnabled = registerPrefix(invitePrefix)
    self.emoteSyncEnabled = registerPrefix(syncPrefix)
    if self.inviteMessagesEnabled or self.emoteSyncEnabled or self.groupMessagesEnabled then
        self:RegisterEvent("CHAT_MSG_ADDON", "ReceiveDuelMessage")
    end
end

local function whisper(round, payload)
    local send = C_ChatInfo and C_ChatInfo.SendAddonMessage or SendAddonMessage
    if send then pcall(send, syncPrefix, payload, "WHISPER", round.opponent) end
end

local function newRoundId()
    roundSerial = roundSerial + 1
    return string.format("%08x%06x%08x", time(), math.random(0, 0xffffff), roundSerial)
end

function DRE:NewEmoteRound(opponent, maximum)
    return {id = newRoundId(), opponent = opponent, maximum = maximum}
end

local function acknowledge(round, peer)
    whisper(round, "A:" .. peer .. ":" .. round.id)
end

function DRE:ObserveEmoteOpener(round, isMine, roll)
    round.host, round.opener = isMine, roll
    if not isMine then
        whisper(round, string.format("J:%s:%d:%d", round.id, round.maximum, roll))
    elseif round.requestedRoll == roll then
        acknowledge(round, round.offered)
    else
        round.offered = nil
    end
end

local function sendPerformed(round)
    if round.peer and round.performed and not round.sent then
        round.sent = true
        whisper(round, "E:" .. round.peer .. ":" .. round.id .. ":" .. round.performed)
    end
end

function DRE:SharePerformedEmote(round, token)
    round.performed = token
    sendPerformed(round)
end

local function fromOpponent(sender, opponent)
    if DRE:IsSamePlayer(sender, opponent) then return true end
    -- Addon traffic can qualify a full Forever name with the local realm.
    -- Compare the complete expected address so hyphenated surnames stay intact.
    local realm = GetNormalizedRealmName and GetNormalizedRealmName()
    return DRE:IsAccessibleValue(sender) and DRE:IsAccessibleValue(realm)
        and type(realm) == "string" and realm ~= "" and sender == opponent .. "-" .. realm
end

function DRE:SendInviteMessage(message, target, replyTo)
    local modernSend = C_ChatInfo and C_ChatInfo.SendAddonMessage
    local send = modernSend or SendAddonMessage
    if not self.inviteMessagesEnabled or not send then return false, "addon channel unavailable" end
    local name = self:GetUnitPlayerName("player")
    if not name then return false, "your character name is unavailable" end
    -- Legacy clients generate lowercase hex and echo all 22 hex characters
    -- verbatim. Reserve an uppercase nibble to advertise crossed-offer support.
    local id = replyTo or ("AB" .. newRoundId():sub(3))
    local payload = id .. ":" .. name .. ":" .. message
    local ok, status = pcall(send, invitePrefix, payload, "WHISPER", target)
    if not ok or not self:IsAccessibleValue(status) then return false, "addon send failed" end
    if status ~= 0 and status ~= true and (modernSend or status ~= nil) then
        return false, "addon send failed (" .. tostring(status) .. ")"
    end
    return true, nil, id
end

local function withAddonName(message)
    if DRE.db.profile.challengeSystem.showWhisperAddonName ~= false then
        return "[DeathRoll Enhancer] " .. message
    end
    return message
end

local cancelledWhispers = {}

function DRE:ReplayInvitedOpening(challenge)
    local confirmed = challenge.confirmedOpening
    if self.acceptedChallenge ~= challenge or not challenge.startReady or not confirmed
        or GetTime() >= challenge.expires then return end
    local observed = challenge.observedRolls or {}
    local first
    for index, entry in ipairs(observed) do
        if self:IsSamePlayer(entry.playerName, challenge.sender)
            and entry.roll == confirmed.roll and entry.maxRoll == confirmed.maxRoll then
            first = index
            break
        end
    end
    if not first then return end
    if challenge.double and not self:MatchesDoubleOffer(challenge, challenge.sender, "Won") then return end
    if not self:StartActualGame(challenge.sender, challenge.roll, challenge.wager, nil, challenge.trackTrade, challenge) then return end
    local game = self.gameState
    for index = first, #observed do
        if self.gameState ~= game or not game.isActive then break end
        local entry = observed[index]
        self:HandleGameRoll(entry.playerName, entry.roll, entry.maxRoll, true)
    end
end

function DRE:BufferInvitedRoll(challenge, name, face, maximum)
    if not challenge.startReady or GetTime() >= challenge.expires
        or not (self:IsSamePlayer(name, challenge.sender) or self:IsSamePlayer(name, self:GetUnitPlayerName("player"))) then return end
    local observed = challenge.observedRolls
    if #observed >= 32 then
        self:SendInviteMessage("DEATHROLL_WITHDRAW", challenge.sender, challenge.inviteId)
        self.acceptedChallenge = nil
        self:ClearRecentRollsForPlayer(challenge.sender)
        self:RefreshDuel()
        return
    end
    observed[#observed + 1] = {playerName = name, roll = face, maxRoll = maximum}
    self:ReplayInvitedOpening(challenge)
end

function DRE:WithdrawDuelInvite(cancelledByPlayer)
    local invite = self.outgoingChallenge
    if not invite then return end
    self.outgoingChallenge = nil
    if cancelledByPlayer and invite.whispered then
        cancelledWhispers[invite.target] = invite
        self:SendChatSafely(withAddonName("I've cancelled my DeathRoll challenge. You can ignore my last roll request."), "WHISPER", nil, invite.target)
    end
    if invite.id and not invite.probeOffer then self:SendInviteMessage("DEATHROLL_WITHDRAW", invite.target, invite.id) end
    self:RefreshDuel()
end

local classicRules = "Then we alternate rolling the last result. First to roll 1 loses."

local function classicWhisperText(wager, trackTrade, face)
    local stake = not trackTrade and wager > 0 and (" for " .. DRE:FormatGold(wager)) or ""
    if not face then
        return withAddonName("I challenge you to a DeathRoll" .. stake ..
            "! Stand nearby and type /roll 100 to decide who starts. Highest roll goes first.")
    end
    local instructions = face == 1 and "Type /roll 1 nearby to accept your win. I lose because I rolled 1 first."
        or ("Type /roll " .. face .. " nearby to accept and take your turn. " .. classicRules)
    return withAddonName("I challenge you to a DeathRoll" .. stake .. "! I rolled " .. face .. ". " .. instructions)
end

local function expireInvite(self, invite)
    local remaining = invite.expires - GetTime()
    if remaining > 0 then
        C_Timer.After(remaining, function() expireInvite(self, invite) end)
        return
    end
    if self.outgoingChallenge == invite then
        self:WithdrawDuelInvite()
        self:Print("Invitation to " .. invite.target .. " expired.")
    end
    if self.pendingClassicOpener == invite then
        if self.outgoingChallenge and self.outgoingChallenge.waitingForOpener then
            self:WithdrawDuelInvite()
            self:Print("Previous opening roll did not arrive. Please challenge again.")
        end
        if self:IsGroupRoundActive() or (self.gameState and self.gameState.isActive) then
            invite.drainRound = self:IsGroupRoundActive() and self.groupRound or self.gameState
            self:Print("Still waiting for the previous opening roll. Use /dr cancel to leave the current game.")
        else
            self.pendingClassicOpener = nil
        end
    end
end

local function whisperClassicOffer(self, invite, message)
    local sent, reason = self:SendChatSafely(message, "WHISPER", nil, invite.target)
    if not sent then
        if not invite.id then self:WithdrawDuelInvite() end
        self:Print("Could not whisper the challenge: " .. (reason or "chat unavailable"))
        return false
    end
    invite.whispered = true
    invite.expires = GetTime() + self.Dialogs.DEATHROLL_CHALLENGE_POPUP.timeout
    self:RefreshDuel()
    return true
end

local function requestClassicOpener(self, invite)
    self.pendingClassicOpener = invite
    local ok, reason = pcall(RandomRoll, 1, invite.roll)
    if not ok then
        self.pendingClassicOpener = nil
        self:WithdrawDuelInvite()
        self:Print("Could not roll the challenge opener: " .. tostring(reason))
    end
    return ok
end

local function beginClassicFallback(self, invite)
    if self.outgoingChallenge ~= invite or self.disabled or invite.received or invite.syncOpening or invite.whispered
        or invite.rollingOpener or GetTime() >= invite.expires then return false end
    local prior = cancelledWhispers[invite.target]
    if prior and GetTime() < prior.expires then
        if not invite.waitingForPrior then
            invite.waitingForPrior = true
            C_Timer.After(prior.expires - GetTime(), function() beginClassicFallback(self, invite) end)
        end
        return true
    end
    if invite.directOpening then
        -- This probe never opened a popup. Retire it before using the human path.
        invite.id, invite.probeOffer = nil, nil
        invite.rollingOpener = true
        self:RefreshDuel()
        return requestClassicOpener(self, invite)
    end
    return whisperClassicOffer(self, invite, classicWhisperText(invite.wager, invite.trackTrade))
end

function DRE:ConsumeClassicOpener(invite, name, face, maximum)
    if maximum ~= invite.roll or not self:IsBoundedInteger(face, 1, maximum)
        or not self:IsSamePlayer(name, self:GetUnitPlayerName("player")) then return false end
    self.pendingClassicOpener = nil
    invite.rollingOpener = nil
    if self.outgoingChallenge == invite and GetTime() < invite.expires then
        invite.openingFace = face
        whisperClassicOffer(self, invite, classicWhisperText(invite.wager, invite.trackTrade, face))
    elseif invite.afterOpener then
        invite.afterOpener()
    end
    return true
end

function DRE:HandleManualInviteRoll(invite, name, face, maximum)
    if invite.syncOpening or not invite.whispered or GetTime() >= invite.expires
        or not self:IsSamePlayer(name, invite.target) then return end
    if maximum ~= (invite.openingFace or 100) then
        local instruction = not invite.openingFace and "First, type /roll 100 to decide who starts."
            or (invite.openingFace == 1 and "Please type /roll 1 nearby to accept your win."
                or ("Please type /roll " .. invite.openingFace .. " nearby to accept and take your turn."))
        self:SendRollReminder(invite, instruction .. " Your previous roll wasn't counted.")
        return
    end
    self:WithdrawDuelInvite()
    local terms = {mode = "classic", manualOpponent = true}
    if not invite.openingFace then
        terms.opponentRollOff = face
        self:StartDeathRoll(invite.target, invite.roll, invite.wager, invite.trackTrade, terms)
    elseif self:StartActualGame(invite.target, invite.roll, invite.wager, nil, invite.trackTrade, terms) then
        self:HandleGameRoll(self:GetUnitPlayerName("player"), invite.openingFace, invite.roll)
        -- With a losing opener, /roll 1 only consents to the host's loss.
        if invite.openingFace > 1 then self:HandleGameRoll(invite.target, face, maximum) end
    end
end

local function whisperRollOff(self, target, message)
    local sent, reason = self:SendChatSafely(withAddonName(message), "WHISPER", nil, target)
    if not sent then self:Print("Could not whisper roll-off instructions: " .. (reason or "chat unavailable")) end
end

function DRE:HandleOpeningRollOff(game, name, face, maximum)
    local faces = game.rollOff
    local seat
    if self:IsSamePlayer(name, self:GetUnitPlayerName("player")) then seat = "player"
    elseif self:IsSamePlayer(name, game.target) then seat = "opponent"
    else return end
    if faces[seat] then return end
    if maximum ~= game.currentRoll then
        if seat == "opponent" then
            self:SendRollReminder(game, "First, type /roll 100 to decide who starts. Your previous roll wasn't counted.")
        end
        return
    end
    faces[seat] = face
    if seat == "player" then game.pendingRoll = nil end
    game.playerTurn = not faces.player
    if faces.player and faces.opponent then
        if faces.player == faces.opponent then
            game.rollOff, game.playerTurn = {}, true
            self:UpdateRollHistoryStatus(string.format("Roll-off tied at %d. Both players reroll.", face))
            whisperRollOff(self, game.target, string.format("Tied at %d! Both /roll %d again.", face, maximum))
            self:PerformRoll()
            return
        end
        game.rollOff = nil
        game.playerTurn = faces.player > faces.opponent
        game.awaitingOpeningRoll = true
        game.currentRoll = game.initialRoll
        self:UpdateRollHistoryStatus(string.format("Roll-off: you %d, %s %d. %s goes first.", faces.player, game.target, faces.opponent,
            game.playerTurn and self:GetUnitPlayerName("player") or game.target))
        local instruction = game.playerTurn and "I'll choose the starting number and roll first. Then roll my result."
            or "You go first! Pick a starting number and roll it, e.g. /roll 1000."
        whisperRollOff(self, game.target, string.format("I rolled %d, you rolled %d. %s %s", faces.player, faces.opponent, instruction, classicRules))
        if game.playerTurn then self:PlayTurnSound() end
    end
    self:UpdateGameUIState(game.playerTurn and "ROLLING" or "WAITING_FOR_OPPONENT")
end

function DRE:InviteToDuel(target, roll, wager, trackTrade, terms)
    if self:HasActiveGame() or self.pendingChallenge or self.acceptedChallenge then return false end
    if trackTrade == nil then trackTrade = self:IsTradeWagerModeEnabled() end
    local classic = not terms or ((terms.mode or "classic") == "classic" and not terms.double)
    local directOpening = classic and self.db.profile.challengeSystem.classicWhisperRollOff == false
    -- A native reply to the previous whisper carries no invitation ID or wager.
    for name, prior in pairs(cancelledWhispers) do
        if GetTime() >= prior.expires then
            cancelledWhispers[name] = nil
        elseif classic and self:IsSamePlayer(name, target) and
            (prior.wager ~= wager or prior.trackTrade ~= trackTrade or prior.roll ~= roll
            or prior.directOpening ~= directOpening) then
            self:Print(string.format("Wait %d seconds before changing the challenge terms for %s. Their last roll request was cancelled.",
                math.ceil(prior.expires - GetTime()), target))
            return false
        end
    end
    local timeout = self.Dialogs.DEATHROLL_CHALLENGE_POPUP.timeout
    local invite = {target = target, roll = roll, wager = wager, trackTrade = trackTrade, expires = GetTime() + timeout,
        directOpening = directOpening,
        mode = terms and terms.mode or "classic", double = terms and terms.double}
    self.outgoingChallenge = invite
    self:ClearRecentRollsForPlayer(target)
    self:RefreshDuel()
    local function sendOffer()
        if self.outgoingChallenge ~= invite or self.disabled or GetTime() >= invite.expires then return false end
        local pending = self:GetPendingClassicOpener(roll)
        if pending then
            pending.afterOpener = sendOffer
            return true
        end
        invite.waitingForOpener = nil
        local sent, id, sendError, probeOffer = self:SendChallengeWhisper(target, roll, wager, trackTrade, terms, directOpening)
        if not sent and not (classic and sendError) then
            self:WithdrawDuelInvite()
            return false
        end
        invite.id, invite.probeOffer = id, probeOffer
        if classic then
            if not sent then return beginClassicFallback(self, invite) end
            C_Timer.After(3, function() beginClassicFallback(self, invite) end)
        end
        return true
    end
    local previous = self:GetPendingClassicOpener(roll)
    if previous then
        -- A peer must never see an old /roll after accepting a new popup.
        invite.waitingForOpener = true
        previous.afterOpener = sendOffer
        self:RefreshDuel()
    elseif not sendOffer() then
        return false
    end
    C_Timer.After(timeout, function() expireInvite(self, invite) end)
    return true
end

-- A duplicate offer can arrive after the popup closes, or after its withdrawal.
-- Keep a bounded session history; unrelated senders may generate their own IDs.
local recentOffers, nextOfferSlot = {}, 1
local function sawOffer(key)
    for _, previous in ipairs(recentOffers) do
        if previous == key then return true end
    end
    return false
end

local function rememberOffer(key)
    recentOffers[nextOfferSlot] = key
    nextOfferSlot = nextOfferSlot % 128 + 1
end

local function electionName(name)
    if (RegionalUniqueNamesEnabled and RegionalUniqueNamesEnabled()) or name:find("-", 1, true) then return name end
    local realm = GetNormalizedRealmName and GetNormalizedRealmName() or (GetRealmName and GetRealmName())
    if DRE:IsAccessibleValue(realm) and type(realm) == "string" then return name .. "-" .. realm:gsub("%s", "") end
    return name
end

local function sortsFirst(a, b)
    -- Lua string comparison uses the client's locale. Compare bytes on both seats.
    for i = 1, math.min(#a, #b) do
        local x, y = a:byte(i), b:byte(i)
        if x ~= y then return x < y end
    end
    return #a < #b
end

function DRE:ResolveCrossedDuelInvite(outgoing, sender, id)
    if outgoing.probeOffer then
        -- Only the peer has sent a real challenge so far.
        self:WithdrawDuelInvite()
        return true
    end
    outgoing.received = true
    -- A peer without the capability ignores our offer while theirs is pending.
    if id:sub(1, 1) == "A" and not outgoing.peerCannotAccept then
        if id == outgoing.id then
            local mine = self:GetUnitPlayerName("player")
            if not mine or not sortsFirst(electionName(sender), electionName(mine)) then return false end
        elseif not sortsFirst(id, outgoing.id) then
            return false
        end
    end
    self:WithdrawDuelInvite()
    return true
end

function DRE:ReceiveDuelMessage(event, prefix, payload, channel, sender)
    if self.disabled or not self:IsAccessibleValue(prefix) then return end
    if self.groupMessagesEnabled and prefix == self.groupPrefix then
        return self:ReceiveGroupMessage(payload, channel, sender)
    end
    if prefix == syncPrefix then return self:ReceiveEmoteSync(event, prefix, payload, channel, sender) end
    if prefix ~= invitePrefix or not self.inviteMessagesEnabled or not self:IsAccessibleValue(channel) or channel ~= "WHISPER"
        or not self:IsAccessibleValue(payload) or type(payload) ~= "string" or #payload > 255 then return end
    local id, name, message = payload:match("^(%x+):([^:]+):(.+)$")
    if not id or #id ~= 22 or not self:IsValidPlayerName(name) then return end
    if RegionalUniqueNamesEnabled and RegionalUniqueNamesEnabled() then
        if not fromOpponent(sender, name) then return end
    else
        -- For realm-based names the receiver needs the server's full sender address.
        name = self:NormalizePlayerName(sender)
        if not name then return end
    end
    if message == "DEATHROLL_START" then
        local accepted = self.acceptedChallenge
        if not accepted or not accepted.syncOpening or accepted.inviteId ~= id
            or not self:IsSamePlayer(accepted.sender, name) or GetTime() >= accepted.expires then return end
        if not accepted.startReady then
            accepted.startReady, accepted.observedRolls = true, {}
        end
        self:SendInviteMessage("DEATHROLL_START_READY", name, id)
    elseif message == "DEATHROLL_START_READY" then
        local invite = self.outgoingChallenge
        if not invite or not invite.syncOpening or invite.id ~= id or not self:IsSamePlayer(invite.target, name)
            or GetTime() >= invite.expires then return end
        if invite.double and not self:MatchesDoubleOffer(invite, invite.target, "Lost") then
            self:WithdrawDuelInvite()
            return
        end
        self.outgoingChallenge = nil
        self:StartDeathRoll(invite.target, invite.roll, invite.wager, invite.trackTrade, invite)
        self:RefreshDuel()
        self:Print(name .. " accepted your DeathRoll challenge!")
    elseif message:match("^DEATHROLL_OPEN:") then
        local accepted = self.acceptedChallenge
        if not accepted or not accepted.syncOpening or not accepted.startReady or accepted.inviteId ~= id
            or not self:IsSamePlayer(accepted.sender, name) or accepted.confirmedOpening then return end
        local face, maximum = message:match("^DEATHROLL_OPEN:(%d+):(%d+)$")
        face, maximum = tonumber(face), tonumber(maximum)
        if maximum ~= accepted.roll or not self:IsBoundedInteger(face, 1, maximum) then return end
        accepted.confirmedOpening = {roll = face, maxRoll = maximum}
        self:ReplayInvitedOpening(accepted)
    elseif message == "DEATHROLL_PROBE" then
        self:SendInviteMessage("DEATHROLL_READY", name, id)
    elseif message == "DEATHROLL_READY" then
        local invite = self.outgoingChallenge
        if not invite or not invite.probeOffer or invite.id ~= id or not self:IsSamePlayer(invite.target, name)
            or GetTime() >= invite.expires then return end
        local offer = invite.probeOffer
        invite.probeOffer, invite.received = nil, true
        local sent, reason = self:SendInviteMessage(offer, invite.target, id)
        if not sent then
            self:WithdrawDuelInvite()
            self:Print("Could not send the challenge: " .. (reason or "addon channel unavailable"))
        end
    elseif message:match("^DEATHROLL_CHALLENGE:") then
        -- Explicit Classic terms are understood by older peers. Updated peers
        -- acknowledge delivery even when their popup preferences suppress the offer.
        if message:match("^DEATHROLL_CHALLENGE:%d+:%d+:fixed:classic$") or message:match("^DEATHROLL_CHALLENGE:%d+:0:trade:classic$") then
            self:SendInviteMessage("DEATHROLL_RECEIVED", name, id)
        end
        local key = name .. ":" .. id
        if sawOffer(key) then return end
        local outgoing = self.outgoingChallenge
        local crossed
        if outgoing and outgoing.id and self:IsSamePlayer(outgoing.target, name) then
            if GetTime() >= outgoing.expires then self:WithdrawDuelInvite() else crossed = outgoing end
        end
        local handled, reason = self:HandleChallengeWhisper(message, name, id, crossed)
        if handled then
            rememberOffer(key)
            if crossed and self.outgoingChallenge == crossed then
                crossed.alternative = {id = id, message = message}
            end
        elseif crossed and reason == "unavailable" and id:sub(1, 1) == "A" then
            self:SendInviteMessage("DEATHROLL_UNAVAILABLE", name, id)
        end
    elseif message == "DEATHROLL_RECEIVED" or message == "DEATHROLL_ACCEPT" or message == "DEATHROLL_ACCEPT_OPEN" or message == "DEATHROLL_DECLINE"
        or message == "DEATHROLL_UNAVAILABLE" then
        local invite = self.outgoingChallenge
        if not invite or invite.id ~= id or not self:IsSamePlayer(invite.target, name) then return end
        if GetTime() >= invite.expires then self:WithdrawDuelInvite(); return end
        if invite.probeOffer then return end
        if message == "DEATHROLL_RECEIVED" then invite.received = true; return end
        if invite.syncOpening then return end
        if message == "DEATHROLL_UNAVAILABLE" then
            invite.peerCannotAccept = true
            local other = invite.alternative
            if other then self:HandleChallengeWhisper(other.message, name, other.id, invite) end
            return
        end
        if message == "DEATHROLL_ACCEPT_OPEN" then
            if id:sub(1, 2) ~= "AB" then return end
            if invite.double and not self:MatchesDoubleOffer(invite, invite.target, "Lost") then
                self:WithdrawDuelInvite()
                return
            end
            invite.syncOpening = true
            invite.whispered, invite.received = nil, true
            local sent = self:SendInviteMessage("DEATHROLL_START", name, id)
            if not sent then self:WithdrawDuelInvite() end
            return
        end
        self.outgoingChallenge = nil
        if message == "DEATHROLL_ACCEPT" then
            if invite.double and not self:MatchesDoubleOffer(invite, invite.target, "Lost") then
                self:SendInviteMessage("DEATHROLL_WITHDRAW", invite.target, invite.id)
                self:RefreshDuel()
                return
            end
            self:StartDeathRoll(invite.target, invite.roll, invite.wager, invite.trackTrade, invite)
        end
        self:RefreshDuel()
        self:Print(name .. (message == "DEATHROLL_ACCEPT" and " accepted your DeathRoll challenge!" or " declined your DeathRoll challenge."))
    elseif message == "DEATHROLL_WITHDRAW" then
        local key = name .. ":" .. id
        if not sawOffer(key) then rememberOffer(key) end
        local outgoing = self.outgoingChallenge
        if outgoing and outgoing.alternative and outgoing.alternative.id == id and self:IsSamePlayer(outgoing.target, name) then
            outgoing.alternative = nil
        end
        local invite = self.pendingChallenge or self.acceptedChallenge
        if not invite or invite.inviteId ~= id or not self:IsSamePlayer(invite.sender, name) then return end
        if self.pendingChallenge == invite then self.pendingChallenge = nil end
        if self.acceptedChallenge == invite then self.acceptedChallenge = nil end
        if self.activeDialog and self.activeDialog.data == invite then self:CloseDialog(self.activeDialog, false, "override") end
        self:ClearRecentRollsForPlayer(name)
        self:RefreshDuel()
    end
end

function DRE:ReceiveEmoteSync(_, prefix, payload, channel, sender)
    if self.disabled or not self.emoteSyncEnabled or not self:IsAccessibleValue(prefix) or prefix ~= syncPrefix
        or not self:IsAccessibleValue(channel) or channel ~= "WHISPER"
        or not self:IsAccessibleValue(payload) or type(payload) ~= "string" or #payload > 96 then return end
    local result = UI.duelResult
    local round = self.gameState and self.gameState.emoteRound or (result and result.emoteRound)
    if not round or not fromOpponent(sender, round.opponent)
        or (round.finishedAt and GetTime() - round.finishedAt > (self.recentRollTimeWindow or 60) + 2) then return end

    local peer, maximum, opener = payload:match("^J:(%x+):(%d+):(%d+)$")
    if peer then
        if #peer ~= 22 or round.host == false or round.peer or tonumber(maximum) ~= round.maximum then return end
        opener = tonumber(opener)
        if not self:IsBoundedInteger(opener, 1, round.maximum) or (round.opener and round.opener ~= opener) then return end
        round.offered, round.requestedRoll = peer, opener
        if round.host then acknowledge(round, peer) end
        return
    end

    local addressed
    addressed, peer = payload:match("^A:(%x+):(%x+)$")
    if addressed then
        if addressed ~= round.id or #peer ~= 22 or round.peer or round.host == nil then return end
        if round.host and peer ~= round.offered then return end
        round.peer = peer
        if not round.host then acknowledge(round, peer) end
        sendPerformed(round)
        return
    end

    local token
    addressed, peer, token = payload:match("^E:(%x+):(%x+):([A-Z]+)$")
    if addressed ~= round.id or (peer ~= round.peer and peer ~= round.offered) or round.received then return end
    if not self:IsResultEmote(true, token) and not self:IsResultEmote(false, token) then return end
    if result and not self:IsResultEmote(result.result == "Lost", token) then return end
    round.received = token
    if result and UI.tableHero then UI.tableHero:SyncOpponentReaction(result) end
end

local function money(amount)
    if amount == nil then return "Unavailable" end
    return GetCoinTextureString and GetCoinTextureString(amount) or DRE:FormatGold(amount)
end

local function label(parent, font)
    local widget = AceGUI:Create("Label")
    widget:SetFullWidth(true)
    widget:SetFontObject(font)
    parent:AddChild(widget)
    return widget
end

local function showChallengePreview(widget)
    local setup = UI.duelWidgets
    if not setup or setup.phase ~= "setup" or setup.action ~= widget or widget.disabled
        or setup.accepted or setup.observed or DRE.pendingChallenge then return end
    if DRE:IsSamePlayer(DRE:GetUnitPlayerName("target"), DRE:GetUnitPlayerName("player")) then return end
    local mode = UI.duelMode or "classic"
    if mode == "classic" and not DRE.db.profile.challengeSystem.sendWhisper then return end
    GameTooltip:SetOwner(widget.control, "ANCHOR_TOP")
    if mode == "classic" then
        local direct = DRE.db.profile.challengeSystem.classicWhisperRollOff == false
        local message = classicWhisperText(DRE:CalculateWagerFromUI(), DRE:IsTradeWagerModeEnabled(), direct and "<roll>" or nil)
        GameTooltip:SetText("Whisper preview")
        GameTooltip:AddLine("Sent if the opponent's addon doesn't respond.", 0.9, 0.75, 0.55)
        GameTooltip:AddLine(message, 1, 1, 1, true)
        if direct then
            GameTooltip:AddLine("Your opening roll replaces <roll>. On a 1, they can type /roll 1 to claim the win.", 0.9, 0.75, 0.55, true)
        end
    else
        GameTooltip:SetText("Invitation preview")
        GameTooltip:AddLine("The other player needs the addon to accept this invitation.", 0.9, 0.75, 0.55, true)
        local terms = {sender = DRE:GetUnitPlayerName("player"), mode = mode,
            roll = tonumber(UI.rollEdit:GetText()), wager = DRE:CalculateWagerFromUI()}
        local valid, reason = DRE:ValidateGameInputs(terms.sender, terms.roll, terms.wager)
        if valid then
            GameTooltip:AddLine(DRE:FormatDuelInviteText(terms, DRE:IsTradeWagerModeEnabled()), 1, 1, 1, true)
        else
            GameTooltip:AddLine(reason, 1, 1, 1, true)
        end
    end
    GameTooltip:Show()
end

local function button(parent, caption, width, click)
    local widget = DRE:CreateWindowWidget("Button")
    widget:SetRelativeWidth(width)
    widget:SetText(caption)
    widget:SetCallback("OnClick", click)
    parent:AddChild(widget)
    return widget
end

local function metric(parent, caption, width)
    local widget = AceGUI:Create("DRETableMetric")
    widget:SetLabel(caption)
    widget:SetRelativeWidth(width)
    parent:AddChild(widget)
    return widget
end

local function numberField(parent, caption, value, digits, width, onChange)
    local widget = DRE:CreateWindowWidget("EditBox")
    widget:SetRelativeWidth(width)
    widget:SetLabel(caption)
    widget:SetText(tostring(value))
    widget:SetMaxLetters(digits)
    widget:DisableButton(true)
    widget:SetCallback("OnTextChanged", function(edit, _, text)
        local number = text:gsub("%D", ""):sub(1, digits)
        if text ~= number then edit:SetText(number) end
        if onChange then onChange(number) end
    end)
    parent:AddChild(widget)
    return widget
end

local function pendingFor(result)
    local ownerGUID = DRE:GetTradeOwnerGUID()
    if not ownerGUID then return end
    for _, item in ipairs(DRE.db.profile.pendingTradeWagers or {}) do
        if item.ownerGUID == ownerGUID and item.gameId == result.gameId and DRE:IsSamePlayer(item.playerName, result.playerName) then
            return item
        end
    end
end

function DRE:RememberDuelResult(id, opponent, result, wager, recordedAt, tracked, rolls, game)
    if not game and id then
        local _, _, record = self:FindGameRecordById(id)
        game = record
    end
    game = game or {}
    if not rolls and (game.playerFace or game.opponentFace) then rolls = {player = game.playerFace, opponent = game.opponentFace} end
    local score = game.score or (game.playerScore and {player = game.playerScore, opponent = game.opponentScore})
    local item = {gameId = id, playerName = opponent, result = result, wager = wager or 0,
        mode = game.mode or "classic", initialRoll = game.initialRoll, matchId = game.matchId or "manual",
        manualOpponent = game.manualOpponent,
        double = game.double, proposedDouble = game.proposedDouble, lastFace = game.lastFace, score = score,
        seriesPayment = game.seriesPayment, recordedAt = recordedAt, tracked = tracked,
        rematchInvalid = game.rematchInvalid, outcomeEdited = game.outcomeEdited,
        rolls = rolls or ((game.mode == "highRoller" or game.outcomeEdited) and {}) or {[result == "Won" and "opponent" or "player"] = game.lastFace or 1}}
    UI.duelResult = item
    UI.lastDuelResult = item
    UI.duelRestored = true
    if tracked then
        local delay = math.max(0, recordedAt + self.TRADE_WAGER_TIMEOUT + 1 - time())
        C_Timer.After(delay, function()
            if UI.duelResult == item then self:RefreshDuel() end
        end)
    end
end

function DRE:DuelSeriesTotal(game, outcome)
    local even = ((outcome or game.result) == "Won") == game.proposedDouble
    return even and 0 or game.wager * 2
end

function DRE:MarkSeriesSettled(gameId)
    local result = UI.lastDuelResult
    if not result or result.gameId ~= gameId then return end
    local receipt = result.seriesPayment or {ownerGUID = self:GetTradeOwnerGUID()}
    receipt.paid = result.double and self:DuelSeriesTotal(result) or result.wager
    result.seriesPayment = receipt
    local game = self.gameState
    if game and game.double == result.matchId and self:IsSamePlayer(game.target, result.playerName) then
        game.seriesPayment = receipt
    end
end

function DRE:ConfirmSeriesTrade(trade)
    -- A rematch has a fixed wager. Only its receipt changes when the exact
    -- outstanding amount moves in one direction in an otherwise unassigned trade.
    local result = trade.seriesResult
    if not result or result ~= UI.lastDuelResult or not result.double then return end
    local receipt = result.seriesPayment
    if receipt and (receipt.groupConflict or receipt.ownerGUID ~= trade.ownerGUID) then return end
    if time() - result.recordedAt > self.TRADE_WAGER_TIMEOUT
        or not self:IsSamePlayer(result.playerName, trade.partner) then return end
    local game = self.gameState
    if self:HasActiveGame() and not (game and game.double == result.matchId and self:IsSamePlayer(game.target, trade.partner))
        and not (self.outgoingChallenge and self.outgoingChallenge.double == result.matchId) then return end

    local total = self:DuelSeriesTotal(result)
    local due = math.abs(total - (receipt and receipt.paid or 0))
    if due == 0 then return end
    local won = result.result == "Won"
    if trade.myGold == (won and 0 or due) and trade.theirGold == (won and due or 0) then
        self:MarkSeriesSettled(result.gameId)
        return true
    end
end

local function rematchStake(result)
    if not result or result.manualOpponent or result.rematchInvalid or not result.initialRoll or result.initialRoll < 2 then return end
    local stake = result.wager
    if result.tracked then stake = result.paid end
    if not stake or stake <= 0 then return end
    if result.double then
        -- A comeback closes the series at even for both players.
        stake = DRE:DuelSeriesTotal(result)
        if stake == 0 then return end
    end
    if stake <= DRE.MAX_WAGER then return stake end
end

function DRE:MatchesDoubleOffer(terms, opponent, outcome)
    local prior = UI.lastDuelResult
    local stake = rematchStake(prior)
    if not stake or prior.result ~= outcome or not self:IsSamePlayer(opponent, prior.playerName)
        or terms.double ~= prior.matchId or terms.mode ~= prior.mode or terms.roll ~= prior.initialRoll
        or terms.wager ~= stake then return false end
    if not prior.gameId then return self:IsSamePlayer(opponent, self:GetUnitPlayerName("player")) end
    local name, _, record = self:FindGameRecordById(prior.gameId)
    return self:IsSamePlayer(name, opponent) and record and record.result == outcome
        and record.goldAmount == (prior.paid or prior.wager) and record.initialRoll == prior.initialRoll
end

local function offerDouble(result)
    if UI.duelResult ~= result or DRE:HasActiveGame() or DRE.pendingChallenge or DRE.acceptedChallenge then return end
    local terms = {mode = result.mode, double = result.matchId, wager = rematchStake(result), roll = result.initialRoll}
    if not terms.wager or not DRE:MatchesDoubleOffer(terms, result.playerName, "Lost") then return end
    if DRE:IsSamePlayer(result.playerName, DRE:GetUnitPlayerName("player")) then
        DRE:StartDeathRoll(result.playerName, terms.roll, terms.wager, false, terms)
    else
        DRE:InviteToDuel(result.playerName, terms.roll, terms.wager, false, terms)
    end
end

function DRE:ReviewDuelTrade(partner)
    local trade = self.tradeTracking
    for _, pending in ipairs(self.db.profile.pendingTradeWagers or {}) do
        local offered = pending.result == "Won" and trade.theirGold or trade.myGold
        if trade.ownerGUID and pending.ownerGUID == trade.ownerGUID and self:IsSamePlayer(pending.playerName, partner) and offered > 0 then
            pending.duelPaymentReview = true
        end
    end
    self:RefreshDuel()
end

function DRE:ConfirmDuelPayment(pending, amount)
    -- A saved pending game can settle after login, before the window first opens.
    if not UI.duelRestored then
        self:RememberDuelResult(pending.gameId, pending.playerName, pending.result, 0, pending.recordedAt, true)
    end
    local result = UI.lastDuelResult
    if result and result.gameId == pending.gameId and self:IsSamePlayer(result.playerName, pending.playerName) then
        result.paid = amount
        result.seriesPayment = {paid = amount, ownerGUID = pending.ownerGUID}
        self:RefreshDuel()
    end
end

-- A merge can move the displayed game to another history entry. A reset removes it.
function DRE:RefreshDuelResultFromHistory()
    local result = UI.lastDuelResult
    if not result or not result.gameId then return end
    local opponent = self:FindGameRecordById(result.gameId)
    if opponent == result.playerName then return end
    if opponent then
        result.playerName = opponent
    else
        UI.lastDuelResult = nil
        UI.duelResult = nil
    end
    self:RefreshDuel()
end

function DRE:UpdateEditedDuel(id, outcome, wager, stillPending, record, settlementChanged)
    local result = UI.lastDuelResult
    if not result or result.gameId ~= id then return end
    if outcome then
        -- Edited terms no longer describe the series the two players accepted.
        if result.double and settlementChanged and (result.result ~= outcome or result.wager ~= wager) then
            result.double, result.proposedDouble = nil, nil
        end
        if result.result ~= outcome then
            result.rolls = {}
            result.score, result.lastFace, result.outcomeEdited = nil, nil, true
            result.emoteRound = nil
            if UI.tableHero then UI.tableHero:StopGestures() end
        end
        result.result = outcome
        result.initialRoll, result.rematchInvalid = record.initialRoll, record.rematchInvalid
        if settlementChanged then
            result.wager, result.paid, result.tracked, result.seriesPayment = wager, nil, stillPending, nil
        end
    else
        UI.lastDuelResult = nil
        UI.duelResult = nil
    end
    self:RefreshDuel()
end

local function payout(result)
    if result.double then
        local total = DRE:DuelSeriesTotal(result)
        local won = result.result == "Won"
        local summary = total == 0 and "Series even  ·  0g"
            or ((won and "Series win  " or "Series loss  ") .. money(total))
        if not result.seriesPayment then return summary end
        local due = math.abs(total - result.seriesPayment.paid)
        if due == 0 then return summary .. "\nSettled in full" end
        local balance = money(due)
        local direction = won and (result.playerName .. " owes you " .. balance)
            or ("You owe " .. result.playerName .. " " .. balance)
        local caption = "Balance if " .. DRE:FormatGold(result.seriesPayment.paid) .. " is all that was paid"
        return summary .. "\n" .. direction, nil, caption
    end
    if DRE:IsSamePlayer(result.playerName, DRE:GetUnitPlayerName("player")) then return "Practice duel" end
    if not result.tracked then return "Wager  " .. money(result.wager) end
    if result.paid then
        local verb = result.result == "Won" and "Received " or "Paid "
        local preposition = result.result == "Won" and " from " or " to "
        return verb .. money(result.paid) .. preposition .. result.playerName
    end
    if time() - result.recordedAt > DRE.TRADE_WAGER_TIMEOUT then return "Payment window expired", true end
    local pending = pendingFor(result)
    if not pending then return "Payment tracking closed" end
    if pending.manualAssignmentRequired or pending.duelPaymentReview then return "Review payment", true end
    local fixedId = DRE:FindFixedPayout(pending.ownerGUID, pending.playerName, pending.result)
    if fixedId then
        local fixedAt = DRE.db.profile.fixedPayouts[fixedId].recordedAt
        local expires = fixedAt + DRE.TRADE_WAGER_TIMEOUT + 1
        if fixedAt < pending.recordedAt and expires ~= result.fixedRefreshAt then
            result.fixedRefreshAt = expires
            C_Timer.After(math.max(0, expires - time()), function()
                if UI.duelResult == result then DRE:RefreshDuel() end
            end)
        end
        return "Review payment", true
    end
    local trade = DRE.tradeTracking
    if trade and not trade.closedAt and not trade.completed and DRE:IsSamePlayer(trade.partner, result.playerName) then
        return "You offer  " .. money(trade.myGold) .. "     They offer  " .. money(trade.theirGold)
    end
    return "Awaiting payment"
end

local function newDuel()
    UI.duelResult = nil
    UI.duelMode = nil
    DRE:RefreshDuel()
end

local function restorePending()
    if UI.duelRestored then return end
    local ownerGUID = DRE:GetTradeOwnerGUID()
    if not ownerGUID then return end
    UI.duelRestored = true
    local records = DRE:PrunePendingTradeWagers()
    local pending = DRE.db.profile.pendingTradeWagers or {}
    for i = #pending, 1, -1 do
        local p = pending[i]
        if p.ownerGUID == ownerGUID then
            DRE:RememberDuelResult(p.gameId, p.playerName, p.result, 0, p.recordedAt, true, nil, records[p.gameId].game)
            return
        end
    end
end

local function createWidgets(pane, phase, review, tradeWager, accepted, doubleStake, chooseRange)
    local previous = UI.duelWidgets
    if previous and previous.action and GameTooltip and GameTooltip:IsOwned(previous.action.control) then GameTooltip:Hide() end
    UI.rollEdit, UI.goldEdit, UI.silverEdit, UI.copperEdit = nil, nil, nil, nil
    pane:ReleaseChildren()
    pane:SetScroll(0)
    local footer = UI.tableFooter
    footer:ReleaseChildren()
    local w = {phase = phase, review = review, tradeWager = tradeWager, accepted = accepted, doubleStake = doubleStake, chooseRange = chooseRange}
    local hero = UI.tableHero
    -- Animate changes within an open duel. A newly selected tab starts at its final size.
    hero:SetDuelPhase(phase, UI.duelWidgets ~= nil and phase ~= "group" and UI.duelWidgets.phase ~= "group", tradeWager)
    w.heading, w.detail = hero.heading, hero.detail
    w.heading:SetTextColor(0.99, 0.94, 0.86)
    local titles = {setup = "DUEL CHALLENGE", inviting = "DUEL CHALLENGE", result = "DUEL RESULT", group = "GROUP ROUND"}
    hero.stage:SetText(titles[phase] or "")
    if phase == "setup" then
        local function previewChanged()
            if w.action and GameTooltip and GameTooltip:IsOwned(w.action.control) then showChallengePreview(w.action) end
        end
        UI.rollEdit = numberField(pane, "Starting roll", UI.inputRoll or DRE:GetDefaultStartingRoll(), 6, 11/32, previewChanged)
        w.useGold = button(pane, "Use My Gold", 10/32, function()
            UI.rollEdit:SetText(tostring(DRE:CalculateAutoRoll()))
            previewChanged()
        end)
        w.useGold:SetDisabled(accepted ~= nil)
        w.mode = DRE:CreateTableDropdownField(pane, "Mode", 11/32)
        w.mode:SetList(modes, modeOrder)
        w.mode:SetValue(accepted and accepted.mode or UI.duelMode or "classic")
        w.mode:SetDisabled(accepted ~= nil)
        w.mode:SetCallback("OnValueChanged", function(_, _, value)
            if not accepted and modes[value] then UI.duelMode = value; DRE:RefreshDuel() end
        end)
        w.rollOff = DRE:CreateWindowWidget("CheckBox")
        w.rollOff:SetRelativeWidth(0.5)
        w.rollOff:SetLabel("Roll to see who starts")
        w.rollOff:SetCallback("OnValueChanged", function(widget, _, value)
            if UI.duelWidgets == w and not widget.disabled then
                DRE.db.profile.challengeSystem.classicWhisperRollOff = value
            end
        end)
        w.rollOff:SetCallback("OnEnter", function(widget)
            GameTooltip:SetOwner(widget.frame, "ANCHOR_RIGHT")
            GameTooltip:SetText("Classic whisper challenges")
            GameTooltip:AddLine("When on, you both /roll. The higher roller picks the starting number.\nWhen off, you roll first. They type /roll with your result to join.", 1, 1, 1, true)
            GameTooltip:Show()
        end)
        w.rollOff:SetCallback("OnLeave", function(widget)
            if GameTooltip:IsOwned(widget.frame) then GameTooltip:Hide() end
        end)
        pane:AddChild(w.rollOff)
        w.tradeWagerToggle = DRE:CreateWindowWidget("CheckBox")
        w.tradeWagerToggle:SetRelativeWidth(0.5)
        w.tradeWagerToggle:SetLabel("Wager from trade")
        w.tradeWagerToggle:SetDivider(true)
        w.tradeWagerToggle:SetCallback("OnValueChanged", function(widget, _, value)
            if UI.duelWidgets == w and not widget.disabled then
                DRE:SetTradeWagerModeEnabled(value)
            end
        end)
        w.tradeWagerToggle:SetCallback("OnEnter", function(widget)
            GameTooltip:SetOwner(widget.frame, "ANCHOR_RIGHT")
            GameTooltip:SetText("Wager from trade")
            GameTooltip:AddLine(UI.tradeWagerHint, 1, 1, 1, true)
            GameTooltip:Show()
        end)
        w.tradeWagerToggle:SetCallback("OnLeave", function(widget)
            if GameTooltip:IsOwned(widget.frame) then GameTooltip:Hide() end
        end)
        pane:AddChild(w.tradeWagerToggle)
        if accepted and accepted.double then
            label(pane, GameFontHighlightSmall):SetText(DRE:DuelTermsText(accepted))
        elseif not tradeWager then
            -- Binary fractions keep all three fields on one Flow row at fractional widths.
            UI.goldEdit = numberField(pane, "Gold", 0, 6, 13/32, previewChanged)
            UI.silverEdit = numberField(pane, "Silver", 0, 2, 19/64, previewChanged)
            UI.copperEdit = numberField(pane, "Copper", 0, 2, 19/64, previewChanged)
            DRE:SetWagerInputs(accepted and accepted.wager or UI.inputWager)
        end
        w.action = button(footer, "Challenge", accepted and 0.66 or 1, function()
            if UI.duelWidgets ~= w or DRE.acceptedChallenge ~= accepted then return end
            if w.observed then
                DRE:AcceptObservedChallenge(w.observed)
            elseif not DRE.acceptedChallenge then
                DRE:StartChallengeFlow()
            end
        end)
        if accepted then
            button(footer, "Dismiss", 0.34, function()
                if DRE.acceptedChallenge ~= accepted then return end
                DRE.acceptedChallenge = nil
                DRE:ClearRecentRollsForPlayer(accepted.sender)
                DRE:RefreshDuel()
            end)
        else
            w.action:SetCallback("OnEnter", showChallengePreview)
            w.action:SetCallback("OnLeave", function(widget)
                if GameTooltip:IsOwned(widget.control) then GameTooltip:Hide() end
            end)
        end
    elseif phase == "inviting" then
        w.action = button(footer, "Cancel invitation", 1, function()
            if UI.duelWidgets == w then DRE:CancelCurrentGame() end
        end)
    elseif phase == "active" then
        local game = DRE.gameState
        if chooseRange then
            w.openingRange = numberField(pane, "Starting number", game.openingRangeText or game.initialRoll, 6, 1,
                function(value) game.openingRangeText = value end)
        end
        w.action = button(footer, "Roll", 0.69, function()
            if UI.duelWidgets ~= w or DRE.gameState ~= game or game.pendingRoll then return end
            if w.openingRange then
                local maximum = tonumber(w.openingRange:GetText())
                if not DRE:IsBoundedInteger(maximum, 2, DRE.MAX_ROLL) then
                    DRE:Print("Choose a starting number from 2 to 999,999.")
                    return
                end
                game.currentRoll = maximum
            end
            DRE:PerformRoll()
        end)
        button(footer, "Cancel duel", 0.31, function() DRE:CancelCurrentGame() end)
        local title = game.double and rules[game.mode] and (modes[game.mode] .. "  ·  Roll history") or "Roll history"
        label(pane, GameFontNormal):SetText(title)
        w.log = label(pane, GameFontHighlightSmall)
    elseif phase == "result" then
        w.payment = metric(pane, "SETTLEMENT", 1)
        w.payment:SetHeight(80)
        if review then
            local id = UI.duelResult.gameId
            button(footer, "Review payment", 0.5, function() DRE:ShowEditGameDialog(id, true) end)
        end
        if doubleStake then
            w.doubleTerms = label(pane, GameFontHighlightSmall)
            w.double = button(footer, "Double or Nothing", 0.5, function() offerDouble(UI.duelResult) end)
        end
        w.action = button(footer, "New duel", (review or doubleStake) and 0.5 or 1, newDuel)
    else
        w.action = button(footer, "Open group", 1, function() DRE:SelectMainSection("group") end)
    end
    w.action:SetPrimary(true)
    for _, control in ipairs(footer.children) do control:SetHeight(44) end
    footer:DoLayout()
    UI.duelWidgets = w
    return w
end

local function showSetup(w, tradeWager)
    local target = DRE:GetUnitPlayerName("target")
    local isPlayer = target and UnitIsPlayer("target")
    local validTarget = DRE:IsAccessibleValue(isPlayer) and isPlayer
    local accepted = DRE.acceptedChallenge
    local observed
    if not accepted and validTarget and (UI.duelMode or "classic") == "classic" then
        observed = DRE:FindRecentTargetRoll(target)
    end
    if observed and w.observed ~= observed then
        local delay = observed.timestamp + (DRE.recentRollTimeWindow or 60) + 1 - GetTime()
        C_Timer.After(math.max(0, delay), function()
            if UI.duelWidgets == w and w.observed == observed then DRE:RefreshDuel() end
        end)
    end
    w.observed = observed
    local practice = validTarget and DRE:IsSamePlayer(target, DRE:GetUnitPlayerName("player"))
    UI.tableHero:SetOpponent(accepted and accepted.sender or (validTarget and target or nil))
    UI.tableHero:SetRolls(accepted and "opponent" or nil, nil, observed and observed.roll)
    w.heading:SetText(accepted and "Challenge accepted" or (practice and "Practice duel") or (validTarget and "Ready to duel" or "Target a player"))
    local mode = tradeWager and "Wager from trade" or "Fixed wager"
    local variant = accepted and accepted.mode or UI.duelMode or "classic"
    local prefs = DRE.db.profile.challengeSystem
    w.rollOff:SetValue(prefs.classicWhisperRollOff ~= false)
    w.rollOff:SetDisabled(not prefs.sendWhisper or variant ~= "classic" or accepted ~= nil
        or DRE.pendingChallenge ~= nil or observed ~= nil or practice)
    w.tradeWagerToggle:SetValue(tradeWager == true)
    w.tradeWagerToggle:SetDisabled(accepted ~= nil or DRE.pendingChallenge ~= nil)
    if accepted and accepted.double then
        w.detail:SetText(DRE:DuelSeriesWagerText(accepted.wager))
    elseif observed then
        w.detail:SetText(string.format("%s rolled %d (1–%d)  ·  %s", observed.playerName, observed.roll, observed.maxRoll, mode))
    elseif accepted then
        local terms = tradeWager and mode or ("Wager " .. money(accepted.wager))
        w.detail:SetText(string.format("%s  ·  Roll 1–%d  ·  %s", accepted.sender, accepted.roll, terms))
    else
        w.detail:SetText(setupHints[variant] or mode)
    end
    w.action:SetText(observed and "Accept opening roll" or (accepted and "Waiting for roll" or "Challenge"))
    if not observed and not accepted and not practice and variant ~= "classic" then w.action:SetText("Invite to " .. modes[variant]) end
    w.action:SetDisabled(DRE.pendingChallenge ~= nil or accepted ~= nil or not validTarget)
    -- An accepted whisper fixes these inputs to the terms shown in its dialog.
    UI.rollEdit:SetDisabled(accepted ~= nil)
    for _, edit in ipairs({UI.goldEdit, UI.silverEdit, UI.copperEdit}) do edit:SetDisabled(accepted ~= nil) end
    if GameTooltip and GameTooltip:IsOwned(w.action.control) then
        GameTooltip:Hide()
        showChallengePreview(w.action)
    end
end

function DRE:RefreshDuel()
    local pane = UI.duelPane
    if not pane or self.disabled then return end
    local game, result = self.gameState, UI.duelResult
    local phase = (self:IsGroupRoundActive() or self:IsGroupGuest()) and "group" or (game and game.isActive and "active")
        or (self.outgoingChallenge and "inviting") or (result and "result") or "setup"
    local payment, review, paymentCaption, doubleStake
    if phase == "result" then
        payment, review, paymentCaption = payout(result)
        if result.result == "Lost" then doubleStake = rematchStake(result) end
    end
    local tradeWager = phase == "setup" and self:IsTradeWagerModeEnabled()
    local w = UI.duelWidgets
    local accepted = phase == "setup" and self.acceptedChallenge or nil
    local chooseRange = phase == "active" and game.awaitingOpeningRoll and game.playerTurn or false
    if accepted then tradeWager = accepted.trackTrade end
    if not w or w.phase ~= phase or w.review ~= review or w.tradeWager ~= tradeWager or w.accepted ~= accepted or w.doubleStake ~= doubleStake or w.chooseRange ~= chooseRange then
        w = createWidgets(pane, phase, review, tradeWager, accepted, doubleStake, chooseRange)
    end
    if phase == "setup" then
        showSetup(w, tradeWager)
    elseif phase == "inviting" then
        local invite = self.outgoingChallenge
        UI.tableHero:SetOpponent(invite.target)
        UI.tableHero:SetRolls(nil)
        w.heading:SetText(invite.double and "Double or Nothing" or "Waiting for acceptance")
        if invite.rollingOpener then w.heading:SetText("Waiting for your opening roll") end
        if invite.waitingForOpener then w.heading:SetText("Waiting for previous roll") end
        if invite.whispered then w.heading:SetText("Waiting for their /roll") end
        if invite.double then
            w.detail:SetText(self:DuelSeriesWagerText(invite.wager))
        else
            local range = invite.whispered and (invite.openingFace or 100) or invite.roll
            w.detail:SetText(string.format("Roll 1–%d  ·  %s", range, invite.trackTrade and "Wager from trade" or ("Wager  " .. money(invite.wager))))
            if invite.mode ~= "classic" then w.detail:SetText(modes[invite.mode] .. "  ·  " .. w.detail:GetText()) end
        end
    elseif phase == "active" then
        UI.tableHero:SetOpponent(game.target)
        local rolls = game.rollOff or game.duelRolls
        UI.tableHero:SetRolls(game.playerTurn and "player" or "opponent", rolls and rolls.player, rolls and rolls.opponent, game.rollOff ~= nil or game.mode == "highRoller")
        local practice = self:IsSamePlayer(game.target, self:GetUnitPlayerName("player"))
        local turn = game.playerTurn or practice
        local heading = turn and "Your turn" or "Their turn"
        if practice then heading = "Practice turn " .. (game.rollCount + 1) end
        if game.rollOff then
            w.heading:SetText("Opening roll-off")
            UI.tableHero.stage:SetText(string.format("Both roll  1–%d", game.currentRoll))
            UI.tableHero:SetNextRollOdds(nil)
        elseif game.awaitingOpeningRoll then
            w.heading:SetText(turn and "You go first" or "They go first")
            UI.tableHero.stage:SetText(turn and "Choose your starting number" or "Waiting for their opening roll")
            UI.tableHero:SetNextRollOdds(nil)
        else
            w.heading:SetText(game.pendingRoll and "Rolling…" or heading)
            UI.tableHero.stage:SetText(string.format("Next roll  1–%d", game.currentRoll))
            UI.tableHero:SetNextRollOdds(game.currentRoll)
        end
        UI.tableHero:SetDuelScore(game.mode, game.score)
        if game.double then
            w.detail:SetText(self:DuelSeriesWagerText(game.wager))
        else
            w.detail:SetText(game.trackWagerByTrade and "Wager from trade" or ("Wager  " .. money(game.wager)))
            if rules[game.mode] then w.detail:SetText(modes[game.mode] .. "  ·  " .. w.detail:GetText()) end
        end
        w.action:SetText(game.pendingRoll and "Rolling…" or (chooseRange and "Roll to start") or (turn and ("Roll 1–" .. game.currentRoll) or "Waiting for roll"))
        if w.openingRange then w.openingRange:SetDisabled(game.pendingRoll ~= nil) end
        w.action:SetDisabled(not turn or game.pendingRoll ~= nil)
        local entries = {}
        for i = #UI.rollHistory, 1, -1 do entries[#entries + 1] = UI.rollHistory[i] end
        w.log:SetText(table.concat(entries, "\n"))
    elseif phase == "result" then
        UI.tableHero:SetOpponent(result.playerName)
        UI.tableHero:SetRolls(nil, result.rolls.player, result.rolls.opponent)
        w.heading:SetText(result.result == "Won" and "You won" or "You lost")
        if result.result == "Won" then
            w.heading:SetTextColor(0.65, 0.93, 0.75)
        else
            w.heading:SetTextColor(1, 0.68, 0.62)
        end
        UI.tableHero:SetDuelScore(result.mode, result.score)
        if result.mode == "highRoller" then
            local score = result.score
            w.detail:SetText(score and string.format("High Roller  ·  %d–%d", score.player, score.opponent) or "High Roller")
        else
            w.detail:SetText(result.outcomeEdited and "" or ("Final roll " .. (result.lastFace or 1)))
        end
        if doubleStake then
            local paymentTerms = paidRematchTerms(result, doubleStake)
            w.doubleTerms:SetText(paymentTerms and (self:DuelSeriesWagerText(doubleStake) .. "  ·  " .. paymentTerms)
                or ("Double or Nothing: win to break even, lose to reach " .. money(2 * doubleStake) .. " total."))
        end
        w.payment:SetText(payment)
        w.payment:SetLabel(paymentCaption or "SETTLEMENT")
    else
        UI.tableHero:SetOpponent(nil)
        w.heading:SetText(self:IsGroupGuest() and ("Table hosted by " .. self.sharedTable.host) or "Group round in progress")
        w.detail:SetText("Return to the group to continue.")
    end
    pane:DoLayout()
end

function DRE:CreateDuelSection(container)
    restorePending()
    local pane = AceGUI:Create("ScrollFrame")
    pane:SetLayout("Flow")
    pane:SetFullWidth(true)
    pane:SetFullHeight(true)
    container:AddChild(pane)
    UI.duelPane = pane
    self:RefreshDuel()
end
