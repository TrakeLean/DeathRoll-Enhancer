"""Double or Nothing eligibility for Classic duels started by a fallback whisper."""
import unittest

import test_duel_ui


class ManualOpponentRematchTests(unittest.TestCase):
    def setUp(self):
        client = test_duel_ui.ForeverDuelTests()
        client.setUp()
        self.check = client.check

    def test_fixed_wager_fallback_loss_has_no_rematch(self):
        self.check("""
            DRE.db.profile.challengeSystem.sendWhisper = true
            DRE:SetTradeWagerModeEnabled(false)
            DRE.UI.goldEdit:SetText('5')
            action()
            fallbackTimer()()
            roll('Alice Jones', 20, 100)
            roll('Me Smith', 40, 100)
            assert(DRE.gameState.manualOpponent and DRE.gameState.awaitingOpeningRoll)
            roll('Me Smith', 1, 100)
            local result = DRE.UI.duelResult
            local _, _, record = DRE:FindGameRecordById(result.gameId)
            assert(result.manualOpponent and record.manualOpponent)
            assert(result.result == 'Lost' and record.goldAmount == 50000)
            assert(not widgets().double and widgets().action:GetText() == 'New duel')
        """)

    def test_payment_restores_fallback_origin_before_and_after_opening_duel(self):
        for open_first in (True, False):
            with self.subTest(open_first=open_first):
                self.check("""
                    local terms = {mode = 'classic', manualOpponent = true}
                    assert(DRE:StartActualGame('Alice Jones', 100, 0, 100, true, terms))
                    roll('Me Smith', 1, 100)
                    assert(DRE.UI.duelResult.manualOpponent)
                    DRE:SelectMainSection('history')
                    DRE.UI.duelRestored, DRE.UI.duelResult, DRE.UI.lastDuelResult = nil, nil, nil
                """)
                if open_first:
                    self.check("""
                        DRE:ShowMainWindow('deathroll')
                        assert(DRE.UI.duelResult.manualOpponent and payment() == 'Awaiting payment')
                    """)
                self.check("""
                    mine = 50000
                    fire('TRADE_SHOW')
                    fire('TRADE_ACCEPT_UPDATE', 1, 1)
                    success()
                    DRE:ShowMainWindow('deathroll')
                    local result = DRE.UI.duelResult
                    local _, _, record = DRE:FindGameRecordById(result.gameId)
                    assert(result.manualOpponent and record.manualOpponent and record.goldAmount == 50000)
                    assert(result.paid == 50000 and payment() == 'Paid 5g to Alice Jones')
                    assert(not widgets().double and #DRE.db.profile.pendingTradeWagers == 0)
                    action()
                """)

    def test_direct_whisper_winner_rejects_matching_double_offer(self):
        self.check("""
            DRE.db.profile.challengeSystem.sendWhisper = true
            DRE.db.profile.challengeSystem.classicWhisperRollOff = false
            DRE:SetTradeWagerModeEnabled(false)
            DRE.UI.goldEdit:SetText('5')
            action()
            fallbackTimer()()
            roll('Me Smith', 40, 100)
            roll('Alice Jones', 1, 40)
            local result = DRE.UI.duelResult
            local _, _, record = DRE:FindGameRecordById(result.gameId)
            assert(result.manualOpponent and record.manualOpponent and result.result == 'Won')
            action()
            receiveOffer(50000, 'fixed:classic:double:' .. result.matchId)
            assert(not DRE.pendingChallenge and not DRE.activeDialog)
        """)

    def test_delayed_addon_acceptance_after_whisper_keeps_rematch(self):
        self.check("""
            DRE.db.profile.challengeSystem.sendWhisper = true
            DRE:SetTradeWagerModeEnabled(false)
            DRE.UI.goldEdit:SetText('5')
            action()
            local invite = DRE.outgoingChallenge
            fallbackTimer()()
            assert(invite.whispered)
            fire('CHAT_MSG_ADDON', 'DREInvite2', invite.id .. ':Alice Jones:DEATHROLL_ACCEPT',
                'WHISPER', 'Alice Jones')
            assert(DRE.gameState and not DRE.gameState.manualOpponent)
            roll('Me Smith', 1, 100)
            local result = DRE.UI.duelResult
            assert(not result.manualOpponent and result.matchId == invite.id and widgets().double)
            click(widgets().double)
            assert(DRE.outgoingChallenge.double == invite.id)
        """)

    def test_payment_for_older_unmarked_history_keeps_rematch(self):
        self.check("""
            local at, id = DRE:AddGameToHistory('Alice Jones', 'Lost', 0, 100)
            DRE.db.profile.pendingTradeWagers = {{
                gameId = id, ownerGUID = DRE:GetTradeOwnerGUID(), recordedAt = at,
                result = 'Lost', playerName = 'Alice Jones',
            }}
            DRE:SelectMainSection('history')
            DRE.UI.duelRestored = nil
            mine = 50000
            fire('TRADE_SHOW')
            fire('TRADE_ACCEPT_UPDATE', 1, 1)
            success()
            DRE:ShowMainWindow('deathroll')
            assert(DRE.UI.duelResult.gameId == id and widgets().doubleStake == 50000)
            click(widgets().double)
            assert(DRE.outgoingChallenge.double == 'manual')
        """)
