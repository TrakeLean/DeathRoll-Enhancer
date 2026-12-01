"""Deliver simultaneous addon whispers between two isolated Forever clients."""
import unittest
import zipfile
from functools import partial
from unittest.mock import patch

import test_duel_ui as duel


class CrossedInviteTests(unittest.TestCase):
    def clients(self, equal_ids=False):
        clients = []
        for index, (player, target) in enumerate((("Alice", "Zora"), ("Zora", "Alice"))):
            client = duel.ForeverDuelTests()
            client.setUp()
            client.lua.execute("""
                local who, other, nonce = ...
                units.player, units.target = {who, 'Jones'}, {other, 'Jones'}
                DRE.db.profile.challengeSystem.sendWhisper = true
                local random = math.random
                math.random = function(lo, hi)
                    if hi == 0xffffff then return nonce end
                    return random(lo, hi)
                end
            """, player, target, 1 if equal_ids else index + 1)
            clients.append(client)
        return clients

    def send_offers(self, alice, zora, classic=False):
        alice.check("""
            assert(DRE:InviteToDuel(DRE:GetUnitPlayerName('target'), 777, 20000, false,
                {mode = '%s'}))
        """ % ("classic" if classic else "cursed7"))
        zora.check("assert(DRE:InviteToDuel(DRE:GetUnitPlayerName('target'), 300, 0, true))")

    def deliver(self, source, dest, index):
        packet = source.lua.eval(f'assert(addonPackets[{index}])')
        sender = source.lua.eval("DRE:GetUnitPlayerName('player')")
        dest.lua.globals().fire('CHAT_MSG_ADDON', packet[1], packet[2], packet[3], sender)
        return packet[2]

    def test_different_terms_both_orders_and_duplicate_packets(self):
        for winner_first in (True, False):
            with self.subTest(winner_first=winner_first):
                alice, zora = self.clients()
                self.send_offers(alice, zora)
                ordered = ((alice, zora), (zora, alice))
                for source, dest in (ordered if winner_first else reversed(ordered)):
                    self.deliver(source, dest, 1)
                    self.deliver(source, dest, 1)
                alice.check("assert(DRE.outgoingChallenge and not DRE.activeDialog and not DRE.gameState)")
                zora.check("""
                    local data = DRE.activeDialog.data
                    assert(data == DRE.pendingChallenge and not DRE.outgoingChallenge)
                    assert(data.roll == 777 and data.wager == 20000 and not data.trackTrade and data.mode == 'cursed7')
                    local text = DRE.dialogWindow.message:GetText()
                    assert(text:find('777') and text:find('Fixed wager 2g') and text:find('Cursed 7'))
                    fallbackTimer()()
                    roll('Alice Jones', 56, 100)
                    assert(not DRE.gameState and not DRE.acceptedChallenge and #sent == 0)
                    click(DRE.dialogWindow.acceptButton)
                """)
                accept_index = zora.lua.eval('#addonPackets')
                for _ in range(2):
                    self.assertTrue(self.deliver(zora, alice, accept_index).endswith(':DEATHROLL_ACCEPT_OPEN'))
                duel.relay_opening(alice, zora)
                alice.check("""
                    assert(DRE.gameState.initialRoll == 777 and DRE.gameState.mode == 'cursed7')
                    assert(DRE.gameState.wager == 20000 and not DRE.gameState.trackWagerByTrade)
                """)
                zora.check("assert(DRE.acceptedChallenge and not DRE.activeDialog)")

    def test_withdrawals_and_stale_receipt_cannot_revive_either_offer(self):
        alice, zora = self.clients()
        self.send_offers(alice, zora, classic=True)
        alice.check("fallbackTimer()(); assert(DRE.outgoingChallenge.whispered)")
        self.deliver(alice, zora, 1)
        self.deliver(zora, alice, 2)  # receipt after the fallback has already fired
        alice.check("""
            assert(DRE.outgoingChallenge.whispered and DRE.outgoingChallenge.received)
            DRE:WithdrawDuelInvite()
        """)
        self.assertTrue(self.deliver(zora, alice, 3).endswith(':DEATHROLL_WITHDRAW'))
        self.assertTrue(self.deliver(alice, zora, 2).endswith(':DEATHROLL_WITHDRAW'))
        self.deliver(zora, alice, 1)  # losing offer arrived after its withdrawal
        self.deliver(alice, zora, 1)
        self.deliver(zora, alice, 2)
        for client in (alice, zora):
            client.check("assert(not DRE.activeDialog and not DRE:HasActiveGame() and not DRE.pendingChallenge)")

    def test_trade_offer_can_win_and_decline_is_final(self):
        alice, zora = self.clients()
        alice.check("assert(DRE:InviteToDuel('Zora Jones', 300, 0, true))")
        zora.check("assert(DRE:InviteToDuel('Alice Jones', 700, 10000, false))")
        self.deliver(zora, alice, 1)
        self.deliver(alice, zora, 1)
        zora.check("""
            local text = DRE.dialogWindow.message:GetText()
            assert(text:find('Classic') and text:find('300') and text:find('final gold trade'))
            click(DRE.dialogWindow.cancelButton)
        """)
        self.assertTrue(self.deliver(zora, alice, zora.lua.eval('#addonPackets')).endswith(':DEATHROLL_DECLINE'))
        self.deliver(zora, alice, 1)
        self.deliver(alice, zora, 1)
        for client in (alice, zora):
            client.check("assert(not DRE.activeDialog and not DRE:HasActiveGame() and not DRE.acceptedChallenge)")

    def test_id_collision_uses_realm_qualified_names(self):
        alice, zora = self.clients(equal_ids=True)
        for client, realm, other in ((alice, 'RealmA', 'RealmB'), (zora, 'RealmB', 'RealmA')):
            client.lua.execute("""
                local realm, other = ...
                regionalNames = false
                GetNormalizedRealmName = function() return realm end
                units.player, units.target = {'Alex', realm}, {'Alex', other}
                UnitFullName = function(unit) return unpack(units[unit]) end
            """, realm, other)
        self.send_offers(alice, zora)
        for source, dest, realm in ((alice, zora, 'RealmA'), (zora, alice, 'RealmB')):
            packet = source.lua.eval('addonPackets[1][2]')
            dest.lua.globals().fire('CHAT_MSG_ADDON', 'DREInvite2', packet, 'WHISPER', 'Alex-' + realm)
        self.assertEqual(alice.lua.eval('DRE.outgoingChallenge.id'), zora.lua.eval('DRE.pendingChallenge.inviteId'))
        alice.check("assert(not DRE.activeDialog)")
        zora.check("assert(DRE.activeDialog and not DRE.outgoingChallenge)")

    def test_asymmetric_preferences_choose_the_eligible_offer(self):
        for preference in ('enabled = false', 'minRollThreshold = 1000'):
            for alternative_first in (True, False):
                with self.subTest(preference=preference, alternative_first=alternative_first):
                    alice, zora = self.clients()
                    self.send_offers(alice, zora, classic=True)
                    zora.check('DRE.db.profile.challengeSystem.' + preference)
                    if alternative_first:
                        self.deliver(zora, alice, 1)
                    self.deliver(alice, zora, 1)
                    zora.check("assert(DRE.outgoingChallenge and not DRE.pendingChallenge and not DRE.activeDialog)")
                    self.deliver(zora, alice, 2)
                    self.assertTrue(self.deliver(zora, alice, 3).endswith(':DEATHROLL_UNAVAILABLE'))
                    if not alternative_first:
                        self.deliver(zora, alice, 1)
                    alice.check("""
                        fallbackTimer()()
                        assert(DRE.activeDialog and DRE.pendingChallenge.roll == 300 and DRE.pendingChallenge.trackTrade)
                        assert(not DRE.outgoingChallenge and not DRE.gameState and #sent == 0)
                    """)

    def test_late_receipt_preserves_the_advertised_manual_roll(self):
        alice, zora = self.clients()
        self.send_offers(alice, zora, classic=True)
        alice.check("fallbackTimer()(); assert(DRE.outgoingChallenge.whispered)")
        self.deliver(alice, zora, 1)
        self.deliver(zora, alice, 2)
        alice.check("roll('Zora Jones', 51, 100); assert(DRE.gameState.rollOff.opponent == 51)")

    def test_unmarked_classic_offer_always_wins(self):
        for terms in ('fixed', 'trade', 'fixed:classic', 'trade:classic'):
            with self.subTest(terms=terms):
                alice, _ = self.clients()
                alice.check("assert(DRE:InviteToDuel('Zora Jones', 900, 50000, false))")
                alice.lua.execute("""
                    local message = string.rep('f', 22) .. ':Zora Jones:DEATHROLL_CHALLENGE:400:0:' .. ...
                    fire('CHAT_MSG_ADDON', 'DREInvite2', message, 'WHISPER', 'Zora Jones')
                    assert(not DRE.outgoingChallenge and DRE.pendingChallenge.roll == 400)
                    assert(DRE.pendingChallenge.wager == 0 and DRE.activeDialog and not DRE.gameState)
                """, terms)

    def test_actual_legacy_clients_in_both_delivery_orders(self):
        for version in ('3.0.2', '3.0.3-preview.4'):
            archive = duel.ROOT / 'dist' / f'DeathRollEnhancer-{version}.zip'
            with self.subTest(version=version):
                if not archive.exists():
                    self.skipTest(f'Local compatibility archive {archive.name} unavailable')
                with zipfile.ZipFile(archive) as package:
                    root = zipfile.Path(package, 'DeathRollEnhancer/')
                    for legacy_first in (True, False):
                        with self.subTest(legacy_first=legacy_first):
                            modern, _ = self.clients()
                            legacy = duel.ForeverDuelTests()
                            with patch.object(duel, 'runtime', partial(duel.runtime, module_root=root)):
                                legacy.setUp()
                            legacy.check("""
                                units.player, units.target = {'Zora','Jones'}, {'Alice','Jones'}
                                DRE.db.profile.challengeSystem.sendWhisper = true
                            """)
                            self.send_offers(modern, legacy, classic=True)
                            order = ((legacy, modern), (modern, legacy))
                            for src, dest in (order if legacy_first else reversed(order)):
                                self.deliver(src, dest, 1)
                            legacy.check("assert(DRE.outgoingChallenge and not DRE.activeDialog and not DRE.gameState)")
                            modern.check("""
                                assert(DRE.activeDialog and not DRE.outgoingChallenge and not DRE.gameState)
                                assert(DRE.pendingChallenge.roll == 300 and DRE.pendingChallenge.trackTrade)
                                assert(DRE.dialogWindow.message:GetText():find('final gold trade'))
                                click(DRE.dialogWindow.acceptButton)
                            """)
                            # Deliver the entire updated client's reply queue in order.
                            for index in range(2, modern.lua.eval('#addonPackets') + 1):
                                self.deliver(modern, legacy, index)
                            legacy.check("assert(DRE.gameState.initialRoll == 300 and DRE.gameState.trackWagerByTrade)")
