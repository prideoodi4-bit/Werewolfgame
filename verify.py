"""Static regression checks for the applied patch; does not simulate Telegram or run C#."""
import pathlib, re, sys, xml.etree.ElementTree as ET
root = pathlib.Path(sys.argv[1] if len(sys.argv)>1 else '.')/'Werewolf for Telegram'
checks=0
def check(cond, label):
    global checks
    if not cond: raise AssertionError(label)
    checks += 1
    print('PASS:', label)
def read(f): return (root/f).read_text(encoding='utf-8-sig')
def locale(f): return {k.attrib['key']: [v.text or '' for v in k.findall('value')] for k in ET.parse(root/'Languages'/f).getroot().findall('string')}
en, iq = locale('English.xml'), locale('Iraqi.xml')
check(set(en)==set(iq), f'all {len(en)} unique master keys present')
def slots(v): return set(re.findall(r'\{(\d+)(?:[^}]*)\}',v))
bad=[]
for k, values in iq.items():
    expected=set().union(*(slots(v) for v in en[k]))
    for v in values:
        if not v.strip() or slots(v)!=expected: bad.append(k)
check(not bad, f'{sum(map(len,iq.values()))} nonempty variants with expected placeholder sets')
events=(pathlib.Path(__file__).resolve().parent/'variant-events.txt').read_text().splitlines()
check(len(events)==68 and len(set(events))==68,'68 distinct configured gameplay event keys')
check(all(len(iq[k])==5 and len(set(iq[k]))==5 for k in events),'exactly five distinct variants for every configured event (340 phrases)')
check(all(k in events for k in ['PlayerStartedGame','PlayerStartedChaosGame','PlayerJoined','HaveJoined','NightTime','DayTime','DefaultEaten','LynchTime','LynchKill','Flee','WolfWins','WolvesWin','VillageWins']),'all user-requested main event categories covered')
c='Werewolf Control/'
n='Werewolf Node/'
control, node, game = read(c+'Helpers/Bot.cs'),read(n+'Program.cs'),read(n+'Werewolf.cs')
for f in (c,n):
    check('public int? MessageThreadId' in read(f+'Models/GameInfo.cs'),f+'wire game snapshot includes topic')
    for cls in ['GameStartInfo','GameEndInfo','ForceStartInfo','PlayerListRequestInfo','PlayerFleeInfo','LoadLangInfo','PlayerSmiteInfo','SkipVoteInfo','GameKillInfo','ExtendTimeInfo','JoinButtonRequestInfo']:
        data=read(f+'Models/TcpInfoClasses.cs')
        match=re.search(r'public class '+cls+r'\s*\{(.*?)(?=\n    \})',data,re.S)
        check(match and 'MessageThreadId' in match[1],f+cls+' carries topic')
lookups=re.findall(r'x\.ChatId == (\w+)\.GroupId([^;\n]*)', node)
check(len(lookups)==10 and all('x.MessageThreadId == '+v+'.MessageThreadId' in tail for v,tail in lookups),'all ten node group-ID lookups scoped to topic')
check('x.ChatId == gsi.Chat.Id && x.MessageThreadId == gsi.MessageThreadId' in node,'node start duplicate check scoped to topic')
check('GameId = game.Id;' in game and 'GameId = db.Games.Where' not in game,'persisted game identity comes from actual inserted record')
check('id == game.ChatId ? game.MessageThreadId : null' in node,'game text routes to topic; private target omits topic')
direct=re.findall(r'Program\.Bot\.Send(?:TextMessage|Document)Async\(\s*chatId: (?:ChatId|chatid),([^;]*);',game)
check(len(direct)==4 and all('messageThreadId: MessageThreadId' in s for s in direct),'all four remaining direct game text sends specify topic')
check('SendMediaWithText(FirstMessage, GetRandomImage(StartGame), ChatId, _joinButton)' in game and 'SendMediaWithText(FirstMessage, GetRandomImage(StartChaosGame), ChatId, _joinButton)' in game,'join events support configured media with their original join button')
check('int? threadId = id == ChatId ? MessageThreadId : null;' in game,'media carries game topic and omits topic for PM')
media=re.findall(r'Program\.Bot\.Send(?:Animation|Sticker|Document)Async\(chatId: id,([^;]*);',game)
check(len(media)==3 and all('messageThreadId: threadId' in call for call in media),'animations, stickers and documents use explicit game destination')
check('return await Program.Send(text, id, customMenu: menu, game: this, preview: false);' in game,'media fallback keeps exact original game context')
check('WW_MEDIA_CONFIG' in game and 'MediaList(media, nameof(StartGame))' in game and 'StartGame = Settings.StartGame.ToList()' not in game,'media is opt-in through owner configuration, without upstream default IDs')
check('input == null || input.Count == 0 ? null' in game,'empty media list does not crash game')
import json
config=json.loads((pathlib.Path(__file__).resolve().parent/'media.example.json').read_text())
check(len(config)==14 and all(isinstance(v,list) and not v for v in config.values()),'14 supported media slots, no embedded asset or upstream ID')
check('GameBalancing.Balance(roleflags, Players.Count' in game,'original role balancing invocation retained')
check('GetLocaleString("PlayerJoined", names.Trim()' in game and 'AnnounceJoinedPlayers();' in game and 'GetLocaleString("HaveJoined", names' in game,'single and batched join announcements are actually enqueued')
check('Program.R.Next(values.Count())' in game,'game locale chooser selects among variants')
# This matrix verifies the intended routing model, not a running Telegram client.
def topic(is_forum, thread):
    return thread if is_forum and thread is not None and thread > 1 else None
def target_thread(game_chat, thread, destination):
    return thread if game_chat==destination else None
routes=[(False,None,-100,-100,None),(False,42,-100,-100,None),
        (True,None,-100,-100,None),(True,1,-100,-100,None),
        (True,17,-100,-100,17),(True,23,-100,-100,23),
        (True,17,-100,12345,None)]
check(all(target_thread(chat,topic(f,t),dest)==expected for f,t,chat,dest,expected in routes),
      'routing model: normal group, reply thread, General, two separate topics, private chat')
check(len({(-100,topic(True,17)),(-100,topic(True,23)),(-100,topic(True,None)),(-101,topic(False,None))})==4,
      'routing model: group/topic identity separation')
check('TopicOf(Message message)' in control and 'message.MessageThreadId > 1' in control and 'message.Chat.IsForum' in control,'normal chat and General normalization')
check('chatId == message.Chat.Id ? TopicOf(message) : null' in control,'control context cannot attach thread to PM')
check('g.GroupId == id && g.MessageThreadId == messageThreadId' in control,'control group/topic lookup')
check('inheritTopic: false' in control,'node shutdown messages use explicit stored route')
check('query.Message.Chat.Id != ChatId' in game and '!= MessageThreadId)) return;' in game,'group callbacks checked against topic')
check('game.RemovePlayer(update);' in read(c+'Commands/GameCommands.cs') and 'game.Users.Contains(update.Message.From.Id)' in read(c+'Commands/GameCommands.cs'),'flee checks membership in selected topic')
check('Settings.ErrorGroup) { Console.Error.WriteLine' in control and 'id == ErrorGroup' in node,'upstream error destinations disabled')
check('WW_DEV_IDS' in read(c+'Helpers/UpdateHelper.cs'),'developer IDs must be explicitly configured')
check('IPAddress.Loopback' in read(c+'Helpers/TCP.cs'),'TCP services bound to localhost')
print(f'PASS: {checks} static checks. No C# build, live Telegram testing, concurrency testing or SQL execution performed.')
