"""Classic whisper fallback on Forever/Camelot, through the challenge UI and native events."""
import unittest

from test_addon import runtime


class ClassicWhisperTests(unittest.TestCase):
    def setUp(self):
        self.lua = runtime("""
            GetAddOnMetadata = function(_, key) if key == 'X-DRE-DuelUI' then return '1' end end
            local stub = LibStub
            LibStub = function(name, ...)
                if name == 'AceConfig-3.0' then
                    return {RegisterOptionsTable=function(_, _, options) config = options.args end}
                end
                return stub(name, ...)
            end
        """)
        self.lua.execute("""
            regionalNames = true
            units.player, units.target = {'Me','Smith'}, {'Alice','Jones'}
            local events = {}
            function DRE:RegisterEvent(name, method) events[name] = self[method or name] end
            function fire(name, ...) events[name](DRE, name, ...) end
            packets = {}
            C_ChatInfo = {
                RegisterAddonMessagePrefix = function(prefix) return prefix == 'DREInvite2' and 0 or 3 end,
                SendAddonMessage = function(_, payload) packets[#packets+1] = payload; return 0 end
            }
            DRE:OnEnable()
            DRE:ShowMainWindow()
            prefs = DRE.db.profile.challengeSystem
            prefs.sendWhisper, prefs.classicWhisperRollOff = true, false
            function challenge(gold)
                local ui = DRE.UI
                ui.rollEdit:SetText('500')
                if ui.goldEdit then ui.goldEdit:SetText(tostring(gold or 0)) end
                local button = ui.duelWidgets.action
                assert(button:GetText() == 'Challenge' and ui.tableFooter.children[1] == button and not button.disabled)
                button:Fire('OnClick')
                return assert(DRE.outgoingChallenge)
            end
            function timer(seconds)
                for i = #timers, 1, -1 do
                    if timers[i].delay == seconds then return timers[i].callback end
                end
                error('missing timer')
            end
            function roll(name, face, maximum)
                fire('CHAT_MSG_SYSTEM', name .. ' rolls ' .. face .. ' (1-' .. maximum .. ')')
            end
            function packet(id, payload)
                fire('CHAT_MSG_ADDON', 'DREInvite2', id..':Alice Jones:'..payload, 'WHISPER', 'Alice Jones')
            end
            function noRecord()
                assert(not next(DRE.db.profile.history))
                assert(#(DRE.db.profile.pendingTradeWagers or {}) == 0)
                assert(DRE.db.profile.goldTracking.totalWon == 0 and DRE.db.profile.goldTracking.totalLost == 0)
            end
        """)

    def test_preview_uses_current_terms_without_sending_or_rolling(self):
        self.lua.execute("""
            GameTooltip = {
                SetOwner = function(t, owner) t.owner = owner end,
                IsOwned = function(t, owner) return t.owner == owner end,
                SetText = function(t, title) t.title, t.lines = title, {} end,
                AddLine = function(t, line) table.insert(t.lines, line) end,
                Show = function(t) t.visible = true end,
                Hide = function(t) t.visible, t.owner = false, nil end,
            }
            local ui = DRE.UI
            local function preview(event)
                local button = ui.duelWidgets.action
                assert(not button.disabled)
                button:Fire(event)
                assert(GameTooltip.visible and GameTooltip.title == 'Whisper preview')
                assert(GameTooltip:IsOwned(button.control))
                assert(#packets == 0 and #sent == 0 and #rolls == 0 and not DRE.outgoingChallenge)
                return GameTooltip.lines[2]
            end
            DRE:SetTradeWagerModeEnabled(false)
            DRE:RefreshDuel()
            ui.goldEdit:SetText('12')
            ui.silverEdit:SetText('34')
            assert(#ui.tableFooter.children == 1 and not ui.duelWidgets.preview)
            local direct = preview('OnEnter')
            assert(direct:find('[DeathRoll Enhancer] ', 1, true) == 1)
            assert(direct:find('for 12g 34s!', 1, true) and direct:find('Type /roll <roll>', 1, true))
            assert(GameTooltip.lines[3]:find('/roll 1', 1, true))
            ui.goldEdit:SetText('17')
            ui.goldEdit:Fire('OnTextChanged', '17')
            assert(GameTooltip.lines[2]:find('for 17g 34s!', 1, true))
            ui.duelWidgets.action:Fire('OnLeave')
            assert(not GameTooltip.visible)
            DRE:SetTradeWagerModeEnabled(true)
            assert(not preview('OnEnter'):find('trade', 1, true))
            DRE:SetupOptions()
            local branding = config.challenges.args.showWhisperAddonName
            assert(branding.get() and not branding.hidden)
            branding.set(nil, false)
            assert(not preview('OnEnter'):find('[DeathRoll Enhancer]', 1, true))
            ui.duelWidgets.mode:Fire('OnValueChanged', 'cursed7')
            assert(not ui.duelWidgets.action.disabled and GameTooltip.title == 'Invitation preview')
            assert(GameTooltip.lines[2]:find('Cursed 7', 1, true))
            ui.duelWidgets.mode:Fire('OnValueChanged', 'classic')
            ui.duelWidgets.rollOff.frame:GetScript('OnClick')()
            local rollOff = preview('OnEnter')
            assert(rollOff:find('type /roll 100 to decide who starts.', 1, true) and not GameTooltip.lines[3])
            DRE:SelectMainSection('settings')
            assert(not GameTooltip.visible)
            DRE:SelectMainSection('deathroll')
            units.target=units.player
            DRE:RefreshDuel()
            ui.duelWidgets.action:Fire('OnEnter')
            assert(not GameTooltip.visible and not ui.duelWidgets.action.disabled)
            units.target={'Alice','Jones'}
            DRE:RefreshDuel()
            challenge()
            timer(3)()
            assert(sent[1][1] == rollOff)
        """)

    def test_variant_previews_match_the_opponents_real_invitation(self):
        for mode in ('twoLives', 'cursed7', 'highRoller'):
            for trade in (False, True):
                with self.subTest(mode=mode, trade=trade):
                    current, peer = ClassicWhisperTests(), ClassicWhisperTests()
                    current.setUp()
                    peer.setUp()
                    peer.lua.execute("units.player,units.target=units.target,units.player")
                    current.lua.execute("""
                        local mode,trade=...
                        GameTooltip={
                            SetOwner=function(t,owner)t.owner=owner end,
                            IsOwned=function(t,owner)return t.owner==owner end,
                            SetText=function(t,title)t.title,t.lines=title,{} end,
                            AddLine=function(t,line)table.insert(t.lines,line)end,
                            Show=function(t)t.visible=true end,
                            Hide=function(t)t.visible,t.owner=false,nil end,
                        }
                        DRE:SetTradeWagerModeEnabled(trade)
                        prefs.sendWhisper=false
                        local ui=DRE.UI
                        ui.duelWidgets.mode:Fire('OnValueChanged',mode)
                        ui.rollEdit:SetText('500')
                        if ui.goldEdit then ui.goldEdit:SetText('5') end
                        local button=ui.duelWidgets.action
                        assert(not button.disabled and #ui.tableFooter.children==1)
                        button:Fire('OnEnter')
                        assert(GameTooltip.title=='Invitation preview')
                        previewText=GameTooltip.lines[2]
                        assert(#packets==0 and #sent==0 and #rolls==0 and not DRE.activeDialog)
                        assert(not next(DRE.db.profile.history) and not DRE.outgoingChallenge)
                        DRE.CalculateAutoRoll=function()return 777 end
                        ui.duelWidgets.useGold:Fire('OnClick')
                        assert(GameTooltip.lines[2]:find('777',1,true))
                        ui.rollEdit:SetText('')
                        ui.rollEdit:Fire('OnTextChanged','')
                        assert(GameTooltip.lines[2]:find('Starting roll',1,true))
                        assert(ui.rollEdit:GetText()=='')
                        ui.rollEdit:SetText('500')
                        ui.rollEdit:Fire('OnTextChanged','500')
                        assert(GameTooltip.lines[2]==previewText)
                        ui.duelWidgets.action:Fire('OnClick')
                        assert(not GameTooltip.visible)
                    """, mode, trade)
                    payload = current.lua.globals().packets[1]
                    peer.lua.globals().fire('CHAT_MSG_ADDON', 'DREInvite2', payload, 'WHISPER', 'Me Smith')
                    self.assertEqual(current.lua.eval("previewText"),
                                     peer.lua.eval("DRE.dialogWindow.message:GetText()"))

    def test_roll_off_switch_drives_each_duel_and_preserves_setup_fields(self):
        self.lua.execute("""
            prefs.classicWhisperRollOff = nil
            DRE:SetupOptions()
            assert(not config.challenges.args.classicWhisperRollOff)
            DRE:RefreshDuel()
            local w = DRE.UI.duelWidgets
            local toggle = w.rollOff
            assert(toggle:GetValue() and not toggle.disabled)
            config.challenges.args.sendWhisper.set(nil, false)
            assert(toggle.disabled and not w.action.disabled)
            config.challenges.args.sendWhisper.set(nil, true)
            assert(not toggle.disabled and not w.action.disabled)
            DRE.UI.rollEdit:SetText('4567')
            DRE.UI.goldEdit:SetText('12')
            w.mode:Fire('OnValueChanged', 'cursed7')
            toggle.frame:GetScript('OnClick')()
            assert(toggle.disabled and prefs.classicWhisperRollOff == nil)
            w.mode:Fire('OnValueChanged', 'classic')
            toggle.frame:GetScript('OnClick')()
            assert(not toggle:GetValue() and prefs.classicWhisperRollOff == false)
            assert(DRE.UI.rollEdit:GetText() == '4567' and DRE.UI.goldEdit:GetText() == '12')
            DRE:SelectMainSection('settings')
            DRE:SelectMainSection('deathroll')
            w = DRE.UI.duelWidgets
            assert(not w.rollOff:GetValue())
            w.action:Fire('OnClick')
            assert(DRE.outgoingChallenge.directOpening and DRE.outgoingChallenge.roll == 4567
                and DRE.outgoingChallenge.wager == 120000)
            DRE:CancelCurrentGame()
            w = DRE.UI.duelWidgets
            w.rollOff.frame:GetScript('OnClick')()
            w.action:Fire('OnClick')
            assert(not DRE.outgoingChallenge.directOpening and prefs.classicWhisperRollOff)
        """)

    def test_branding_setting_and_longest_human_whispers(self):
        for branded in (False, True):
            for direct in (False, True):
                for trade in (False, True):
                    with self.subTest(branded=branded, direct=direct, trade=trade):
                        current = ClassicWhisperTests()
                        current.setUp()
                        current.lua.execute("""
                            local branded,direct,trade=...
                            DRE:SetTradeWagerModeEnabled(trade)
                            DRE:SetupOptions()
                            config.challenges.args.showWhisperAddonName.set(nil,branded)
                            prefs.classicWhisperRollOff=not direct
                            DRE.UI.rollEdit:SetText('999999')
                            if DRE.UI.goldEdit then
                                DRE.UI.goldEdit:SetText('999999')
                                DRE.UI.silverEdit:SetText('99')
                                DRE.UI.copperEdit:SetText('99')
                            end
                            DRE.UI.duelWidgets.action:Fire('OnClick')
                            timer(3)()
                            if direct then roll('Me Smith',999999,999999) end
                            local message=assert(sent[1][1])
                            assert(#message<=255)
                            assert((message:find('[DeathRoll Enhancer] ',1,true)==1)==branded)
                            assert(not message:find('final trade',1,true))
                            assert((message:find('999999g',1,true)~=nil)==not trade)
                            DRE:CancelCurrentGame()
                            assert((sent[2][1]:find('[DeathRoll Enhancer] ',1,true)==1)==branded)
                        """, branded, direct, trade)

    def test_direct_offer_replays_both_faces_once_after_named_consent(self):
        self.lua.execute("""
            local invite = challenge(5)
            local id = invite.id
            roll('Me Smith',99,500)
            assert(#sent == 0 and #rolls == 0)
            local fallback = timer(3)
            fallback(); fallback()
            assert(#rolls == 1 and rolls[1][2] == 500 and #sent == 0)
            assert(#packets == 1 and packets[1]:match(':DEATHROLL_PROBE$') and not invite.id)
            packet(id, 'DEATHROLL_READY'); packet(id, 'DEATHROLL_ACCEPT')
            roll('Other Player',43,500)
            roll('Me Smith',43,100)
            roll('Alice Jones',1,43)
            assert(#sent == 0 and not DRE.gameState)
            units.target = {'Other','Player'}
            fire('PLAYER_TARGET_CHANGED')
            roll('Me Smith',43,500)
            local expected = '[DeathRoll Enhancer] I challenge you to a DeathRoll for 5g! I rolled 43. Type /roll 43 nearby to accept and take your turn. Then we alternate rolling the last result. First to roll 1 loses.'
            assert(#sent == 1 and sent[1][1] == expected and sent[1][2] == 'WHISPER' and sent[1][4] == 'Alice Jones')
            assert(DRE.UI.duelWidgets.detail:GetText():find('1–43',1,true))
            roll('Other Player',1,43)
            roll('Alice Jones',1,100)
            fire('CHAT_MSG_WHISPER','yes','Alice Jones')
            DRE:CHAT_MSG_TEXT_EMOTE(nil,'Alice Jones rolls 1 (1-43)')
            assert(DRE.outgoingChallenge == invite and not DRE.gameState)
            noRecord()
            roll('Alice Jones',43,43)
            local game = assert(DRE.gameState)
            assert(#packets == 1)
            assert(game.manualOpponent and game.initialRoll == 500 and game.currentRoll == 43 and game.playerTurn)
            assert(game.duelRolls.player == 43 and game.duelRolls.opponent == 43 and #rolls == 1)
            local count = #DRE.UI.rollHistory
            roll('Alice Jones',1,43)
            packet(id,'DEATHROLL_ACCEPT')
            assert(#DRE.UI.rollHistory == count and game.playerTurn)
            roll('Me Smith',2,43)
            roll('Alice Jones',1,2)
            assert(DRE.db.profile.history['Alice Jones'].wins == 1 and DRE.UI.duelResult.wager == 50000)
            assert(DRE.UI.duelResult.manualOpponent and not DRE.outgoingChallenge)
        """)

    def test_opening_one_records_host_loss_only_on_consent(self):
        self.lua.execute("""
            DRE:SetTradeWagerModeEnabled(true)
            local invite = challenge()
            timer(3)()
            roll('Me Smith',1,500)
            assert(sent[1][1]:find('I rolled 1.',1,true) and sent[1][1]:find('/roll 1 nearby to accept your win',1,true))
            assert(not sent[1][1]:find(' for ',1,true))
            assert(not sent[1][1]:find('trade',1,true))
            roll('Other Player',1,1)
            roll('Alice Jones',1,2)
            noRecord()
            roll('Alice Jones',1,1)
            roll('Alice Jones',1,1)
            assert(not DRE.gameState and #rolls == 1 and DRE.UI.duelResult.result == 'Lost')
            local history = DRE.db.profile.history['Alice Jones']
            assert(history.losses == 1 and history.wins == 0 and #DRE.db.profile.pendingTradeWagers == 1)
        """)

    def test_accepting_one_wins_for_host_and_zero_omits_stake(self):
        self.lua.execute("""
            C_ChatInfo.SendAddonMessage = function() return 3 end
            challenge()
            assert(#rolls == 1 and #sent == 0)
            roll('Me Smith',29,500)
            assert(sent[1][1]:find('DeathRoll! I rolled 29.',1,true))
            noRecord()
            roll('Alice Jones',1,29)
            assert(DRE.UI.duelResult.result == 'Won' and DRE.db.profile.history['Alice Jones'].wins == 1)
            assert(#(DRE.db.profile.pendingTradeWagers or {}) == 0)
        """)

    def test_cancel_and_retry_drain_an_inflight_roll_and_reject_expired_consent(self):
        self.lua.execute("""
            local first = challenge(5)
            local oldId = first.id
            timer(3)()
            DRE:SlashCommand('cancel')
            local second = challenge(5)
            local expire = timer(30)
            assert(not second.id and second.waitingForOpener)
            packet(oldId, 'DEATHROLL_ACCEPT')
            roll('Me Smith',1,500)
            assert(second.id and #rolls == 1)
            timer(3)()
            assert(#rolls == 2 and #sent == 0)
            roll('Me Smith',7,500)
            assert(#sent == 1 and sent[1][1]:find('I rolled 7.',1,true))
            clock = second.expires
            roll('Alice Jones',1,7)
            expire()
            assert(not DRE:HasActiveGame())
            noRecord()
        """)

    def test_failed_whisper_or_native_roll_cannot_accept(self):
        self.lua.execute("""
            C_ChatInfo.SendAddonMessage = function() return 3 end
            challenge(5)
            C_ChatInfo.InChatMessagingLockdown = function() return true end
            roll('Me Smith',1,500)
            assert(not DRE:HasActiveGame() and #sent == 0)
            roll('Alice Jones',1,1)
            RandomRoll = function() error('unavailable') end
            DRE:StartChallengeFlow()
            assert(not DRE:HasActiveGame() and not DRE.pendingClassicOpener)
            noRecord()
        """)

    def test_popup_receipt_preempts_direct_fallback_and_default_rolloff_still_counts(self):
        self.lua.execute("""
            local invite = challenge()
            assert(packets[1]:match(':DEATHROLL_PROBE$'))
            packet(invite.id, 'DEATHROLL_ACCEPT')
            assert(not DRE.gameState)
            packet(invite.id, 'DEATHROLL_READY')
            packet(invite.id, 'DEATHROLL_READY')
            assert(#packets == 2 and packets[2]:match('^'..invite.id..':Me Smith:DEATHROLL_CHALLENGE:500:0:fixed:classic$'))
            packet(invite.id, 'DEATHROLL_RECEIVED')
            timer(3)()
            assert(#rolls == 0 and #sent == 0)
            packet(invite.id, 'DEATHROLL_ACCEPT')
            assert(DRE.gameState.pendingRoll and not DRE.gameState.manualOpponent)
            DRE:CancelCurrentGame()
            prefs.classicWhisperRollOff = nil
            challenge()
            timer(3)()
            assert(sent[1][1]:find('type /roll 100 to decide who starts.',1,true))
            assert(not sent[1][1]:find('/roll 1000',1,true))
            roll('Alice Jones',88,100)
            assert(DRE.gameState.manualOpponent and DRE.gameState.rollOff.opponent == 88)
        """)

    def test_probe_is_inert_and_late_packets_cannot_replace_the_human_offer(self):
        self.lua.execute("""
            local theirId = string.rep('a',22)
            packet(theirId, 'DEATHROLL_PROBE')
            assert(#packets == 1 and packets[1]:match('^'..theirId..':Me Smith:DEATHROLL_READY$'))
            assert(not DRE.pendingChallenge and not DRE.activeDialog)
            local invite = challenge()
            local id = invite.id
            timer(3)()
            for _, afterFace in ipairs({false,true}) do
                if afterFace then roll('Me Smith',1,500) end
                for _, key in ipairs({'READY','RECEIVED','ACCEPT','DECLINE'}) do packet(id,'DEATHROLL_'..key) end
                assert(#packets == 2 and #rolls == 1 and DRE.outgoingChallenge == invite and not DRE.gameState)
                noRecord()
            end
            roll('Alice Jones',1,1)
            assert(DRE.UI.duelResult.result == 'Lost')
        """)

    def test_two_current_clients_use_the_popup_and_one_shared_opener(self):
        peer = ClassicWhisperTests()
        peer.setUp()
        peer.lua.execute("units.player, units.target = units.target, units.player")

        def deliver(source, destination, index):
            payload = source.lua.globals().packets[index]
            sender = source.lua.eval("DRE:GetUnitPlayerName('player')")
            destination.lua.globals().fire("CHAT_MSG_ADDON", "DREInvite2", payload, "WHISPER", sender)

        self.lua.execute("challenge(5)")
        deliver(self, peer, 1)  # probe
        peer.lua.execute("assert(not DRE.activeDialog and not DRE.pendingChallenge)")
        deliver(peer, self, 1)  # ready
        deliver(self, peer, 2)  # popup
        deliver(peer, self, 2)  # receipt
        self.lua.execute("timer(3)(); assert(#rolls == 0 and #sent == 0)")
        peer.lua.execute("""
            assert(DRE.activeDialog and DRE.pendingChallenge.wager == 50000)
            DRE.dialogWindow.acceptButton:Fire('OnClick')
        """)
        deliver(peer, self, 3)
        deliver(self, peer, 3)  # start boundary
        deliver(peer, self, 4)  # both clients are ready for the native opener
        self.lua.execute("timer(0.1)(); assert(#rolls == 1 and rolls[1][2] == 500)")
        for client in (self, peer):
            client.lua.execute("roll('Me Smith',43,500); roll('Alice Jones',1,43)")
        deliver(self, peer, 4)  # confirm the observed opener
        self.lua.execute("assert(DRE.UI.duelResult.result == 'Won' and not DRE.UI.duelResult.manualOpponent)")
        peer.lua.execute("assert(DRE.UI.duelResult.result == 'Lost' and not DRE.UI.duelResult.manualOpponent)")

    def test_unresolved_cancelled_opener_timeout_retires_waiting_retry(self):
        self.lua.execute("""
            local first = challenge()
            local expire = timer(30)
            timer(3)()
            DRE:CancelCurrentGame()
            local second = challenge()
            assert(not second.id)
            clock = first.expires
            expire()
            roll('Me Smith',43,500)
            assert(not DRE:HasActiveGame() and #rolls == 1 and #sent == 0)
            noRecord()
        """)

    def test_cancelled_whisper_cannot_accept_identical_replacement(self):
        self.lua.execute("""
            local first = challenge(5)
            timer(3)()
            roll('Me Smith',43,500)
            DRE:CancelCurrentGame()
            clock = clock + 5
            local second = challenge(5)
            timer(3)()
            roll('Alice Jones',1,43)
            assert(not second.whispered and not DRE.gameState and #rolls == 1)
            noRecord()
            local retry = timer(first.expires - clock)
            clock = first.expires
            retry()
            roll('Me Smith',42,500)
            assert(second.whispered and sent[#sent][1]:find('I rolled 42.',1,true))
        """)

    def test_crossed_real_invitation_takes_precedence_over_unsent_probe_offer(self):
        self.lua.execute("""
            local probe = challenge()
            local id, incoming = probe.id, string.rep('a',22)
            packet(incoming,'DEATHROLL_CHALLENGE:400:20000:fixed:classic')
            packet(id,'DEATHROLL_READY')
            timer(3)()
            assert(not DRE.outgoingChallenge and #rolls == 0 and #sent == 0)
            assert(DRE.pendingChallenge.inviteId == incoming and DRE.pendingChallenge.roll == 400)
            noRecord()
        """)

    def test_cancelled_direct_opener_drains_before_same_range_addon_and_group_rolls(self):
        self.lua.execute("""
            for _, group in ipairs({false, true}) do
                local before = #rolls
                challenge()
                timer(3)()
                local expire = timer(30)
                DRE:CancelCurrentGame()
                local invite
                if group then
                    assert(DRE:StartGroupRound('Me Smith'..string.char(10)..'Alice Jones',500,'NONE'))
                    DRE:RollGroupTurn()
                    expire()
                else
                    invite = challenge()
                    assert(not invite.id)
                end
                assert(#rolls == before + 1)
                roll('Me Smith',1,500)
                if not group then
                    packet(invite.id, 'DEATHROLL_READY')
                    packet(invite.id, 'DEATHROLL_ACCEPT')
                    timer(0.1)()
                end
                assert(#rolls == before + 2 and rolls[#rolls][2] == 500)
                roll('Me Smith',43,500)
                if group then assert(DRE.groupRound.rollCount == 1 and DRE.groupRound.currentRoll == 43)
                else assert(DRE.gameState.currentRoll == 43 and not DRE.gameState.playerTurn) end
                DRE:CancelCurrentGame()
                noRecord()
            end
        """)
