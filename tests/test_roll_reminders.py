"""Replay wrong native rolls without accepting them or changing turn ownership."""
import unittest

import test_classic_whisper as classic
import test_timing as timing
from test_addon import runtime


class RollReminderTests(unittest.TestCase):
    def setUp(self):
        client = classic.ClassicWhisperTests()
        client.setUp()
        self.lua = client.lua

    def test_wrong_rolloff_reminds_only_invited_player_and_keeps_offer_pending(self):
        self.lua.execute("""
            prefs.classicWhisperRollOff = true
            local invite = challenge(1)
            roll('Alice Jones',132,1000) -- Discovery has not sent the whisper yet.
            assert(#sent == 0)
            timer(3)()
            local first = sent[1][1]
            assert(first:find('for 1g!',1,true) and first:find('/roll 100 to decide who starts',1,true))
            assert(not first:find('/roll 1000',1,true))
            local expiry = invite.expires
            roll('Other Player',1218,5555)
            roll('Alice Other',1218,5555)
            roll('Me Smith',1218,5555)
            assert(#sent == 1)
            roll('Alice Jones',1218,5555)
            assert(#sent == 2 and sent[2][2] == 'WHISPER' and sent[2][4] == 'Alice Jones')
            assert(sent[2][1] == "[DeathRoll Enhancer] First, type /roll 100 to decide who starts. Your previous roll wasn't counted.")
            assert(DRE.outgoingChallenge == invite and not DRE.gameState and #rolls == 0)
            assert(invite.expires == expiry)
            noRecord()
            clock = invite.expires
            roll('Alice Jones',132,1000)
            assert(#sent == 2 and not DRE.gameState)
        """)

    def test_cooldown_follows_opponent_from_offer_into_game_and_valid_roll_resumes(self):
        self.lua.execute("""
            prefs.classicWhisperRollOff = true
            challenge(5); timer(3)()
            roll('Alice Jones',132,1000)
            assert(#sent == 2)
            roll('Alice Jones',77,100)
            local game = assert(DRE.gameState)
            roll('Me Smith',92,100)
            assert(game.awaitingOpeningRoll and game.playerTurn)
            assert(sent[3][1]:find('First to roll 1 loses.',1,true))
            roll('Me Smith',65074,100000) -- A fresh range is allowed after the roll-off.
            assert(game.initialRoll == 100000 and game.currentRoll == 65074 and not game.playerTurn)
            local count = game.rollCount
            roll('Alice Jones',132,1000)
            clock = clock + 4.99
            roll('Alice Jones',132,1000)
            assert(#sent == 3 and not game.playerTurn and game.currentRoll == 65074)
            clock = clock + 0.01
            roll('Alice Jones',132,1000)
            assert(#sent == 4 and sent[4][1]:find('/roll 65074.',1,true))
            assert(game.rollCount == count and not game.playerTurn and game.currentRoll == 65074)
            roll('Alice Jones',63146,65074)
            assert(game.playerTurn and game.currentRoll == 63146)
            noRecord()
        """)

    def test_in_progress_rolloff_rejects_wrong_ranges_without_consuming_faces(self):
        self.lua.execute("""
            assert(DRE:StartActualGame('Alice Jones',500,0))
            local game = DRE.gameState
            game.currentRoll, game.rollOff = 100, {}
            roll('Other Player',5,50)
            roll('Me Smith',5,50)
            assert(#sent == 0 and not next(game.rollOff))
            roll('Alice Jones',5,50)
            assert(#sent == 1 and not next(game.rollOff) and game.rollCount == 0)
            roll('Alice Jones',88,100)
            assert(game.rollOff.opponent == 88)
            clock = clock + 5
            roll('Alice Jones',5,50) -- They already supplied their deciding roll.
            assert(#sent == 1 and game.rollOff.opponent == 88)
            roll('Me Smith',92,100)
            assert(game.awaitingOpeningRoll and game.playerTurn and not game.rollOff)
        """)

    def test_direct_offer_uses_the_actual_acceptance_range_and_branding_preference(self):
        for face in (1, 43):
            with self.subTest(face=face):
                self.setUp()
                self.lua.execute("""
                    prefs.showWhisperAddonName = false
                    local invite = challenge()
                    timer(3)()
                    roll('Me Smith', ..., 500)
                    roll('Alice Jones',2,100)
                    assert(#sent == 2 and sent[2][1]:find('Please type /roll '..invite.openingFace..' nearby',1,true) == 1)
                    assert(DRE.outgoingChallenge == invite and not DRE.gameState)
                    noRecord()
                    roll('Alice Jones',1,invite.openingFace)
                    assert(not DRE.outgoingChallenge and DRE.UI.duelResult)
                """, face)

    def test_all_duel_modes_keep_state_until_correct_opponent_roll(self):
        for mode in ('classic', 'twoLives', 'cursed7', 'highRoller'):
            with self.subTest(mode=mode):
                self.setUp()
                self.lua.execute("""
                    warnings = {}
                    function DRE:Print(text) warnings[#warnings+1] = text end
                    assert(DRE:StartActualGame('Alice Jones',500,0,nil,false,{mode=...}))
                    roll('Me Smith',50,500)
                    local game = DRE.gameState
                    local maximum, count = game.currentRoll, game.rollCount
                    local score = game.score and game.score.opponent
                    units.target = {'Other','Player'} -- Reminders follow the match, not the current target.
                    roll('Other Player',1,99)
                    roll('Me Smith',1,99)
                    assert(#sent == 0)
                    roll('Alice Jones',1,99)
                    assert(#sent == 1 and sent[1][4] == 'Alice Jones')
                    assert(sent[1][1]:find('/roll '..maximum..'.',1,true) and sent[1][1]:find("It's still your turn.",1,true))
                    assert(game.isActive and not game.playerTurn and game.rollCount == count and game.currentRoll == maximum)
                    assert(not game.score or game.score.opponent == score)
                    assert(game.suspiciousRollCount == 1 and DRE.db.profile.suspiciousRolls['Alice Jones'].count == 1)
                    assert(warnings[#warnings]:find('Wrong roll detected:',1,true) and not warnings[#warnings]:find('cheat',1,true))
                    noRecord()
                    roll('Alice Jones',20,maximum)
                    assert(game.rollCount == count+(game.mode == 'classic' and 0 or 1) and game.playerTurn and #sent == 1)
                    clock = clock + 5
                    roll('Alice Jones',1,99) -- It is now our turn.
                    assert(#sent == 1)
                """, mode)

    def test_restricted_chat_and_preferences_never_block_correct_rolls(self):
        self.lua.execute("""
            assert(DRE:StartActualGame('Alice Jones',500,0))
            roll('Me Smith',50,500)
            local game = DRE.gameState
            prefs.sendWhisper = false
            roll('Alice Jones',20,99)
            assert(#sent == 0 and not DRE.rollReminderTimes)
            prefs.sendWhisper = true
            C_ChatInfo.InChatMessagingLockdown = function() return true end
            roll('Alice Jones',20,99)
            assert(#sent == 0 and DRE.rollReminderTimes['Alice Jones'] == clock)
            C_ChatInfo.InChatMessagingLockdown = function() return false end
            roll('Alice Jones',20,99)
            assert(#sent == 0)
            clock = clock + 5
            prefs.showWhisperAddonName = false
            roll('Alice Jones',20,99)
            assert(#sent == 1 and sent[1][1]:find('Please type /roll 50.',1,true) == 1)
            roll('Alice Jones',20,50)
            assert(game.playerTurn and game.currentRoll == 20)
            DRE:CancelCurrentGame()
            local total = #sent
            clock = clock + 5
            assert(not DRE:SendRollReminder(game,'stale'))
            roll('Alice Jones',1,99)
            assert(#sent == total)
        """)

    def test_only_validated_system_rolls_trigger_reminders(self):
        self.lua.execute("""
            prefs.classicWhisperRollOff = true
            challenge(); timer(3)()
            DRE:CHAT_MSG_EMOTE('CHAT_MSG_EMOTE','Alice Jones rolls 20 (1-99)','Alice Jones')
            DRE:CHAT_MSG_TEXT_EMOTE('CHAT_MSG_TEXT_EMOTE','Alice Jones rolls 20 (1-99)','Alice Jones')
            for _, message in ipairs({
                'Alice Jones rolls 20 (0-99)', 'Alice Jones rolls 100 (1-99)',
                'Alice Jones rolls 20 (1-1000000)', 'Alice Jones rolls -1 (1-99)',
            }) do fire('CHAT_MSG_SYSTEM',message) end
            assert(#sent == 1 and not DRE.gameState)
            roll('Alice Jones',20,99)
            assert(#sent == 2)
        """)

    def test_legacy_client_reminds_opponent_but_never_whispers_self_practice(self):
        lua = runtime()
        lua.execute("""
            DRE.db.profile.challengeSystem.sendWhisper = true
            assert(DRE:StartActualGame('Alice',100,0))
            DRE:CHAT_MSG_SYSTEM('CHAT_MSG_SYSTEM','Me rolls 50 (1-100)')
            DRE:CHAT_MSG_SYSTEM('CHAT_MSG_SYSTEM','Alice rolls 10 (1-99)')
            assert(#sent == 1 and sent[1][4] == 'Alice' and sent[1][1]:find('/roll 50.',1,true))
            DRE:CHAT_MSG_SYSTEM('CHAT_MSG_SYSTEM','Alice rolls 10 (1-50)')
            assert(DRE.gameState.currentRoll == 10 and DRE.gameState.playerTurn)
            DRE:CancelCurrentGame()
            local total = #sent
            assert(DRE:StartActualGame('Me',100,0))
            DRE:CHAT_MSG_SYSTEM('CHAT_MSG_SYSTEM','Me rolls 10 (1-99)')
            assert(#sent == total and DRE.gameState.currentRoll == 100)
        """)

    def test_switching_opponents_does_not_reset_their_cooldowns(self):
        lua = runtime()
        lua.execute("""
            DRE.db.profile.challengeSystem.sendWhisper = true
            local function mistake(target)
                assert(DRE:StartActualGame(target,100,0))
                DRE:HandleGameRoll('Me',50,100)
                DRE:HandleGameRoll(target,20,99)
                DRE:CancelCurrentGame()
            end
            mistake('Alice-LocalRealm')
            clock = clock + 1
            mistake('Bob')
            clock = clock + 1
            mistake('Alice')
            assert(#sent == 2 and sent[1][4] == 'Alice' and sent[2][4] == 'Bob')
            mistake('Alice-OtherRealm')
            assert(#sent == 3 and sent[3][4] == 'Alice-OtherRealm')
            clock = clock + 3
            mistake('Alice')
            assert(#sent == 4 and sent[4][4] == 'Alice')
            clock = clock + 5
            mistake('Bob')
            local count = 0
            for name in pairs(DRE.rollReminderTimes) do count = count+1; assert(name == 'Bob') end
            assert(count == 1)
        """)

    def test_buffered_wrong_then_correct_roll_does_not_send_outdated_reminder(self):
        for mode in ('classic', 'highRoller'):
            with self.subTest(mode=mode):
                host, guest = timing.client(), timing.client(True)
                host.lua.execute("assert(DRE:InviteToDuel('Alice Jones',100,0,false,{mode=...}))", mode)
                timing.relay(host, guest)
                guest.check("click(DRE.dialogWindow.acceptButton)")
                timing.relay(host, guest)
                second_max, third_max = (100, 100) if mode == 'highRoller' else (50, 30)
                for client in (host, guest):
                    client.lua.execute("""
                        local secondMax, thirdMax = ...
                        roll('Me Smith',50,100)
                        roll('Alice Jones',30,secondMax)
                        roll('Me Smith',6,99)
                        roll('Me Smith',20,thirdMax)
                    """, second_max, third_max)
                guest.check("assert(DRE.acceptedChallenge and not DRE.gameState)")
                timing.relay(host, guest)
                guest.check("""
                    assert(DRE.gameState.playerTurn and DRE.gameState.suspiciousRollCount == 1)
                    assert(#sent == 0 and not DRE.rollReminderTimes)
                    roll('Alice Jones',DRE.gameState.mode == 'highRoller' and 80 or 10,DRE.gameState.currentRoll)
                    roll('Me Smith',6,99)
                    assert(#sent == 1 and sent[1][4] == 'Me Smith')
                """)

    def test_rolloff_winner_gets_guidance_for_a_starting_range_of_one(self):
        self.lua.execute("""
            prefs.classicWhisperRollOff = true
            challenge(); timer(3)()
            roll('Alice Jones',88,100)
            roll('Me Smith',77,100)
            local game = DRE.gameState
            local count = #sent
            assert(game.awaitingOpeningRoll and not game.playerTurn)
            roll('Alice Jones',1,1)
            roll('Alice Jones',1,1)
            assert(#sent == count+1 and sent[#sent][1]:find('starting number of at least 2',1,true))
            assert(game.awaitingOpeningRoll and game.suspiciousRollCount == 0)
            roll('Alice Jones',2,2)
            assert(not game.awaitingOpeningRoll and game.initialRoll == 2 and game.currentRoll == 2 and game.playerTurn)
            noRecord()
        """)
