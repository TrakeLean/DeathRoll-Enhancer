"""Reorder real addon and native events around invitation and payment boundaries."""
import unittest

import test_duel_ui as duel
import test_fixed_wager_conflict as wagers
import test_group_sync as groups


def client(peer=False):
    result = duel.ForeverDuelTests()
    result.setUp()
    if peer:
        result.check("units.player,units.target={'Alice','Jones'},{'Me','Smith'}; units.NPC=units.target")
    result.check("DRE.db.profile.challengeSystem.sendWhisper=true")
    return result


def relay(first, second):
    for _ in range(30):
        count = 0
        for source, destination in ((first, second), (second, first)):
            while True:
                packet = source.lua.eval("table.remove(addonPackets,1)")
                if packet is None:
                    break
                count += 1
                destination.lua.globals().fire(
                    "CHAT_MSG_ADDON", packet[1], packet[2], packet[3],
                    source.lua.eval("DRE:GetUnitPlayerName('player')"))
        if count == 0:
            return
    raise AssertionError("Addon messages failed to settle")


class TimingTests(unittest.TestCase):
    def pair(self):
        first, second = client(), client(True)
        first.check("action()")
        relay(first, second)
        return first, second

    def test_early_manual_roll_cancels_before_either_client_records_it(self):
        for face in (1, 43):
            with self.subTest(face=face):
                first, second = self.pair()
                second.check("click(DRE.dialogWindow.acceptButton)")
                for current in (first, second):
                    current.lua.globals().roll("Me Smith", face, 100)
                    if face > 1:
                        current.lua.globals().roll("Alice Jones", 1, face)
                        current.lua.globals().roll("Me Smith", face, 100)
                relay(first, second)
                for current in (first, second):
                    current.check("""
                        assert(not DRE.gameState and not DRE.acceptedChallenge and not DRE.outgoingChallenge)
                        assert(not next(DRE.db.profile.history))
                        assert(#DRE.db.profile.pendingTradeWagers==0)
                    """)

    def test_native_open_and_reply_can_arrive_before_open_confirmation(self):
        first, second = self.pair()
        second.check("click(DRE.dialogWindow.acceptButton)")
        relay(first, second)
        for current in (first, second):
            current.check("roll('Me Smith',43,100); roll('Alice Jones',1,43)")
        second.check("assert(DRE.acceptedChallenge and not next(DRE.db.profile.history))")
        relay(first, second)
        first.check("assert(DRE.UI.duelResult.result=='Won')")
        second.check("assert(DRE.UI.duelResult.result=='Lost')")

    def test_confirmation_does_not_supply_a_native_result(self):
        first, second = self.pair()
        second.check("click(DRE.dialogWindow.acceptButton)")
        relay(first, second)
        first.check("roll('Me Smith',1,100)")
        relay(first, second)
        second.check("assert(DRE.acceptedChallenge and not next(DRE.db.profile.history)); roll('Me Smith',1,100)")
        second.check("assert(DRE.UI.duelResult.result=='Won' and #DRE.db.profile.pendingTradeWagers==1)")

    def test_replacement_gets_full_window_after_whisper_is_sent(self):
        current = client()
        current.check("""
            DRE:SetTradeWagerModeEnabled(false)
            local start=clock
            action()
            local first=DRE.outgoingChallenge
            clock=start+3; fallbackTimer()()
            clock=start+4; action(); action()
            local second=DRE.outgoingChallenge
            local expiry
            for _, timer in ipairs(timers) do if timer.delay==30 then expiry=timer.callback end end
            clock=start+7; fallbackTimer()()
            assert(not second.whispered)
            local retry
            for _, timer in ipairs(timers) do
                if timer.delay==first.expires-clock then retry=timer.callback end
            end
            clock=first.expires; retry()
            assert(second.whispered and second.expires-clock==30)
            clock=start+34; expiry()
            assert(DRE.outgoingChallenge==second)
            clock=start+40; roll('Alice Jones',40,100)
            assert(DRE.gameState and DRE.gameState.rollOff)
        """)

    def test_cancelled_group_roll_drains_after_retry_timeout_and_range_change(self):
        for expire in (False, True):
            with self.subTest(expire=expire):
                table = groups.SharedTableTests()
                table.setUp()
                table.h("press(form().primary); assert(DRE:RollGroupTurn())")
                if expire:
                    table.host.globals().advance(4)
                table.h("""
                    DRE:CancelGroupRound()
                    assert(DRE:RestartGroupRound())
                    local round=DRE.groupRound
                    assert(not DRE:RollGroupTurn())
                    fire('CHAT_MSG_SYSTEM','Mira Summer rolls 1 (1-100)')
                    assert(round.status=='active' and round.rollCount==0)
                    fire('CHAT_MSG_SYSTEM','Mira Summer rolls 50 (1-100)')
                    assert(round.rollCount==1 and round.currentRoll==50)
                """)

    def test_trade_cannot_pay_a_game_finished_after_it_opened(self):
        for tracked in (False, True):
            with self.subTest(tracked=tracked):
                current = wagers.FixedWagerConflictTests()
                current.setUp()
                current.lua.execute("""
                    local wager,tracked=...
                    units.NPC={'Alice','LocalRealm'}
                    mine,theirs=0,50000
                    DRE:TRADE_SHOW()
                    local game=finish('Alice','Won',wager,tracked)
                    DRE:TRADE_ACCEPT_UPDATE('TRADE_ACCEPT_UPDATE',1,1)
                    DRE:UI_INFO_MESSAGE('UI_INFO_MESSAGE',123,ERR_TRADE_COMPLETE)
                    if tracked then
                        assert(game.goldAmount==0 and #DRE.db.profile.pendingTradeWagers==1)
                    else
                        assert(DRE.db.profile.fixedPayouts[game.id])
                    end
                    pay('Alice','LocalRealm','Won',50000)
                    assert(game.goldAmount==50000 and not next(DRE.db.profile.fixedPayouts))
                """, 0 if tracked else 50000, tracked)

    def test_new_game_does_not_remove_ambiguity_from_an_open_trade(self):
        for first_tracked in (False, True):
            for second_tracked in (False, True):
                with self.subTest(first=first_tracked, second=second_tracked):
                    current = wagers.FixedWagerConflictTests()
                    current.setUp()
                    current.lua.execute("""
                        local firstTracked, secondTracked=...
                        local first=finish('Alice','Won',firstTracked and 0 or 50000,firstTracked)
                        units.NPC={'Alice','LocalRealm'}
                        mine,theirs=0,50000
                        DRE:TRADE_SHOW()
                        local second=finish('Alice','Won',secondTracked and 0 or 50000,secondTracked)
                        DRE:TRADE_ACCEPT_UPDATE('TRADE_ACCEPT_UPDATE',1,1)
                        DRE:UI_INFO_MESSAGE('UI_INFO_MESSAGE',123,ERR_TRADE_COMPLETE)
                        assert(first.goldAmount==(firstTracked and 0 or 50000))
                        assert(second.goldAmount==(secondTracked and 0 or 50000))
                    """, first_tracked, second_tracked)

    def test_group_roll_drains_before_a_different_range_duel_invite(self):
        current = client()
        current.check(r"""
            assert(DRE:StartGroupRound('Me Smith\nAlice Jones',100,'NONE'))
            assert(DRE:RollGroupTurn())
            DRE:CancelGroupRound()
            addonPackets={}
            assert(DRE:InviteToDuel('Alice Jones',500,0,false))
            assert(#addonPackets==0 and DRE.outgoingChallenge.waitingForOpener)
            roll('Me Smith',1,100)
            assert(#addonPackets==1 and not next(DRE.retiredGroupRolls) and not next(DRE.db.profile.history))
            assert(DRE.outgoingChallenge.roll==500 and not DRE.outgoingChallenge.waitingForOpener)
        """)

    def test_lost_cancelled_roll_does_not_block_an_unrelated_range(self):
        table = groups.SharedTableTests()
        table.setUp()
        table.h("""
            DRE.db.profile.challengeSystem.sendWhisper=true
            press(form().primary)
            assert(DRE:RollGroupTurn())
            DRE:CancelGroupRound()
            assert(DRE:InviteToDuel('Theo Stone',500,0,false))
            assert(DRE.outgoingChallenge.waitingForOpener)
            advance(4)
            assert(not DRE.outgoingChallenge.waitingForOpener)
            assert(DRE.retiredGroupRolls[100])
            fire('CHAT_MSG_SYSTEM','Mira Summer rolls 1 (1-100)')
            assert(not DRE.retiredGroupRolls[100] and not DRE.gameState)
        """)

    def test_same_range_invitation_stays_queued_past_quarantine(self):
        table = groups.SharedTableTests()
        table.setUp()
        table.h("""
            DRE.db.profile.challengeSystem.sendWhisper=true
            press(form().primary)
            assert(DRE:RollGroupTurn())
            DRE:CancelGroupRound()
            packets={}
            assert(DRE:InviteToDuel('Theo Stone',100,0,false))
            advance(5)
            for _, packet in ipairs(packets) do assert(packet[1]~='DREInvite2') end
            assert(DRE.outgoingChallenge.waitingForOpener)
            fire('CHAT_MSG_SYSTEM','Mira Summer rolls 1 (1-100)')
            assert(not DRE.outgoingChallenge.waitingForOpener and not DRE.gameState)
            local count=0
            for _, packet in ipairs(packets) do if packet[1]=='DREInvite2' then count=count+1 end end
            assert(count==1)
        """)

    def test_late_popup_acceptance_retires_the_visible_human_path(self):
        first, second = client(), client(True)
        first.check("action()")
        offer = first.lua.eval('table.remove(addonPackets,1)')
        second.lua.globals().fire('CHAT_MSG_ADDON', offer[1], offer[2], offer[3], 'Me Smith')
        first.check("fallbackTimer()();assert(DRE.outgoingChallenge.whispered)")
        second.check("addonPackets={};click(DRE.dialogWindow.acceptButton)")
        packet = second.lua.eval('table.remove(addonPackets,1)')
        first.lua.globals().fire('CHAT_MSG_ADDON', packet[1], packet[2], packet[3], 'Alice Jones')
        # Deliver START while keeping the receiver's READY in flight.
        packet = first.lua.eval('table.remove(addonPackets,1)')
        second.lua.globals().fire('CHAT_MSG_ADDON', packet[1], packet[2], packet[3], 'Me Smith')
        for current in (first, second):
            current.check("roll('Me Smith',43,100);roll('Alice Jones',1,43);roll('Me Smith',43,100)")
        relay(first, second)
        for current in (first, second):
            current.check("assert(not DRE.gameState and not next(DRE.db.profile.history))")

    def test_reload_and_disable_retire_session_only_roll_requests(self):
        table = groups.SharedTableTests()
        table.setUp()
        table.relay()
        table.h("press(form().primary);assert(DRE:RollGroupTurn());assert(DRE.db.char.sharedTable.round.nativeRollRequest)")
        restored = groups.client('Mira', 'Summer')

        def saved_value(value):
            if hasattr(value, 'items'):
                return restored.table_from({key: saved_value(item) for key, item in value.items()})
            return value

        data = saved_value(table.host.eval("DRE.db.char.sharedTable"))
        restored.execute("""
            DRE.db.char={sharedTable=...}
            DRE:RestoreSharedTable()
            advance(2)
            assert(not DRE.groupRound.nativeRollRequest and DRE:RollGroupTurn())
        """, data)
        restored.execute("""
            DRE:OnDisable()
            assert(not DRE.retiredGroupRolls and not DRE.pendingClassicOpener)
            DRE:OnEnable()
            DRE.db.profile.challengeSystem.sendWhisper=true
            assert(DRE:InviteToDuel('Theo Stone',500,0,false))
            assert(not DRE.outgoingChallenge.waitingForOpener)
            advance(5)
        """)
