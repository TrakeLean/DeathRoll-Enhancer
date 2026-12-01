"""Fixed payouts and trade-tracked duels share one five-minute payment window."""
import unittest

from test_addon import runtime


class FixedWagerConflictTests(unittest.TestCase):
    def setUp(self):
        self.lua = runtime("""
            GetAddOnMetadata = function(_, key)
                if key == 'X-DRE-DuelUI' then return '1' end
            end
        """)
        self.lua.execute("""
            GetPlayerTradeMoney = function() return mine end
            GetTargetTradeMoney = function() return theirs end
            function finish(opponent, outcome, wager, track)
                assert(DRE:StartActualGame(opponent, 100, wager, nil, track))
                if outcome == 'Won' then
                    DRE:HandleGameRoll('Me', 50, 100)
                    DRE:HandleGameRoll(opponent, 1, 50)
                else
                    DRE:HandleGameRoll('Me', 1, 100)
                end
                assert(not DRE.gameState)
                return DRE.db.profile.history[opponent].recentGames[1]
            end
            function pay(name, realm, outcome, amount)
                units.NPC = {name, realm}
                mine = outcome == 'Lost' and amount or 0
                theirs = outcome == 'Won' and amount or 0
                DRE:TRADE_SHOW()
                DRE:TRADE_ACCEPT_UPDATE('TRADE_ACCEPT_UPDATE', 1, 1)
                DRE:TRADE_CLOSED()
                DRE:UI_INFO_MESSAGE('UI_INFO_MESSAGE', 123, ERR_TRADE_COMPLETE)
            end
            function settleFixed(id)
                DRE:ShowEditGameDialog(id)
                local function find(widget)
                    if widget:GetText() == 'Mark fixed payout settled' then return widget end
                    for _, child in ipairs(widget.children) do
                        local found = find(child)
                        if found then return found end
                    end
                end
                local button = assert(find(DRE.editGameFrame))
                button:Fire('OnClick')
            end
        """)

    def test_fixed_payout_counted_once_with_manual_assignment_after_reload(self):
        self.lua.execute("""
            for _, outcome in ipairs({'Won', 'Lost'}) do
                local old = finish('Alice', outcome, 0, true)
                local fixed = finish('Alice', outcome, 50000, false)
                assert(DRE.UI.duelResult.gameId == fixed.id and not DRE.UI.duelResult.tracked)
                local totals = DRE.db.profile.goldTracking
                local total = outcome == 'Won' and 'totalWon' or 'totalLost'
                -- The result and trade snapshots disappear on reload, leaving the saved queue.
                DRE:ShowMainWindow('history')
                DRE.UI.duelRestored, DRE.UI.lastDuelResult, DRE.UI.duelResult = nil, nil, nil
                DRE.tradeTracking = nil
                DRE:ShowMainWindow('deathroll')
                assert(DRE.UI.duelResult.gameId == old.id)
                assert(DRE.UI.duelWidgets.payment:GetText() == 'Review payment')
                local message
                function DRE:Print(text) message = text end
                pay('Alice', 'LocalRealm', outcome, 50000)
                assert(message:find('fixed wager', 1, true) and message:find('/dr edit', 1, true))
                local pending = DRE.db.profile.pendingTradeWagers
                assert(#pending == 1 and pending[1].gameId == old.id)
                assert(fixed.goldAmount == 50000 and old.goldAmount == 0 and totals[total] == 50000)
                assert(DRE:EditGameRecordById(old.id, outcome, 70000, 100))
                assert(#pending == 0 and old.goldAmount == 70000 and totals[total] == 120000)
                settleFixed(fixed.id)
                local nextGame = finish('Alice', outcome, 0, true)
                DRE:UI_INFO_MESSAGE('UI_INFO_MESSAGE', 123, ERR_TRADE_COMPLETE)
                assert(nextGame.goldAmount == 0 and #pending == 1)
                pay('Alice', 'LocalRealm', outcome, 30000)
                assert(nextGame.goldAmount == 30000 and #pending == 0)
            end
        """)

    def test_opposite_direction_other_realm_and_other_character_can_still_settle(self):
        self.lua.execute("""
            local owner = playerGUID
            playerGUID = 'Player-alt'
            local alt = finish('Alice', 'Won', 0, true)
            playerGUID = owner
            local win = finish('Alice', 'Won', 0, true)
            local loss = finish('Alice', 'Lost', 0, true)
            local remote = finish('Alice-Elsewhere', 'Won', 0, true)
            finish('Alice', 'Won', 50000, false)
            pay('Alice', 'LocalRealm', 'Lost', 50000)
            pay('Alice', 'Elsewhere', 'Won', 50000)
            playerGUID = 'Player-alt'
            pay('Alice', 'LocalRealm', 'Won', 50000)
            assert(loss.goldAmount == 50000 and remote.goldAmount == 50000 and alt.goldAmount == 50000)
            playerGUID = owner
            pay('Alice', 'LocalRealm', 'Won', 50000)
            assert(win.goldAmount == 0 and #DRE.db.profile.pendingTradeWagers == 1)
        """)

    def test_zero_fixed_wager_leaves_older_payment_eligible(self):
        self.lua.execute("""
            local old = finish('Alice', 'Won', 0, true)
            local free = finish('Alice', 'Won', 0, false)
            pay('Alice', 'LocalRealm', 'Won', 50000)
            assert(old.goldAmount == 50000 and free.goldAmount == 0)
            assert(#DRE.db.profile.pendingTradeWagers == 0)
        """)

    def test_outcome_edits_retain_each_conflicting_direction(self):
        self.lua.execute("""
            local old = finish('Alice', 'Won', 0, true)
            finish('Alice', 'Won', 50000, false)
            finish('Alice', 'Lost', 20000, false)
            for _, outcome in ipairs({'Lost', 'Won'}) do
                assert(DRE:EditGameRecordById(old.id, outcome, 0, 100))
                pay('Alice', 'LocalRealm', outcome, 50000)
                assert(old.goldAmount == 0 and #DRE.db.profile.pendingTradeWagers == 1)
            end
        """)

    def test_fixed_first_ambiguous_after_reload_until_explicit_confirmation(self):
        self.lua.execute("""
            for _, outcome in ipairs({'Won', 'Lost'}) do
                local fixed = finish('Alice', outcome, 50000, false)
                local tracked = finish('Alice', outcome, 0, true)
                DRE:ShowMainWindow('history')
                DRE.UI.duelRestored, DRE.UI.lastDuelResult, DRE.UI.duelResult = nil, nil, nil
                DRE.tradeTracking = nil
                DRE:ShowMainWindow('deathroll')
                pay('Alice', 'LocalRealm', outcome, 50000)
                assert(tracked.goldAmount == 0 and fixed.goldAmount == 50000)
                assert(DRE.UI.duelWidgets.payment:GetText() == 'Review payment')
                for _, button in ipairs(DRE.UI.tableFooter.children) do
                    if button:GetText() == 'Review payment' then button:Fire('OnClick') end
                end
                assert(DRE.editGameFrame)
                local function picker(widget)
                    if widget.list and widget.list.game_01 and widget.list.game_02 then return widget end
                    for _, child in ipairs(widget.children) do
                        local found = picker(child)
                        if found then return found end
                    end
                end
                assert(picker(DRE.editGameFrame), 'review must include the tracked and fixed rows')
                assert(DRE:EditGameRecordById(fixed.id, outcome, 50000, 100))
                assert(DRE.db.profile.fixedPayouts[fixed.id], 'saving the same amount is not confirmation')
                settleFixed(fixed.id)
                assert(DRE.UI.duelWidgets.payment:GetText() == 'Awaiting payment')
                DRE:UI_INFO_MESSAGE('UI_INFO_MESSAGE', 123, ERR_TRADE_COMPLETE)
                assert(tracked.goldAmount == 0)
                pay('Alice', 'LocalRealm', outcome, 70000)
                assert(tracked.goldAmount == 70000 and #DRE.db.profile.pendingTradeWagers == 0)
            end
        """)

    def test_fixed_only_exact_trade_confirms_real_wager_before_later_tracked_duel(self):
        self.lua.execute("""
            local fixed = finish('Alice', 'Won', 50000, false)
            local guards = DRE.db.profile.fixedPayouts
            local owner = playerGUID
            playerGUID = 'Player-alt'
            pay('Alice', 'LocalRealm', 'Won', 50000)
            playerGUID = owner
            pay('Alice', 'Elsewhere', 'Won', 50000)
            pay('Alice', 'LocalRealm', 'Lost', 50000)
            pay('Alice', 'LocalRealm', 'Won', 10000)
            assert(guards[fixed.id] and #DRE.db.profile.pendingTradeWagers == 0)
            pay('Alice', 'LocalRealm', 'Won', 50000)
            assert(not next(guards) and fixed.goldAmount == 50000 and DRE.db.profile.goldTracking.totalWon == 50000)
            local tracked = finish('Alice', 'Won', 0, true)
            pay('Alice', 'LocalRealm', 'Won', 30000)
            assert(tracked.goldAmount == 30000 and DRE.db.profile.goldTracking.totalWon == 80000)
        """)

    def test_fixed_guard_expires_before_younger_tracked_duel(self):
        self.lua.execute("""
            local fixed = finish('Alice', 'Lost', 50000, false)
            now = now + 290
            local tracked = finish('Alice', 'Lost', 0, true)
            DRE:ShowMainWindow('deathroll')
            assert(DRE.UI.duelWidgets.payment:GetText() == 'Review payment')
            now = now + 11
            for _, timer in ipairs(timers) do
                if timer.delay == 11 then timer.callback() end
            end
            assert(DRE.UI.duelWidgets.payment:GetText() == 'Awaiting payment')
            pay('Alice', 'LocalRealm', 'Lost', 50000)
            assert(tracked.goldAmount == 50000 and fixed.goldAmount == 50000)
            assert(not next(DRE.db.profile.fixedPayouts) and #DRE.db.profile.pendingTradeWagers == 0)
        """)

    def test_two_identical_fixed_payouts_require_selection_by_id(self):
        self.lua.execute("""
            local first = finish('Alice', 'Won', 50000, false)
            local second = finish('Alice', 'Won', 50000, false)
            pay('Alice', 'LocalRealm', 'Won', 50000)
            settleFixed(second.id)
            local tracked = finish('Alice', 'Won', 0, true)
            pay('Alice', 'LocalRealm', 'Won', 50000)
            assert(tracked.goldAmount == 0 and DRE.db.profile.fixedPayouts[first.id])
            assert(not DRE.db.profile.fixedPayouts[second.id])
            settleFixed(first.id)
            pay('Alice', 'LocalRealm', 'Won', 70000)
            assert(tracked.goldAmount == 70000 and DRE.db.profile.goldTracking.totalWon == 170000)
        """)

    def test_distinct_fixed_only_payments_match_the_exact_stakes(self):
        self.lua.execute("""
            local first = finish('Alice', 'Won', 50000, false)
            local second = finish('Alice', 'Won', 80000, false)
            pay('Alice', 'LocalRealm', 'Won', 80000)
            local guards = DRE.db.profile.fixedPayouts
            assert(guards[first.id] and not guards[second.id])
            pay('Alice', 'LocalRealm', 'Won', 50000)
            assert(not next(guards))
            local tracked = finish('Alice', 'Won', 0, true)
            pay('Alice', 'LocalRealm', 'Won', 30000)
            assert(tracked.goldAmount == 30000 and DRE.db.profile.goldTracking.totalWon == 160000)
        """)

    def test_earlier_fixed_wager_only_blocks_matching_owner_opponent_and_direction(self):
        self.lua.execute("""
            finish('Alice', 'Won', 50000, false)
            local matching = finish('Alice', 'Won', 0, true)
            local outgoing = finish('Alice', 'Lost', 0, true)
            local remote = finish('Alice-Elsewhere', 'Won', 0, true)
            pay('Alice', 'LocalRealm', 'Lost', 50000)
            pay('Alice', 'Elsewhere', 'Won', 50000)
            local owner = playerGUID
            playerGUID = 'Player-alt'
            local alt = finish('Alice', 'Won', 0, true)
            pay('Alice', 'LocalRealm', 'Won', 50000)
            playerGUID = owner
            pay('Alice', 'LocalRealm', 'Won', 50000)
            assert(matching.goldAmount == 0 and #DRE.db.profile.pendingTradeWagers == 1)
            assert(outgoing.goldAmount == 50000 and remote.goldAmount == 50000 and alt.goldAmount == 50000)
        """)
