"""Replay a paid duel and its Double or Nothing offers on both clients."""
import unittest

import test_duel_ui


class RematchPaymentTests(unittest.TestCase):
    def setUp(self):
        self.challenger = test_duel_ui.ForeverDuelTests()
        self.opponent = test_duel_ui.ForeverDuelTests()
        self.clients = (self.challenger, self.opponent)
        for client in self.clients:
            client.setUp()
        self.opponent.check("""
            units.player, units.target = units.target, units.player
            units.NPC = units.target
        """)

    def deliver(self, sender, receiver):
        packet = sender.lua.eval("table.remove(addonPackets, 1)")
        self.assertIsNotNone(packet)
        receiver.lua.globals().fire("CHAT_MSG_ADDON", packet[1], packet[2], packet[3],
                                    sender.lua.eval("DRE:GetUnitPlayerName('player')"))
        test_duel_ui.relay_opening(sender, receiver)

    def accept(self):
        self.opponent.check("click(DRE.dialogWindow.acceptButton)")
        self.deliver(self.opponent, self.challenger)

    def play(self, challenger_wins):
        for client in self.clients:
            client.check(f"roll('Me Smith', {20 if challenger_wins else 7}, 100)")
        test_duel_ui.relay_opening(*self.clients)
        if challenger_wins:
            for client in self.clients:
                client.check("roll('Alice Jones', 7, 20)")

    def first_loss(self, fixed):
        if fixed:
            self.challenger.check("DRE:SetTradeWagerModeEnabled(false); DRE.UI.goldEdit:SetText('5')")
        self.challenger.check("""
            widgets().mode:SetValue('cursed7')
            widgets().mode.callbacks.OnValueChanged(widgets().mode, nil, 'cursed7')
            action()
        """)
        self.deliver(self.challenger, self.opponent)
        self.accept()
        self.play(False)

    def paid_loss(self, fixed=False):
        self.first_loss(fixed)
        self.trade(50000)
        if not fixed:
            self.assert_payments("Paid 5g to Alice Jones", "Received 5g from Me Smith")

    def trade(self, amount, refund=False):
        for client, payer in zip(self.clients, (not refund, refund)):
            client.check(f"""
                mine, theirs = {amount if payer else 0}, {0 if payer else amount}
                fire('TRADE_SHOW')
                fire('TRADE_ACCEPT_UPDATE', 1, 1)
                success()
                success()
            """)

    def offer(self):
        self.challenger.check("click(widgets().double)")
        self.deliver(self.challenger, self.opponent)

    def assert_payments(self, challenger_text, opponent_text):
        for client, expected in zip(self.clients, (challenger_text, opponent_text)):
            self.assertEqual(client.lua.eval("payment()"), expected)

    def test_comeback_refunds_confirmed_payment(self):
        self.paid_loss()
        self.offer()
        self.accept()
        self.play(True)
        self.assert_payments("Series even  ·  0g\nAlice Jones owes you 5g",
                             "Series even  ·  0g\nYou owe Me Smith 5g")
        for client in self.clients:
            client.check("""
                local gold = DRE.db.profile.goldTracking
                assert(gold.totalWon == 50000 and gold.totalLost == 50000)
                assert(not widgets().double and #DRE.db.profile.pendingTradeWagers == 0)
            """)

    def test_confirmed_fixed_wager_also_counts_toward_refund(self):
        self.paid_loss(fixed=True)
        self.offer()
        self.accept()
        self.play(True)
        self.assert_payments("Series even  ·  0g\nAlice Jones owes you 5g",
                             "Series even  ·  0g\nYou owe Me Smith 5g")

    def test_unpaid_fixed_comeback_closes_payout_without_a_trade(self):
        self.first_loss(fixed=True)
        self.offer()
        self.accept()
        self.play(True)
        self.assert_payments("Series even  ·  0g", "Series even  ·  0g")
        for client in self.clients:
            client.check("assert(not next(DRE.db.profile.fixedPayouts))")

    def test_repeated_offers_carry_one_receipt_and_keep_nominal_wagers(self):
        self.paid_loss()
        self.offer()
        self.opponent.check("click(DRE.dialogWindow.cancelButton)")
        self.deliver(self.opponent, self.challenger)
        self.assert_payments("Paid 5g to Alice Jones", "Received 5g from Me Smith")
        for total, due in ((10, 5), (20, 15)):
            self.offer()
            self.assertIn(f"If 5g is all that was paid, collect {due}g if you win or pay 5g if you lose.",
                          self.opponent.lua.eval("DRE.dialogWindow.message:GetText()"))
            self.accept()
            self.play(False)
            self.assert_payments(f"Series loss  {total}g\nYou owe Alice Jones {due}g",
                                 f"Series win  {total}g\nMe Smith owes you {due}g")
        self.assertIn("If 5g is all that was paid, collect 5g if you win or pay 35g if you lose.",
                      self.challenger.lua.eval("widgets().doubleTerms:GetText()"))
        self.offer()
        self.accept()
        self.play(True)
        self.assert_payments("Series even  ·  0g\nAlice Jones owes you 5g",
                             "Series even  ·  0g\nYou owe Me Smith 5g")
        for client in self.clients:
            client.check("""
                local gold = DRE.db.profile.goldTracking
                assert(gold.totalWon == 200000 and gold.totalLost == 200000)
                assert(not widgets().double and #DRE.db.profile.pendingTradeWagers == 0)
            """)

    def test_extra_payment_before_next_offer_and_completed_refund(self):
        self.paid_loss()
        self.offer()
        self.accept()
        self.play(False)
        self.trade(50000)
        self.assert_payments("Series loss  10g\nSettled in full", "Series win  10g\nSettled in full")
        self.offer()
        self.assertIn("If 10g is all that was paid, collect 10g if you win or pay 10g if you lose.",
                      self.opponent.lua.eval("DRE.dialogWindow.message:GetText()"))
        self.accept()
        self.play(True)
        self.assert_payments("Series even  ·  0g\nAlice Jones owes you 10g",
                             "Series even  ·  0g\nYou owe Me Smith 10g")
        self.trade(100000, refund=True)
        self.assert_payments("Series even  ·  0g\nSettled in full", "Series even  ·  0g\nSettled in full")
        for client in self.clients:
            client.check("""
                local gold = DRE.db.profile.goldTracking
                assert(gold.totalWon == 100000 and gold.totalLost == 100000)
                assert(#DRE.db.profile.pendingTradeWagers == 0)
            """)

    def test_only_an_attributable_completed_trade_updates_a_series(self):
        self.paid_loss()
        self.offer()
        self.accept()
        self.play(False)
        self.trade(20000)  # A different amount could be for another purpose.
        self.trade(50000, refund=True)
        for client in self.clients:
            client.check("""
                fire('TRADE_SHOW')
                mine, theirs = 50000, 50000
                fire('TRADE_MONEY_CHANGED')
                success()
            """)
        self.challenger.check("""
            -- An older unpaid duel makes the same-direction payment ambiguous.
            local at, id = DRE:AddGameToHistory('Alice Jones', 'Lost', 0, 100)
            table.insert(DRE.db.profile.pendingTradeWagers, {ownerGUID = DRE:GetTradeOwnerGUID(),
                gameId = id, playerName = 'Alice Jones', recordedAt = at, result = 'Lost'})
            mine, theirs = 50000, 0
            fire('TRADE_SHOW'); success()
            local _, _, record = DRE:FindGameRecordById(id)
            assert(record.goldAmount == 0 and #DRE.db.profile.pendingTradeWagers == 1)
            local otherAt, otherId = DRE:AddGameToHistory('Beth Dawn', 'Lost', 0, 100)
            table.insert(DRE.db.profile.pendingTradeWagers, {ownerGUID = DRE:GetTradeOwnerGUID(),
                gameId = otherId, playerName = 'Beth Dawn', recordedAt = otherAt, result = 'Lost'})
            units.NPC = {'Beth', 'Dawn'}
            fire('TRADE_SHOW'); success()
            local _, _, other = DRE:FindGameRecordById(otherId)
            assert(other.goldAmount == 50000 and #DRE.db.profile.pendingTradeWagers == 1)
        """)
        self.opponent.check("""
            DRE:ProtectGroupTradeWagers({'Me Smith', 'Alice Jones'})
            mine, theirs = 0, 50000
            fire('TRADE_SHOW'); success()
        """)
        self.assert_payments("Series loss  10g\nYou owe Alice Jones 5g",
                             "Series win  10g\nMe Smith owes you 5g")
        for client in self.clients:
            client.check("""
                local caption
                for _, text in ipairs(fontStrings) do
                    if text.parent == widgets().payment.frame and text:GetText() == 'Balance if 5g is all that was paid' then
                        caption = text
                    end
                end
                assert(caption)
            """)

    def test_payment_after_acceptance_is_carried_into_the_active_rematch(self):
        self.paid_loss()
        self.offer()
        self.accept()
        self.play(False)
        self.offer()
        self.accept()
        self.trade(50000)
        self.play(True)
        self.assert_payments("Series even  ·  0g\nAlice Jones owes you 10g",
                             "Series even  ·  0g\nYou owe Me Smith 10g")

    def test_trade_opened_before_result_cannot_settle_the_new_balance(self):
        self.paid_loss()
        self.offer()
        self.accept()
        for client in self.clients:
            client.check("fire('TRADE_SHOW')")
        self.play(False)
        for client in self.clients:
            client.check("success()")
        self.assert_payments("Series loss  10g\nYou owe Alice Jones 5g",
                             "Series win  10g\nMe Smith owes you 5g")

    def test_editing_rematch_wager_replaces_series_with_edited_fixed_payout(self):
        self.paid_loss()
        self.offer()
        self.accept()
        self.play(False)
        for client in self.clients:
            client.check("""
                local result = DRE.UI.lastDuelResult
                assert(DRE:EditGameRecordById(result.gameId, result.result, 70000, 100))
                assert(not result.double and not DRE.db.profile.fixedPayouts[result.gameId].series)
            """)
        self.trade(70000)
        for client in self.clients:
            client.check("assert(not next(DRE.db.profile.fixedPayouts))")
