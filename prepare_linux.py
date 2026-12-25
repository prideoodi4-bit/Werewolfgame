#!/usr/bin/env python3
"""Apply Linux hosting changes after the Iraqi/topics patch."""
import sys, re
from pathlib import Path
import xml.etree.ElementTree as E
root=Path(sys.argv[1])
base=root/'Werewolf for Telegram'
ns={'m':'http://schemas.microsoft.com/developer/msbuild/2003'}
def edit(path, fn):
    p=base/path; s=p.read_text(encoding='utf-8-sig'); n=fn(s)
    if n==s: raise ValueError(f'No change: {path}')
    p.write_text(n,encoding='utf-8')
def swap(s,a,b):
    if a not in s: raise ValueError(f'Missing {a}')
    return s.replace(a,b)
def paths(s):
    s=re.sub(r'#if DEBUG\s+internal static string LanguageDirectory.*?#endif', 'internal static string LanguageDirectory => "/app/Languages";',s,flags=re.S)
    s=re.sub(r'internal static string TempLanguageDirectory => [^;]+;', 'internal static string TempLanguageDirectory => "/app/TempLanguageFiles";', s)
    s=s.replace('Path.Combine(RootDirectory, "..\\\\Logs\\\\")','"/app/Logs"')
    s=re.sub(r'Path.Combine\((?:Bot\.)?RootDirectory, "\.\.\\\\Logs\\\\([^"]+)"\)',r'Path.Combine("/app/Logs", "\1")',s)
    return s
def token(s,var):
    return re.sub(r'var key =\s*RegistryKey\.OpenBaseKey.*?\s*#endif',f'{var} = Environment.GetEnvironmentVariable("WW_BOT_TOKEN") ?? throw new InvalidOperationException("WW_BOT_TOKEN required");',s,count=1,flags=re.S)
edit('Werewolf Control/Helpers/Bot.cs',lambda s: token(paths(s),'TelegramAPIKey').replace('Process.Start(Assembly.GetExecutingAssembly().Location);','Environment.Exit(5);'))
edit('Werewolf Node/Program.cs',lambda s:token(paths(s),'APIToken'))
edit('Werewolf Control/Helpers/RegHelper.cs',lambda s:re.sub(r'private static RegistryKey _key = .*?;','',s).replace('_key.GetValue(key, "").ToString()','Environment.GetEnvironmentVariable("WW_" + key) ?? ""'))
edit('Database/RegHelper.cs',lambda s:re.sub(r'private static RegistryKey _key = .*?;','',s).replace('_key.GetValue(key, "").ToString()','Environment.GetEnvironmentVariable("WW_" + key) ?? ""'))
edit('Database/WerewolfModel.Context.cs',lambda s:re.sub(r': base\(RegistryKey[^\n]+', ': base(new System.Data.Entity.Core.EntityClient.EntityConnectionStringBuilder { Metadata = "res://Database/WerewolfModel.csdl|res://Database/WerewolfModel.ssdl|res://Database/WerewolfModel.msl", Provider = "System.Data.SqlClient", ProviderConnectionString = Environment.GetEnvironmentVariable("WW_SQL_CONNECTION") ?? throw new InvalidOperationException("WW_SQL_CONNECTION required") }.ConnectionString)',s))
def control(s):
    s=paths(s); s=re.sub(r'new PerformanceCounter\("Processor", "% Processor Time", "_Total"\)', 'null',s)
    s=re.sub(r'if \(Process.GetProcessesByName\(Process.GetCurrentProcess\(\).ProcessName\).Length > 1\)\s*\{\s*Environment.Exit\(2\);\s*\}', '',s)
    s=s.replace('#if !DEBUG','#if !DEBUG && !RAILWAY')
    s=s.replace('Console.CursorTop = 0;','').replace('Console.CursorLeft = 0;','').replace('Console.WindowWidth','80')
    s=s.replace('Console.WriteLine(msg);','if (DateTime.UtcNow.Second % 30 == 0) Console.WriteLine(msg);')
    s=s.replace('internal static void NewNode()\n        {','internal static void NewNode()\n        {\n#if RAILWAY\n            throw new NotSupportedException("Railway uses one supervised node");\n#else').replace('Process.Start(currentChoice.Path);','Process.Start(currentChoice.Path);\n#endif')
    return s
edit('Werewolf Control/Program.cs',control)
# Prevent direct developer updater actions from launching legacy Windows helper.
edit('Werewolf Control/Handlers/UpdateHandler.cs',lambda s:s.replace('Updater.DoUpdate(query);','throw new NotSupportedException("Deploy through GitHub");').replace('Updater.DoBuild(query);','throw new NotSupportedException("Deploy through GitHub");'))
edit('Werewolf Control/Commands/DevCommands.cs',lambda s:re.sub(r'Process.Start\(Path.Combine\(Bot.RootDirectory, "Resources\\\\update.exe"\), update.Message.Chat.Id.ToString\(\)\);','throw new NotSupportedException("Deploy through GitHub");',s))
# Repair legacy eager boolean checks and the Admin Int32 conceptual-model mismatch.
def fix_start_checks(s):
    s=swap(s,'if (command.GroupAdminOnly & !isAnonymousAdmin & !UpdateHelper.IsGroupAdmin(update) &\n                                        !UpdateHelper.Devs.Contains(update.Message.From.Id) &','if (command.GroupAdminOnly && !isAnonymousAdmin && !UpdateHelper.IsGroupAdmin(update) &&\n                                        !UpdateHelper.Devs.Contains(update.Message.From.Id) &&')
    # Record the failing command and stack location privately, without token/connection string.
    s=swap(s,'command.Method.Invoke(update, args);','''try { command.Method.Invoke(update, args); }
                                    catch (Exception failure)
                                    {
                                        var sqlError = failure;
                                        while (sqlError.InnerException != null) sqlError = sqlError.InnerException;
                                        System.Console.Error.WriteLine("Command failed: /" + command.Trigger + " (" + sqlError.GetType().Name + ")");
                                        if (sqlError is System.Data.SqlClient.SqlException se)
                                            System.Console.Error.WriteLine("SQL error " + se.Number + ", procedure " + se.Procedure + ", line " + se.LineNumber);
                                        System.Console.Error.WriteLine(failure.StackTrace);
                                        System.Console.Error.WriteLine(sqlError.StackTrace);
                                        throw;
                                    }''')
    return s
edit('Werewolf Control/Handlers/UpdateHandler.cs',fix_start_checks)
edit('Werewolf Control/Helpers/UpdateHelper.cs',lambda s:swap(s,'return db.Admins.Any(x => x.UserId == id);','''return db.Database.SqlQuery<int>(
                    "SELECT CASE WHEN EXISTS(SELECT 1 FROM dbo.Admin WHERE CONVERT(bigint, UserId) = @id) THEN 1 ELSE 0 END",
                    new System.Data.SqlClient.SqlParameter("@id", System.Data.SqlDbType.BigInt) { Value = id }).Single() == 1;'''))
# Log actual DB column type to diagnose any remaining 8115 errors without printing player IDs.
edit('Werewolf Control/Program.cs',lambda s:swap(s,'var count = db.GlobalBans.Count();','''var count = db.GlobalBans.Count();
                Console.WriteLine("DB Player.TelegramId type: " + db.Database.SqlQuery<string>(
                    "SELECT TYPE_NAME(system_type_id) FROM sys.columns WHERE object_id=OBJECT_ID(N'dbo.Player') AND name=N'TelegramId'").FirstOrDefault());'''))
# Block inherited destinations from the original bot. Sentinel is already handled by Send.
for d in ("Werewolf Control","Werewolf Node"):
    for path in (base/d).rglob("*.cs"):
        s=path.read_text(encoding="utf-8-sig")
        n=re.sub(r"(?<![0-9])-100[0-9]{8,}(?![0-9])", "-9223372036854775808", s)
        if n!=s: path.write_text(n,encoding="utf-8")
# Preserve exact Unicode nicknames: styled names are ordinary text in the
# player list, with a separate clickable @ marker instead of styling the
# nickname as a mention. Other messages and normal names are unchanged.
def player_list_name_extension(s):
    signature='public static string GetName(this IPlayer player, bool menu = false, bool dead = false)'
    s=swap(s,signature,signature[:-1]+', bool playerList = false)')
    anchor='            if (menu)\n                return name;'
    replacement=anchor+r"""

            if (playerList && HasStyledNameLetters(name))
            {
                // Keep the user's original characters intact, including
                // supplementary Unicode letters, and escape HTML only.
                return dead ? name.FormatHTML() :
                    name.FormatHTML() + $" <a href=\"tg://user?id={player.TeleUser.Id}\">@</a>";
            }"""
    s=swap(s,anchor,replacement)
    helper=r"""
        private static bool HasStyledNameLetters(string name)
        {
            for (int i = 0; i < name.Length; i++)
            {
                int cp = name[i];
                if (char.IsSurrogatePair(name, i))
                {
                    cp = char.ConvertToUtf32(name, i);
                    i++;
                }
                // Mathematical alphanumerics, letterlike symbols,
                // enclosed letters, fullwidth letters and small capitals.
                if ((cp >= 0x1D400 && cp <= 0x1D7FF) ||
                    (cp >= 0x2100 && cp <= 0x214F) ||
                    (cp >= 0x2460 && cp <= 0x24FF) ||
                    (cp >= 0xFF10 && cp <= 0xFF5A) ||
                    (cp >= 0x1D00 && cp <= 0x1DBF) ||
                    (cp >= 0x1F100 && cp <= 0x1F1FF) ||
                    (cp >= 0x0250 && cp <= 0x02AF))
                    return true;
            }
            return false;
        }

"""
    return swap(s,'        '+signature[:-1]+', bool playerList = false)',helper+'        '+signature[:-1]+', bool playerList = false)')
edit('Werewolf Node/Helpers/Extensions.cs',player_list_name_extension)
def player_list_mentions(s):
    a=s.index('        private void SendPlayerList(bool joining = false)')
    z=s.index('                        _playerListChanged = false;',a)
    original=s[a:z]
    section=swap(original,'p.GetName()', 'p.GetName(playerList: true)')
    section=swap(section,'p.GetName(dead: true)', 'p.GetName(dead: true, playerList: true)')
    section=swap(section,'p.GetName(dead: p.IsDead)', 'p.GetName(dead: p.IsDead, playerList: true)')
    return s[:a]+section+s[z:]
edit('Werewolf Node/Werewolf.cs',player_list_mentions)


# Forum death moderation: no group-wide restriction, delete only exact topic.
for d in ('Werewolf Control','Werewolf Node'):
    edit(d+'/Models/GameInfo.cs', lambda s: swap(s, 'public int? MessageThreadId { get; set; }',
        'public int? MessageThreadId { get; set; }\n        public bool IsForum { get; set; }\n        public bool UseTopicDeletion { get; set; }'))
edit('Werewolf Node/Werewolf.cs',lambda s: swap(s,'public int? MessageThreadId { get; private set; }','public int? MessageThreadId { get; private set; }\n        public bool IsForum { get; private set; }\n        public bool UseTopicDeletion { get; private set; }').replace('int? messageThreadId = null)\n        {\n            ChatId = chatid;', 'int? messageThreadId = null, bool isForum = false, bool useTopicDeletion = false)\n        {\n            IsForum = isForum;\n            UseTopicDeletion = useTopicDeletion;\n            ChatId = chatid;'))
def node_topic_state(s):
    s=swap(s,'gsi.GameMode, gsi.MessageThreadId);','gsi.GameMode, gsi.MessageThreadId, gsi.Chat.IsForum ?? false, (gsi.Chat.IsForum ?? false) || gsi.Chat.Type == ChatType.Group);')
    return swap(s,'MessageThreadId = g.MessageThreadId,','MessageThreadId = g.MessageThreadId,\n                                    IsForum = g.IsForum,\n                                    UseTopicDeletion = g.UseTopicDeletion,')
edit('Werewolf Node/Program.cs',node_topic_state)
def moderate_death(s):
    s=swap(s,'private static bool Enabled(long chat)','internal static bool Enabled(long chat)')
    s=swap(s,'private static Dictionary<long, bool> Overrides','private static volatile Dictionary<long, bool> Overrides')
    s=swap(s,'Overrides[m.Chat.Id] = parts[1] == "on";','var next = new Dictionary<long, bool>(Overrides);\n                        next[m.Chat.Id] = parts[1] == "on";\n                        Overrides = next;')
    s=swap(s,'&& Enabled(g.GroupId)).ToList();','&& Enabled(g.GroupId) && !g.IsForum && !g.UseTopicDeletion && !g.MessageThreadId.HasValue).ToList();')
    s=swap(s,'foreach (var k in PermissionKeys) perms[k] = lift;','foreach (var k in PermissionKeys) perms[k] = lift;\n            perms["can_react_to_messages"] = true;')
    s=swap(s,'if (string.IsNullOrEmpty(node) || games == null) return;','if (string.IsNullOrEmpty(node) || games == null) return;\n            TopicModeration.Observe(node, games);')
    s=swap(s,'if (node == null) return;','if (node == null) return;\n            TopicModeration.End(node, chat, topic);')
    s=swap(s,'if (q?.Data == null || !q.Data.StartsWith("deadmute|", StringComparison.Ordinal))','if (TopicModeration.TryCallback(q)) return true;\n            if (q?.Data == null || !q.Data.StartsWith("deadmute|", StringComparison.Ordinal))')
    return s.rstrip()[:-1]+'    // Topic-aware moderation is entirely independent of the restriction worker.\n    internal static class TopicModeration\n    {\n        private static readonly object Sync = new object();\n        private static readonly Dictionary<string, Entry> Entries = new Dictionary<string, Entry>();\n        private sealed class Entry\n        {\n            public long Chat, User;\n            public int? Topic;\n            public string Node, Game;\n            public bool DeleteMode, Forum, Exempt, WordsUsed;\n            public DateTime Seen, DeathObserved, WordsUntil;\n            public int Prompt;\n            public System.Threading.Tasks.Task<bool?> Admin;\n        }\n        private static string Key(string game, long user) => game + "|" + user.ToString(CultureInfo.InvariantCulture);\n        private static bool Active(Entry e) =>\n            Entries.TryGetValue(Key(e.Game, e.User), out var current) && current == e &&\n            e.Seen.AddSeconds(12) >= DateTime.UtcNow && DeadMute.Enabled(e.Chat);\n        private static async System.Threading.Tasks.Task<bool?> IsAdmin(long chat, long user)\n        {\n            try\n            {\n                var admins = await Bot.Api.GetChatAdministratorsAsync(chatId: chat).ConfigureAwait(false);\n                return admins.Any(x => x.User.Id == user);\n            }\n            catch { return null; } // Never delete an administrator\'s speech on an unknown result.\n        }\n        internal static void Observe(string node, IEnumerable<GameInfo> games)\n        {\n            var start = new List<Entry>();\n            var running = games.Where(g => g.State == GameState.Running && !string.IsNullOrEmpty(g.Guid)).ToList();\n            lock (Sync)\n            {\n                foreach (var pair in Entries.ToList())\n                {\n                    var e = pair.Value;\n                    if ((e.Node == node && !running.Any(g => g.Guid == e.Game && g.GroupId == e.Chat && g.MessageThreadId == e.Topic))\n                        || e.Seen.AddSeconds(12) < DateTime.UtcNow || !DeadMute.Enabled(e.Chat))\n                        Entries.Remove(pair.Key);\n                    else if (e.Node == node) e.Seen = DateTime.UtcNow;\n                }\n                foreach (var g in running.Where(g => DeadMute.Enabled(g.GroupId)))\n                foreach (long user in g.DeadUsers ?? new HashSet<long>())\n                {\n                    if (user <= 0) continue;\n                    string key = Key(g.Guid, user);\n                    if (Entries.ContainsKey(key)) continue;\n                    var e = new Entry { Chat = g.GroupId, Topic = g.MessageThreadId, Game = g.Guid, Node = node, User = user,\n                        Forum = g.IsForum, DeleteMode = g.UseTopicDeletion || g.MessageThreadId.HasValue,\n                        Seen = DateTime.UtcNow, DeathObserved = DateTime.UtcNow };\n                    e.Admin = IsAdmin(e.Chat, e.User);\n                    Entries.Add(key, e);\n                    start.Add(e);\n                }\n            }\n            foreach (var e in start) _ = Prepare(e);\n        }\n        internal static void End(string node, long chat, int? topic)\n        {\n            lock (Sync)\n                foreach (var pair in Entries.Where(p => p.Value.Node == node && p.Value.Chat == chat && p.Value.Topic == topic).ToList())\n                    Entries.Remove(pair.Key);\n        }\n        private static readonly string[] Prompts = {\n            "راحت عليك حبيبي 😂 شنو آخر حچي تحب تكوله للربع؟ رد على هاي الرسالة، عندك 30 ثانية.",\n            "عمت عينك، خلص دورك! عندك 30 ثانية تكتب آخر وصية للربع، رد هنا.",\n            "ها ولك متت! تريد تكول شي قبل لا تسد حلگك؟ رد خلال 30 ثانية.",\n            "خلصت وياك هالمرة، دز آخر حچي للربع برد على هاي الرسالة خلال 30 ثانية.",\n            "يلا عيني، آخر كلمة إلك قبل لا تروح. رد هنا خلال 30 ثانية."\n        };\n        private static int Choice(Entry e, int n) => (int)((ulong)e.User % (ulong)n);\n        private static async System.Threading.Tasks.Task Prepare(Entry e)\n        {\n            // Start the private prompt independently of the admin lookup/notice.\n            _ = Prompt(e);\n            if (!e.DeleteMode) return;\n            var admin = await e.Admin.ConfigureAwait(false);\n            lock (Sync) if (!Active(e)) return;\n            string prefix = "<a href=\\"tg://user?id=" + e.User + "\\">اللاعب</a>، ";\n            try\n            {\n                if (admin == true)\n                    await Bot.Send(prefix + "أدمن وعلى راسي، بس متت! لا تحچي لحد ما يخلص الكيم.", e.Chat, messageThreadId: e.Topic, inheritTopic: false);\n                else if (admin == false)\n                {\n                    var menu = new InlineKeyboardMarkup(new[] { InlineKeyboardButton.WithCallbackData("🔊 فك كتم اللاعب", "topicmute|" + e.Game + "|" + e.User) });\n                    await Bot.Send(prefix + "متت ولك 😂 حچيك ينمسح بهالقسم بس، والرياگشن مفتوح.", e.Chat,\n                        customMenu: menu, messageThreadId: e.Topic, inheritTopic: false);\n                }\n                else Console.Error.WriteLine("TopicMute: admin check failed; messages left intact");\n            }\n            catch { Console.Error.WriteLine("TopicMute: notice failed"); }\n        }\n        private static async System.Threading.Tasks.Task Prompt(Entry e)\n        {\n            try\n            {\n                lock (Sync) if (!Active(e)) return;\n                var p = await Bot.Api.SendTextMessageAsync(chatId: e.User, text: Prompts[Choice(e, Prompts.Length)] +\n                    "\\nإذا ما تريد، رد بـ تخطي.", replyMarkup: new ForceReplyMarkup()).ConfigureAwait(false);\n                lock (Sync)\n                {\n                    if (!Active(e)) return;\n                    e.Prompt = p.MessageId;\n                    e.WordsUntil = DateTime.UtcNow.AddSeconds(30);\n                }\n            }\n            catch { Console.Error.WriteLine("TopicMute: last-word prompt not delivered"); }\n        }\n        // Run before the game\'s update queue, spam detector and media filters.\n        internal static bool TryConsume(Message m)\n        {\n            if (m?.From == null || m.Chat == null) return false;\n            if (m.Chat.Type == ChatType.Private)\n            {\n                if (m.ReplyToMessage == null || m.Text == null) return false;\n                Entry e;\n                lock (Sync)\n                {\n                    e = Entries.Values.FirstOrDefault(x => x.User == m.From.Id && x.Prompt != 0 &&\n                        x.Prompt == m.ReplyToMessage.MessageId && !x.WordsUsed && x.WordsUntil >= DateTime.UtcNow && Active(x));\n                    if (e == null) return false;\n                    e.WordsUsed = true; // atomic claim, even if two replies arrive together\n                }\n                if (m.Text.Trim() != "تخطي" && m.Text.Trim() != "/skip")\n                    _ = PublishWords(e, m);\n                return true;\n            }\n            if (m.Chat.Type != ChatType.Group && m.Chat.Type != ChatType.Supergroup) return false;\n            Entry entry;\n            lock (Sync)\n            {\n                var topic = Bot.TopicOf(m);\n                entry = Entries.Values.FirstOrDefault(x => x.DeleteMode && x.Chat == m.Chat.Id && x.Topic == topic &&\n                    x.Forum == (m.Chat.IsForum ?? false) && x.User == m.From.Id && !x.Exempt && Active(x));\n                if (entry == null || m.Date.ToUniversalTime() < entry.DeathObserved.AddSeconds(-2)) return false;\n                if (entry.Admin.IsCompleted && entry.Admin.Status == System.Threading.Tasks.TaskStatus.RanToCompletion && entry.Admin.Result != false) return false;\n            }\n            _ = Delete(entry, m);\n            return true;\n        }\n        private static async System.Threading.Tasks.Task Delete(Entry e, Message m)\n        {\n            try\n            {\n                if (await e.Admin.ConfigureAwait(false) != false) return;\n                lock (Sync) if (!Active(e) || e.Exempt) return;\n                await Bot.Api.DeleteMessageAsync(chatId: m.Chat.Id, messageId: m.MessageId).ConfigureAwait(false);\n            }\n            catch { Console.Error.WriteLine("TopicMute: delete failed (check delete-message permission or Telegram rate limit)"); }\n        }\n        private static async System.Threading.Tasks.Task PublishWords(Entry e, Message m)\n        {\n            try\n            {\n                lock (Sync) if (!Active(e)) return;\n                var name = (m.From.FirstName + " " + m.From.LastName).Trim().FormatHTML();\n                var text = m.Text;\n                if (text.Length > 1000)\n                {\n                    int length = 1000;\n                    if (char.IsHighSurrogate(text[length - 1])) length--;\n                    text = text.Substring(0, length);\n                }\n                await Bot.Send("🪦 آخر حچي لـ " + name + ":\\n" + text.FormatHTML(), e.Chat,\n                    messageThreadId: e.Topic, inheritTopic: false).ConfigureAwait(false);\n            }\n            catch { Console.Error.WriteLine("TopicMute: last words not posted; never routed elsewhere"); }\n        }\n        internal static bool TryCallback(CallbackQuery q)\n        {\n            if (q?.Data == null || !q.Data.StartsWith("topicmute|", StringComparison.Ordinal)) return false;\n            _ = UnmuteAsync(q);\n            return true;\n        }\n        private static async System.Threading.Tasks.Task UnmuteAsync(CallbackQuery q)\n        {\n            string reply = "ما گدرت أفك الكتم.";\n            try\n            {\n                var p = q.Data.Split(\'|\');\n                if (q.Message != null && p.Length == 3 && long.TryParse(p[2], out var user) &&\n                    await IsAdmin(q.Message.Chat.Id, q.From.Id).ConfigureAwait(false) == true)\n                {\n                    lock (Sync)\n                    {\n                        if (Entries.TryGetValue(Key(p[1], user), out var e) && Active(e) &&\n                            e.DeleteMode && e.Chat == q.Message.Chat.Id && e.Topic == Bot.TopicOf(q.Message))\n                        {\n                            e.Exempt = true;\n                            reply = "تمام، فكيت كتمه بهالقسم.";\n                        }\n                        else reply = "هالكتم خلص أو مو تابع لهالكيم.";\n                    }\n                }\n                else reply = "بس أدمن الكروب يگدر يفك الكتم.";\n            }\n            catch { }\n            try { await Bot.Api.AnswerCallbackQueryAsync(q.Id, reply, showAlert: true).ConfigureAwait(false); } catch { }\n        }\n    }\n'+"\n}\n"
edit('Werewolf Control/Helpers/DeadMute.cs',moderate_death)
def moderate_fast(s):
    s=swap(s,'AllowedUpdates = new[] { UpdateType.Message,','AllowedUpdates = new[] { UpdateType.Message, UpdateType.EditedMessage,')
    s=swap(s,'foreach (var update in updates)\n                        {','foreach (var update in dispatchUpdates)\n                        {')
    s=swap(s,'MessagesReceived += updates.Length;','MessagesReceived += updates.Length;\n                    // Start deletion before the regular update handlers, even for photos,\n                    // stickers, captions and edits. Reactions are not message updates.\n                    var dispatchUpdates = updates.Where(u => !TopicModeration.TryConsume(u.Message ?? u.EditedMessage)).ToArray();')
    return s
edit('Werewolf Control/Helpers/Bot.cs',moderate_fast)


# General player-list display: no nickname depends on its glyphs being rendered
# as a Telegram mention. Keep original text, add a separate readable fallback
# for unusual characters, and link the actual immutable Telegram ID.
import unicodedata, json
def universal_names(s):
    def basic(c):
        return c.isascii() and (c.isalnum() or c in " ._-()[]'!+&") or (
            0x0600<=ord(c)<=0x06FF or 0x0750<=ord(c)<=0x077F or 0x08A0<=ord(c)<=0x08FF
        ) and unicodedata.category(c)[0] in "LMN"
    mp={}
    # Unicode compatibility and decomposed Latin/Arabic letters (including
    # mathematical styles across planes) are calculated by Python at build time.
    for cp in range(0x110000):
        c=chr(cp)
        if unicodedata.category(c)[0] not in "LMNS": continue
        v=unicodedata.normalize("NFKC",c)
        if v!=c and 0<len(v)<=12 and all(basic(ch) for ch in v) and any(x.isalnum() for x in v):
            mp[cp]=v
        elif cp<0x250 and not basic(c):
            v="".join(x for x in unicodedata.normalize("NFKD",c) if not unicodedata.combining(x))
            if 0<len(v)<=4 and all(basic(x) for x in v) and any(x.isalnum() for x in v): mp[cp]=v
    for c,v in zip("ᴀʙᴄᴅᴇғɢʜɪᴊᴋʟᴍɴᴏᴘꞯʀꜱᴛᴜᴠᴡʏᴢ","ABCDEFGHIJKLMNOPQRSTUVWXYZ".replace("X","")):
        mp[ord(c)]=v
    rows="\n".join("            { 0x%X, %s },"%(cp,json.dumps(value,ensure_ascii=True)) for cp,value in sorted(mp.items()))
    helper=r"""
        private static readonly Dictionary<int, string> ReadableLetters = new Dictionary<int, string>
        {
__READABLE_ROWS__
        };

        private static bool IsBasicNameChar(char c)
        {
            if (c <= 127) return char.IsLetterOrDigit(c) || " ._-()[]'!+&".IndexOf(c) >= 0;
            return ((c >= '\u0600' && c <= '\u06FF') || (c >= '\u0750' && c <= '\u077F') ||
                (c >= '\u08A0' && c <= '\u08FF')) &&
                (char.IsLetterOrDigit(c) ||
                char.GetUnicodeCategory(c) == System.Globalization.UnicodeCategory.NonSpacingMark ||
                char.GetUnicodeCategory(c) == System.Globalization.UnicodeCategory.SpacingCombiningMark);
        }

        private static string CleanListText(string input)
        {
            var output = new System.Text.StringBuilder();
            input = input ?? "";
            for (int i = 0; i < input.Length;)
            {
                int length = char.IsSurrogatePair(input, i) ? 2 : 1;
                if (length == 1 && char.IsSurrogate(input[i])) { i++; continue; }
                int cp = length == 2 ? char.ConvertToUtf32(input, i) : input[i];
                var category = System.Globalization.CharUnicodeInfo.GetUnicodeCategory(input, i);
                string part = input.Substring(i, length);
                i += length;
                if (cp == 0x2800 || cp == 0x3164 || cp == 0xFFA0 || cp == 0x115F || cp == 0x1160 ||
                    category == System.Globalization.UnicodeCategory.Control ||
                    category == System.Globalization.UnicodeCategory.LineSeparator ||
                    category == System.Globalization.UnicodeCategory.ParagraphSeparator)
                { output.Append(' '); continue; }
                if (category == System.Globalization.UnicodeCategory.Format && cp != 0x200C && cp != 0x200D &&
                    !(cp >= 0xE0020 && cp <= 0xE007F)) continue;
                output.Append(part);
            }
            return output.ToString().Trim();
        }

        private static string PlainFallback(string raw, IPlayer player)
        {
            var basic = new System.Text.StringBuilder();
            bool unrecognizedLetter = false;
            raw = CleanListText(raw);
            for (int i = 0; i < raw.Length;)
            {
                int length = char.IsSurrogatePair(raw, i) ? 2 : 1;
                int cp = length == 2 ? char.ConvertToUtf32(raw, i) : raw[i];
                var cat = System.Globalization.CharUnicodeInfo.GetUnicodeCategory(raw, i);
                char c = raw[i]; i += length;
                if (length == 1 && IsBasicNameChar(c)) { basic.Append(c); continue; }
                if (ReadableLetters.TryGetValue(cp, out var value)) { basic.Append(value); continue; }
                if (cat == System.Globalization.UnicodeCategory.SpaceSeparator) { basic.Append(' '); continue; }
                if (cat == System.Globalization.UnicodeCategory.UppercaseLetter || cat == System.Globalization.UnicodeCategory.LowercaseLetter ||
                    cat == System.Globalization.UnicodeCategory.OtherLetter || cat == System.Globalization.UnicodeCategory.ModifierLetter ||
                    cat == System.Globalization.UnicodeCategory.TitlecaseLetter || cat == System.Globalization.UnicodeCategory.DecimalDigitNumber)
                    unrecognizedLetter = true;
            }
            string alias = basic.ToString().Trim();
            if (!unrecognizedLetter && alias.Any(char.IsLetterOrDigit))
                return alias;
            string username = player.TeleUser?.Username;
            if (!string.IsNullOrWhiteSpace(username))
                return "@" + username.TrimStart('@');
            return "لاعب " + (player.TeleUser?.Id ?? player.Id).ToString(System.Globalization.CultureInfo.InvariantCulture);
        }

        private static string ListTextLimit(string s, int limit)
        {
            if (s.Length <= limit) return s;
            int n = limit - 1;
            if (char.IsHighSurrogate(s[n - 1])) n--;
            return s.Substring(0,n) + "…";
        }

        private static string UniversalListName(IPlayer player, string decorated, bool dead)
        {
            string original = CleanListText(decorated);
            string raw = CleanListText(player.Name);
            string alias = PlainFallback(raw, player);
            // Standalone readable text comes FIRST. It is never wrapped in a link.
            // Even if a Telegram client cannot render the original glyphs, the
            // readable alias (or ultimately the ID) still remains in the list.
            string display;
            if (raw.Length == 0 || original.Length == 0)
                display = ListTextLimit(alias, 48).FormatHTML();
            else if (raw.All(IsBasicNameChar) && raw.Any(char.IsLetterOrDigit))
                display = ListTextLimit(original, 64).FormatHTML();
            else
                display = ListTextLimit(alias, 32).FormatHTML() + " | " + ListTextLimit(original, 48).FormatHTML();
            if (dead) return display;
            long id = player.TeleUser?.Id ?? player.Id;
            return display + $" <a href=\"tg://user?id={id}\">@</a>";
        }

""".replace("__READABLE_ROWS__",rows)
    a=s.index('        private static bool HasStyledNameLetters(string name)')
    z=s.index('        public static string GetName(this IPlayer player',a)
    s=s[:a]+helper+s[z:]
    a=s.index('            if (playerList && HasStyledNameLetters(name))')
    z=s.index('            //if (!String.IsNullOrEmpty(player.TeleUser.Username))',a)
    s=s[:a]+'            if (playerList)\n                return UniversalListName(player, name, dead);\n'+s[z:]
    return s
edit('Werewolf Node/Helpers/Extensions.cs',universal_names)


# Final language labels, without changing the role enums or game rules.
def final_iraqi(s):
    pairs=[("ابن الديرة","القروي"),("ابن ديرة","قروي"),("ابن قرية","قروي"),
        ("شيخ الديرة","الشيخ الحكيم"),("منوّم الديرة","المنوّم"),("قارئ الغيب","المخمّن"),
        ("الكاهن","المخمّن"),("بالديرة","بالقرية"),("للديرة","للقرية"),
        ("الديرة","القرية"),("بديرة","بقرية"),("ديرتنا","قريتنا"),("ديرتكم","قريتكم"),
        ("ديرتك","قريتك"),("ديرة","قرية")]
    for a,b in pairs: s=s.replace(a,b)
    return s
edit('Languages/Iraqi.xml',final_iraqi)
# The original nickname is shown first, and only a distinct readable alias
# appears in parentheses. Normal names and the readable alias are clickable.
def final_names(s):
    a=s.index('        private static string UniversalListName(')
    z=s.index('        public static string GetName(this IPlayer',a)
    method=r"""
        private static string UniversalListName(IPlayer player, string decorated, bool dead)
        {
            string original = CleanListText(decorated);
            string raw = CleanListText(player.Name);
            string alias = PlainFallback(raw, player);
            long id = player.TeleUser?.Id ?? player.Id;
            string originalText = ListTextLimit(original, 48).FormatHTML();
            string aliasText = ListTextLimit(alias, 32).FormatHTML();
            // The readable text is a separate mention so a client which cannot
            // display the original glyphs can still show and open the account.
            string Link(string text) => $"<a href=\"tg://user?id={id}\">{text}</a>";
            if (raw.Length == 0 || original.Length == 0)
                return Link(aliasText);
            if (raw.All(IsBasicNameChar) && raw.Any(char.IsLetterOrDigit))
                return Link(ListTextLimit(original,64).FormatHTML());
            if (string.Equals(raw,alias,StringComparison.Ordinal))
                return Link(originalText);
            return originalText + " (" + Link(aliasText) + ")";
        }

"""
    return s[:a]+method+s[z:]
edit('Werewolf Node/Helpers/Extensions.cs',final_names)
# Deterministic row selection when older databases already have duplicate group
# rows. Do not delete them or change historical foreign keys.
for folder in ('Werewolf Control','Werewolf Node'):
    for p in (base/folder).rglob('*.cs'):
        s=p.read_text(encoding='utf-8-sig')
        n=re.sub(r'\b(db|DB)\.Groups\.FirstOrDefault\(x => x\.GroupId ==',r'\1.Groups.OrderBy(wwSettingsRow => wwSettingsRow.Id).FirstOrDefault(x => x.GroupId ==',s)
        if n!=s: p.write_text(n,encoding='utf-8')
# Save before any success response or fresh settings-menu query. Serialize
# group settings callbacks on a bounded set of locks; verify SQL read-back.
def persist_config(s):
    signature='        internal static void HandleCallback(CallbackQuery query)'
    helpers=r"""
        private static readonly object[] ConfigSaveLocks = Enumerable.Range(0, 64).Select(_ => new object()).ToArray();
        private static void SaveGroupConfig(WWContext db, Group g)
        {
            var expected = new { g.DayTime, g.NightTime, g.LynchTime, g.MaxPlayers, g.MaxExtend,
                g.Mode, g.ShowRolesEnd, g.Flags, g.RoleFlags, g.Language };
            db.SaveChanges();
            db.Entry(g).Reload();
            var actual = new { g.DayTime, g.NightTime, g.LynchTime, g.MaxPlayers, g.MaxExtend,
                g.Mode, g.ShowRolesEnd, g.Flags, g.RoleFlags, g.Language };
            if (!expected.Equals(actual))
                throw new InvalidOperationException("الإعداد ما انحفظ بقاعدة البيانات، جرّب مرة ثانية.");
            Console.WriteLine("Group config saved and verified in SQL");
        }

"""
    s=swap(s,signature,helpers+signature)
    s=swap(s,'try { HandleCallbackCore(query); }',"try\n            {\n                var parts = query?.Data?.Split('|');\n                if (parts != null && parts.Length > 1 && long.TryParse(parts[1], out long chat) && chat < 0)\n                {\n                    lock (ConfigSaveLocks[(int)((ulong)chat % (ulong)ConfigSaveLocks.Length)]) HandleCallbackCore(query);\n                }\n                else HandleCallbackCore(query);\n            }")
    # In each config setter, move the save up ahead of Telegram confirmation.
    for command in ('setmaxplayer','setmode','setendroles','setday','setnight','setlynch','setmaxextend'):
        pattern=r'(?ms)^([ \t]*case "'+command+r'":.*?)(^[ \t]*case "|^\s*//case "|^\s*default:)'
        m=re.search(pattern,s); assert m,command
        section=m.group(1)
        assert section.count('DB.SaveChanges();')==1,command
        anchor='Bot.Api.AnswerCallbackQueryAsync('
        assert anchor in section,command
        section=section.replace('DB.SaveChanges();','').replace(anchor,'SaveGroupConfig(DB, grp);\n                            '+anchor,1)
        s=s[:m.start(1)]+section+s[m.end(1):]
    s=swap(s,'grp.RoleFlags = (long)disabledRoles;\n                            DB.SaveChanges();','grp.RoleFlags = (long)disabledRoles;\n                            SaveGroupConfig(DB, grp);')
    s=swap(s,'grp.Flags = (long)flags;\n                                command = command.Substring(3);','grp.Flags = (long)flags;\n                                SaveGroupConfig(DB, grp);\n                                command = command.Substring(3);')
    s=swap(s,'replyMarkup: GetConfigSubmenu(groupid, language, ConfigGroupAttribute.GetConfigGroup(command)));\n                                DB.SaveChanges();','replyMarkup: GetConfigSubmenu(groupid, language, ConfigGroupAttribute.GetConfigGroup(command)));')
    s=swap(s,'grp.Language = defaultfile.FileName;\n                                DB.SaveChanges();','grp.Language = defaultfile.FileName;\n                                SaveGroupConfig(DB, grp);\n                                menu = GetConfigSubmenu(grp.GroupId, language, ConfigGroup.GroupSettings);')
    s=swap(s,'grp.RemoveFlag(GroupConfig.RandomLangVariant);\n                                    //check','grp.RemoveFlag(GroupConfig.RandomLangVariant);\n                                    SaveGroupConfig(DB, grp);\n                                    //check')
    # Validate saved roles before the success callback.
    s=swap(s,'Bot.ReplyToCallback(query, GetLocaleString("RoleConfigValid", language), false, true);','')
    s=swap(s,'Bot.ReplyToCallback(query, GetLocaleString("RoleConfigInvalid", language), false, true);','')
    a=s.index('case "validateroles":'); z=s.index('                        default:',a)
    section=s[a:z]
    section=swap(section,'SaveGroupConfig(DB, grp);','SaveGroupConfig(DB, grp);\n                            Bot.ReplyToCallback(query, GetLocaleString(valid ? "RoleConfigValid" : "RoleConfigInvalid", language), false, true);')
    s=s[:a]+section+s[z:]
    return s
edit('Werewolf Control/Handlers/UpdateHandler.cs',persist_config)
# A nonvalidated role configuration is persisted, but must not silently be
# ignored by the original balancer (which intentionally checks VALID).
edit('Werewolf Control/Commands/Helpers.cs',lambda s: swap(s,'            //no game found, start one','            var configuredRoles = (IRole)(grp.RoleFlags ?? 0);\n            if (configuredRoles != IRole.None && !configuredRoles.HasFlag(IRole.VALID))\n            {\n                Send("إعدادات الأدوار محفوظة، بس لازم الأدمن يدوس زر التحقق بالأدوار قبل لا نبدي كيم جديد.", update.Message.Chat.Id);\n                return;\n            }\n            //no game found, start one'))
# Game report: record the choices after validation, actual tally votes,
# resolved kills, and selected verified outcomes. Publish only after game end.
def game_report_patch(s):
    s=swap(s,'        private bool DoGameEnd(ITeam team)','        private sealed class ReportEvent\n        {\n            public int Day;\n            public GameTime Phase;\n            public string Text;\n        }\n        private readonly object ReportGate = new object();\n        private readonly List<ReportEvent> ReportEvents = new List<ReportEvent>();\n        private readonly HashSet<string> ReportDeaths = new HashSet<string>();\n        private readonly Dictionary<long, int> ReportScores = new Dictionary<long, int>();\n        private bool ReportPublished;\n        private string ReportName(IPlayer p)\n        {\n            if (p == null) return "لاعب غير معروف";\n            try { return p.GetName(playerList: true); } catch { return "لاعب " + p.Id; }\n        }\n        private string ReportRole(IRole role)\n        {\n            try { return GetLocaleString(role.ToString()); }\n            catch { return role.ToString().FormatHTML(); }\n        }\n        private string ReportActor(IPlayer p) => ReportName(p) + " (" + ReportRole(p.PlayerRole) + ")";\n        private void ReportAdd(string text)\n        {\n            lock (ReportGate)\n                if (!ReportPublished) ReportEvents.Add(new ReportEvent { Day = Math.Max(1, GameDay), Phase = Time, Text = text });\n        }\n        private void ReportScore(IPlayer p, int delta)\n        {\n            if (p == null) return;\n            lock (ReportGate)\n            {\n                ReportScores.TryGetValue(p.Id, out int total);\n                ReportScores[p.Id] = total + delta;\n            }\n        }\n        private int ReportTeamAction(IPlayer actor, IPlayer target)\n        {\n            if (actor == null || target == null || actor.Id == target.Id) return 0;\n            if (actor.Team != ITeam.Village && actor.Team != ITeam.Wolf && actor.Team != ITeam.Cult) return 0;\n            return actor.Team == target.Team ? -2 : 1;\n        }\n        private void ReportChoice(IPlayer actor, IPlayer target, QuestionType q)\n        {\n            if (actor == null || target == null || q == QuestionType.Lynch) return;\n            string action;\n            switch (q)\n            {\n                case QuestionType.Kill: case QuestionType.Kill2: action = "اختار يهجم على"; break;\n                case QuestionType.Visit: action = "اختار يزور"; break;\n                case QuestionType.See: action = "اختار يكشف دور"; break;\n                case QuestionType.Detect: action = "اختار يحقق ويا"; break;\n                case QuestionType.Guard: action = "اختار يحمي"; break;\n                case QuestionType.Shoot: case QuestionType.HunterKill: action = "اختار يطخ"; break;\n                case QuestionType.SerialKill: action = "اختار يقتل"; break;\n                case QuestionType.Convert: action = "اختار يحوّل للطايفة"; break;\n                case QuestionType.RoleModel: action = "اختار قدوته"; break;\n                case QuestionType.Hunt: action = "اختار يصيد"; break;\n                case QuestionType.Lover1: case QuestionType.Lover2: action = "اختار للحب"; break;\n                case QuestionType.Thief: action = "اختار يسرق دور"; break;\n                case QuestionType.Chemistry: action = "اختار يجرب الخلطة على"; break;\n                case QuestionType.Freeze: action = "اختار يجمّد"; break;\n                case QuestionType.Douse: action = "اختار يغمر بيت"; break;\n                case QuestionType.ScatterRice: action = "نوى ينثر تمن يم"; break;\n                default: action = "اختار"; break;\n            }\n            ReportAdd(ReportActor(actor) + " " + action + " " + ReportName(target) + ".");\n        }\n        private void ReportVote(IPlayer actor, IPlayer target)\n        {\n            ReportAdd(ReportName(actor) + " صوّت على " + ReportName(target) + ".");\n            ReportScore(actor, ReportTeamAction(actor, target));\n        }\n        private void ReportKill(IPlayer victim, KillMthd? method, IEnumerable<IPlayer> killers)\n        {\n            if (victim == null) return;\n            var actors = (killers ?? Enumerable.Empty<IPlayer>()).Where(p => p != null).GroupBy(p => p.Id).Select(g => g.First()).ToList();\n            string key = GameDay + "|" + victim.Id + "|" + method;\n            lock (ReportGate) if (!ReportDeaths.Add(key)) return;\n            string who = string.Join("، ", actors.Where(x => x.Id != victim.Id).Select(ReportActor));\n            string name = ReportActor(victim);\n            string action;\n            switch (method)\n            {\n                case KillMthd.Lynch: action = "انعدم " + name + " بـ" + victim.Votes + " أصوات."; break;\n                case KillMthd.Eat: action = (string.IsNullOrEmpty(who) ? "الذيابة" : who) + " أكلوا " + name + "."; break;\n                case KillMthd.Shoot: case KillMthd.HunterShot: action = (string.IsNullOrEmpty(who) ? "انطخ" : who + " طخ") + " " + name + "."; break;\n                case KillMthd.Flee: action = name + " طلع من الكيم."; ReportScore(victim, -4); break;\n                case KillMthd.Idle: action = name + " انشال من الكيم لأن ما شارك."; ReportScore(victim, -3); break;\n                case KillMthd.LoverDied: action = name + " مات بسبب موت حبيبه."; break;\n                case KillMthd.Burn: case KillMthd.VisitBurning: action = name + " مات بالحريگ."; break;\n                case KillMthd.SerialKilled: action = (string.IsNullOrEmpty(who) ? "السفّاح" : who) + " قتل " + name + "."; break;\n                case KillMthd.FallGrave: action = name + " طاح بالگبر ومات."; break;\n                default: action = name + " مات" + (string.IsNullOrEmpty(who) ? "." : " بسبب " + who + "."); break;\n            }\n            ReportAdd(action);\n            if (method != KillMthd.Lynch && method != KillMthd.Flee && method != KillMthd.Idle && method != KillMthd.LoverDied)\n                foreach (var actor in actors) ReportScore(actor, ReportTeamAction(actor, victim));\n        }\n        private static string ReportTeam(ITeam t)\n        {\n            switch (t)\n            {\n                case ITeam.Village: return "أهل القرية";\n                case ITeam.Wolf: return "الذيابة";\n                case ITeam.Cult: return "الطايفة";\n                case ITeam.Tanner: return "الدبّاغ";\n                case ITeam.SerialKiller: return "السفّاح";\n                case ITeam.Arsonist: return "الحرّاق";\n                case ITeam.Lovers: return "العاشقين";\n                case ITeam.SKHunter: return "الصيّاد والسفّاح";\n                case ITeam.Thief: return "الحرامي";\n                case ITeam.NoOne: return "محد فاز";\n                default: return "الفريق المحايد";\n            }\n        }\n        // Called only after DoGameEnd has marked the game finished and sent the result.\n        // Never publishes private chats; only in-game actions and results.\n        private void PublishGameReport(ITeam team)\n        {\n            try\n            {\n                List<ReportEvent> events;\n                Dictionary<long, int> scores;\n                lock (ReportGate)\n                {\n                    if (ReportPublished || IsRunning || Players == null) return;\n                    ReportPublished = true;\n                    events = ReportEvents.ToList();\n                    scores = new Dictionary<long, int>(ReportScores);\n                }\n                var roster = Players.ToList();\n                var ranked = roster.Select(p => new { Player = p, Score = (scores.TryGetValue(p.Id, out var pts) ? pts : 0) + (p.Won ? 3 : 0) + (!p.IsDead ? 1 : 0) })\n                    .OrderByDescending(x => x.Score).ThenBy(x => x.Player.Id).ToList();\n                var lines = new List<string> {\n                    "<b>📜 سجل كيم ذيب الغلابة</b>",\n                    "عدد اللاعبين: " + roster.Count + " | مدة الكيم: " + (_timePlayed ?? DateTime.Now.Subtract(_timeStarted)).ToString(@"hh\\:mm\\:ss"),\n                    "<b>النتيجة: " + ReportTeam(team) + "</b>"\n                };\n                int lastDay = -1; GameTime lastPhase = GameTime.Night;\n                foreach (var e in events)\n                {\n                    if (e.Day != lastDay || e.Phase != lastPhase)\n                    {\n                        lines.Add("\\n<b>" + (e.Phase == GameTime.Night ? "🌙 الليلة " : "☀️ اليوم ") + e.Day +\n                            (e.Phase == GameTime.Lynch ? " — التصويت" : "") + "</b>");\n                        lastDay = e.Day; lastPhase = e.Phase;\n                    }\n                    lines.Add("• " + e.Text);\n                }\n                lines.Add("\\n<b>الأدوار بالنهاية:</b>");\n                foreach (var p in roster) lines.Add(ReportActor(p) + (p.Won ? " ✅" : ""));\n                if (ranked.Count > 0)\n                {\n                    lines.Add("\\n🏅 <b>نجم الكيم:</b> " + ReportName(ranked[0].Player));\n                    var worst = ranked.Count > 1 ? ranked.Last().Player : ranked[0].Player;\n                    lines.Add("😂 <b>أسوأ لاعب بالكيم:</b> " + ReportName(worst));\n                }\n                string part = "";\n                foreach (string line in lines)\n                {\n                    // A line consists of bounded nicknames, never broken HTML entities.\n                    if (part.Length > 0 && part.Length + line.Length + 1 > 3200)\n                    {\n                        Send(part, ChatId).GetAwaiter().GetResult();\n                        part = "<b>📜 تكملة سجل الكيم</b>\\n";\n                    }\n                    part += line + "\\n";\n                }\n                if (part.Length > 0) Send(part, ChatId).GetAwaiter().GetResult();\n            }\n            catch { Console.Error.WriteLine("Game report could not be sent; no alternate destination used."); }\n        }\n'+'\n        private bool DoGameEnd(ITeam team)')
    anchor='                if (target == null)\n                {\n                    Send(GetLocaleString("NoPlayerName"), query.From.Id);\n                    return;\n                }'
    s=swap(s,anchor,anchor+'\n                ReportChoice(player, target, qtype);')
    for key, phrase in [('MayorReveal','كشف دوره للكل.'),('PacifistNoLynch','لغى الإعدام.'),('BlacksmithSpreadSilver','نثر الفضة.'),('SandmanSleepAll','نوّم الكل.'),('TroublemakerDoubleLynch','فعّل إعدام مرتين.')]:
        line='SendWithQueue(GetLocaleString("'+key+'", player.GetName()));'
        s=swap(s,line,'ReportAdd(ReportActor(player) + " '+phrase+'");\n                    '+line)
    s=swap(s,'player.Choice = -2;\n                    //Program.MessagesSent++;','player.Choice = -2;\n                    ReportAdd(ReportActor(player) + " اختار يشعل النار.");\n                    //Program.MessagesSent++;')

    s=swap(s,'target.Votes++;\n\n                            if (SecretLynch','target.Votes++;\n                            ReportVote(p, target);\n\n                            if (SecretLynch')
    s=swap(s,'SendWithQueue(GetLocaleString("PrinceLynched", lynched.GetName()));','ReportAdd(ReportActor(lynched) + " حصل على " + lynched.Votes + " أصوات، بس نجا بقدرته.");\n                            SendWithQueue(GetLocaleString("PrinceLynched", lynched.GetName()));')
    s=swap(s,'SendWithQueue(GetLocaleString("LynchTie"));','ReportAdd("صار تعادل بالتصويت، محد انعدم.");\n                        SendWithQueue(GetLocaleString("LynchTie"));')
    s=swap(s,'SendWithQueue(GetLocaleString("NoLynchVotes"));','ReportAdd("محد صوّت، ما صار إعدام.");\n                        SendWithQueue(GetLocaleString("NoLynchVotes"));')
    s=swap(s,'p.IsDead = true;\n            if (killers != null && killMethod.HasValue)','p.IsDead = true;\n            ReportKill(p, killMethod, killers);\n            if (killers != null && killMethod.HasValue)')
    s=swap(s,'private void DBKill(IPlayer killer, IPlayer victim, KillMthd method)\n        {','private void DBKill(IPlayer killer, IPlayer victim, KillMthd method)\n        {\n            ReportKill(victim, method, new[] { killer });')
    s=swap(s,'Send(GetLocaleString("GuardSaved", save.GetName()), ga.Id);','ReportAdd(ReportActor(ga) + " أنقذ " + ReportName(save) + " من الهجوم.");\n                                ReportScore(ga, save.Team == ga.Team ? 2 : 0);\n                                Send(GetLocaleString("GuardSaved", save.GetName()), ga.Id);')
    s=swap(s,'Send(GetLocaleString("GuardSavedFromFire", save.GetName()), ga.Id);','ReportAdd(ReportActor(ga) + " أنقذ " + ReportName(save) + " من الحريگ.");\n                                ReportScore(ga, save.Team == ga.Team ? 2 : 0);\n                                Send(GetLocaleString("GuardSavedFromFire", save.GetName()), ga.Id);')
    s=swap(s,'Send(GetLocaleString("SeerSees", target.GetName(), GetDescription(role)), seer.Id);','ReportAdd(ReportActor(seer) + " شاف " + ReportName(target) + " بدور " + ReportRole(role) + ".");\n                        if ((role == target.PlayerRole || (role == IRole.Wolf && WolfRoles.Contains(target.PlayerRole))) && target.Team != seer.Team) ReportScore(seer, 2);\n                        Send(GetLocaleString("SeerSees", target.GetName(), GetDescription(role)), seer.Id);')
    s=swap(s,'Send(GetLocaleString("DetectiveSnoop", check.GetName(), GetDescription(check.PlayerRole)), detect.Id);','ReportAdd(ReportActor(detect) + " كشف دور " + ReportName(check) + ": " + ReportRole(check.PlayerRole) + ".");\n                    if (check.Team != detect.Team) ReportScore(detect, 2);\n                    Send(GetLocaleString("DetectiveSnoop", check.GetName(), GetDescription(check.PlayerRole)), detect.Id);')
    s=swap(s,'Send(GetLocaleString("NegSeerSees", target.GetName(), GetDescription(possibleRoles[0])), oracle.Id);','ReportAdd(ReportActor(oracle) + " عرف أن " + ReportName(target) + " مو " + ReportRole(possibleRoles[0]) + ".");\n                        Send(GetLocaleString("NegSeerSees", target.GetName(), GetDescription(possibleRoles[0])), oracle.Id);')
    a=s.index('        private bool DoGameEnd(ITeam team)'); z=s.index('        #region Send Menus',a)
    section=s[a:z]
    section=swap(section,'Thread.Sleep(10000);\n                Program.RemoveGame(this);','Thread.Sleep(10000);\n                PublishGameReport(team);\n                Program.RemoveGame(this);')
    return s[:a]+section+s[z:]
edit('Werewolf Node/Werewolf.cs',game_report_patch)

# Persist mute overrides using the same SQL database, rather than Railway's
# ephemeral filesystem. Existing JSON settings are migrated without overwriting SQL.
def durable_mute(s):
    s=swap(s,'        private sealed class Snapshot',r"""
        private static System.Data.SqlClient.SqlConnection OpenMuteConfig()
        {
            var c = new System.Data.SqlClient.SqlConnection(Environment.GetEnvironmentVariable("WW_SQL_CONNECTION"));
            try
            {
                c.Open();
                using (var cmd = c.CreateCommand())
                {
                    cmd.CommandText = "IF OBJECT_ID(N'dbo.WW_DeadMuteSettings', N'U') IS NULL CREATE TABLE dbo.WW_DeadMuteSettings (ChatId bigint NOT NULL PRIMARY KEY, Enabled bit NOT NULL)";
                    cmd.ExecuteNonQuery();
                }
                return c;
            }
            catch { c.Dispose(); throw; }
        }
        private static void WriteMuteConfig(long chat, bool enabled, bool migrate = false)
        {
            using (var c = OpenMuteConfig())
            using (var cmd = c.CreateCommand())
            {
                cmd.CommandText = migrate
                    ? "IF NOT EXISTS (SELECT 1 FROM dbo.WW_DeadMuteSettings WHERE ChatId=@chat) INSERT dbo.WW_DeadMuteSettings (ChatId, Enabled) VALUES (@chat,@enabled)"
                    : "SET XACT_ABORT ON; BEGIN TRAN; UPDATE dbo.WW_DeadMuteSettings WITH (UPDLOCK, SERIALIZABLE) SET Enabled=@enabled WHERE ChatId=@chat; IF @@ROWCOUNT=0 INSERT dbo.WW_DeadMuteSettings (ChatId, Enabled) VALUES (@chat,@enabled); COMMIT;";
                cmd.Parameters.Add("@chat", System.Data.SqlDbType.BigInt).Value = chat;
                cmd.Parameters.Add("@enabled", System.Data.SqlDbType.Bit).Value = enabled;
                cmd.ExecuteNonQuery();
            }
        }
        private static void LoadMuteConfig()
        {
            foreach (var item in Overrides) WriteMuteConfig(item.Key, item.Value, true);
            var data = new Dictionary<long, bool>();
            using (var c = OpenMuteConfig())
            using (var cmd = c.CreateCommand())
            {
                cmd.CommandText = "SELECT ChatId, Enabled FROM dbo.WW_DeadMuteSettings";
                using (var r = cmd.ExecuteReader())
                    while (r.Read()) data[r.GetInt64(0)] = r.GetBoolean(1);
            }
            Overrides = data;
        }

        private sealed class Snapshot""")
    s=swap(s,'            new Thread(Work) { IsBackground = true, Name = "DeadMute" }.Start();','            try { LoadMuteConfig(); } catch { Console.Error.WriteLine("DeadMute: SQL config unavailable; existing local defaults retained"); }\n            new Thread(Work) { IsBackground = true, Name = "DeadMute" }.Start();')
    a=s.index('                        var next = new Dictionary<long, bool>(Overrides);')
    z=s.index('                    }\n                    else Bot.Send("كتم الموتى:',a)
    s=s[:a]+r"""                        bool enabled = parts[1] == "on";
                        try { WriteMuteConfig(m.Chat.Id, enabled); }
                        catch
                        {
                            Bot.Send("ما انحفظ إعداد الكتم بقاعدة البيانات، خليناه مثل ما كان.", m.Chat.Id).Wait();
                            return true;
                        }
                        var next = new Dictionary<long, bool>(Overrides);
                        next[m.Chat.Id] = enabled;
                        Overrides = next;
                        Bot.Send(enabled ? "🔇 كتم الموتى اشتغل وانحفظ." : "🔊 كتم الموتى توقف وانحفظ.", m.Chat.Id).Wait();
"""+s[z:]
    return s
edit('Werewolf Control/Helpers/DeadMute.cs',durable_mute)

# Per-group media manager and captioned event delivery, without touching old SQL tables.
COMMON = '\nnamespace WWGroupMedia\n{\n    using System;\n    using System.Collections.Generic;\n    using System.Data;\n    using System.Data.SqlClient;\n    using System.Linq;\n    using System.Threading.Tasks;\n    using Telegram.Bot;\n    using Telegram.Bot.Types;\n    using Telegram.Bot.Types.Enums;\n    using Telegram.Bot.Types.ReplyMarkups;\n\n    internal sealed class MediaItem\n    {\n        public long Id;\n        public string EventKey, Kind, FileId;\n        public string Encoded => Kind + ":" + FileId;\n    }\n\n    internal static class MediaStore\n    {\n        internal static readonly string[] Keys = {\n            "StartGame","StartChaosGame","Night","Day","WolfDeath","Death","Lynch",\n            "WolfWin","WolvesWin","VillagersWin","TannerWin","CultWins","SerialKillerWins",\n            "LoversWin","ArsonistWins","NoWinner","BurnToDeath","SKKilled","LastWords","Star","Worst","VillagerDieImages","Vote"\n        };\n        internal static readonly string[] Labels = {\n            "🐺 بداية الكيم","🎲 بداية الكيم العشوائي","🌙 بداية الليل","☀️ بداية النهار",\n            "🍖 أكل الذيابة للاعب","💀 موت لاعب","⚖️ الإعدام والتصويت","🐺 فوز ذيب واحد",\n            "🐺 فوز الذيابة","🏡 فوز أهل القرية","🎭 فوز الدبّاغ","👥 فوز الطايفة",\n            "🔪 فوز السفّاح","❤️ فوز العاشقين","🔥 فوز الحرّاق","🤝 تعادل",\n            "🔥 الموت بالحريگ (خاص)","🔪 قتل السفّاح (خاص)","💬 آخر حچي","🏅 نجم الكيم",\n            "😂 أسوأ لاعب","💀 إشعار الموت (خاص)","🗳 بدء التصويت"\n        };\n        private static readonly object SchemaGate = new object();\n        private static bool Ready;\n        private static SqlConnection Open(bool ensure = true)\n        {\n            var c = new SqlConnection(Environment.GetEnvironmentVariable("WW_SQL_CONNECTION"));\n            try\n            {\n                c.Open();\n                if (ensure)\n                {\n                    lock (SchemaGate)\n                    {\n                        if (!Ready)\n                        {\n                            Create(c, "IF OBJECT_ID(N\'dbo.WW_GroupMedia\', N\'U\') IS NULL CREATE TABLE dbo.WW_GroupMedia (Id bigint IDENTITY(1,1) PRIMARY KEY, ChatId bigint NOT NULL, EventKey nvarchar(40) NOT NULL, Kind nvarchar(20) NOT NULL, FileId nvarchar(512) NOT NULL)");\n                            Create(c, "IF OBJECT_ID(N\'dbo.WW_GroupMediaState\', N\'U\') IS NULL CREATE TABLE dbo.WW_GroupMediaState (ChatId bigint NOT NULL, EventKey nvarchar(40) NOT NULL, Enabled bit NOT NULL, PRIMARY KEY(ChatId,EventKey))");\n                            Ready = true;\n                        }\n                    }\n                }\n                return c;\n            }\n            catch { c.Dispose(); throw; }\n        }\n        private static void Create(SqlConnection c, string sql)\n        {\n            using (var cmd = c.CreateCommand())\n            {\n                cmd.CommandText = sql;\n                try { cmd.ExecuteNonQuery(); }\n                catch (SqlException ex) when (ex.Number == 2714) { }\n            }\n        }\n        private static SqlCommand Command(SqlConnection c, string sql, long chat, string key = null)\n        {\n            var cmd = c.CreateCommand();\n            cmd.CommandTimeout = 8;\n            cmd.CommandText = sql;\n            cmd.Parameters.Add("@chat",SqlDbType.BigInt).Value=chat;\n            if (key != null) cmd.Parameters.Add("@key",SqlDbType.NVarChar,40).Value=key;\n            return cmd;\n        }\n        internal static Dictionary<string,bool> States(long chat)\n        {\n            using (var c=Open())\n            using (var cmd=Command(c,"SELECT EventKey,Enabled FROM dbo.WW_GroupMediaState WHERE ChatId=@chat",chat))\n            using (var r=cmd.ExecuteReader())\n            {\n                var data=new Dictionary<string,bool>();\n                while(r.Read()) data[r.GetString(0)]=r.GetBoolean(1);\n                return data;\n            }\n        }\n        internal static List<MediaItem> Rows(long chat, string key = null)\n        {\n            using(var c=Open())\n            using(var cmd=Command(c,"SELECT Id,EventKey,Kind,FileId FROM dbo.WW_GroupMedia WHERE ChatId=@chat"+(key==null?"":" AND EventKey=@key")+" ORDER BY Id",chat,key))\n            using(var r=cmd.ExecuteReader())\n            {\n                var data=new List<MediaItem>();\n                while(r.Read()) data.Add(new MediaItem{Id=r.GetInt64(0),EventKey=r.GetString(1),Kind=r.GetString(2),FileId=r.GetString(3)});\n                return data;\n            }\n        }\n        internal static void Toggle(long chat,string key)\n        {\n            using(var c=Open())\n            using(var cmd=Command(c,"SET XACT_ABORT ON; BEGIN TRAN; UPDATE dbo.WW_GroupMediaState WITH(UPDLOCK,SERIALIZABLE) SET Enabled=1-CAST(Enabled AS int) WHERE ChatId=@chat AND EventKey=@key; IF @@ROWCOUNT=0 INSERT dbo.WW_GroupMediaState VALUES(@chat,@key,0); COMMIT;",chat,key))\n                cmd.ExecuteNonQuery();\n        }\n        internal static bool Add(long chat,string key,string kind,string file)\n        {\n            if(!Keys.Contains(key)||!MediaSender.Kinds.Contains(kind)||!MediaSender.ValidId(file)) return false;\n            using(var c=Open())\n            using(var cmd=Command(c,"SET XACT_ABORT ON; BEGIN TRAN; DECLARE @ok int=0; IF NOT EXISTS(SELECT 1 FROM dbo.WW_GroupMedia WITH(UPDLOCK,HOLDLOCK) WHERE ChatId=@chat AND EventKey=@key AND Kind=@kind AND FileId=@file) AND (SELECT COUNT(*) FROM dbo.WW_GroupMedia WITH(UPDLOCK,HOLDLOCK) WHERE ChatId=@chat AND EventKey=@key)<50 BEGIN INSERT dbo.WW_GroupMedia(ChatId,EventKey,Kind,FileId) VALUES(@chat,@key,@kind,@file); IF NOT EXISTS(SELECT 1 FROM dbo.WW_GroupMediaState WITH(UPDLOCK,HOLDLOCK) WHERE ChatId=@chat AND EventKey=@key) INSERT dbo.WW_GroupMediaState VALUES(@chat,@key,1); SET @ok=1; END; COMMIT; SELECT @ok;",chat,key))\n            {\n                cmd.Parameters.Add("@kind",SqlDbType.NVarChar,20).Value=kind;\n                cmd.Parameters.Add("@file",SqlDbType.NVarChar,512).Value=file;\n                return Convert.ToInt32(cmd.ExecuteScalar())==1;\n            }\n        }\n        internal static bool Remove(long chat,string key,long id)\n        {\n            using(var c=Open())\n            using(var cmd=Command(c,"DELETE dbo.WW_GroupMedia WHERE ChatId=@chat AND EventKey=@key AND Id=@id",chat,key))\n            {\n                cmd.Parameters.Add("@id",SqlDbType.BigInt).Value=id;\n                return cmd.ExecuteNonQuery()==1;\n            }\n        }\n        // Read one group\'s state; a disabled or deliberately empty local list overrides legacy defaults.\n        internal static Dictionary<string,List<string>> Overlay(long chat, Dictionary<string,List<string>> old)\n        {\n            var states=States(chat); var rows=Rows(chat);\n            if(states.TryGetValue("*",out bool all) && !all)\n                return new Dictionary<string,List<string>>();\n            foreach(string key in Keys)\n            {\n                var items=rows.Where(x=>x.EventKey==key).Select(x=>x.Encoded).ToList();\n                if(states.TryGetValue(key,out bool enabled)) old[key]=enabled?items:new List<string>();\n                else if(items.Count>0) old[key]=items;\n            }\n            return old;\n        }\n        internal static string Pick(long chat,string key)\n        {\n            try\n            {\n                var config=Overlay(chat,new Dictionary<string,List<string>>());\n                if(config.TryGetValue(key,out var values)&&values.Count>0) return values[new Random(Guid.NewGuid().GetHashCode()).Next(values.Count)];\n            }\n            catch { Console.Error.WriteLine("Group media unavailable; sending text only."); }\n            return null;\n        }\n    }\n\n    internal static class MediaSender\n    {\n        internal static readonly string[] Kinds = {"animation","photo","video","voice","audio","sticker","video_note","document"};\n        internal static bool ValidId(string id)=>!string.IsNullOrWhiteSpace(id)&&id.Length<=512&&id.All(c=>char.IsLetterOrDigit(c)||c==\'_\'||c==\'-\');\n        internal static bool FileFrom(Message m,out string kind,out string file)\n        {\n            kind=null; file=null;\n            if(m.Animation!=null){kind="animation";file=m.Animation.FileId;}\n            else if(m.Photo!=null&&m.Photo.Length>0){kind="photo";file=m.Photo.Last().FileId;}\n            else if(m.Video!=null){kind="video";file=m.Video.FileId;}\n            else if(m.Voice!=null){kind="voice";file=m.Voice.FileId;}\n            else if(m.Audio!=null){kind="audio";file=m.Audio.FileId;}\n            else if(m.Sticker!=null){kind="sticker";file=m.Sticker.FileId;}\n            else if(m.VideoNote!=null){kind="video_note";file=m.VideoNote.FileId;}\n            else if(m.Document!=null){kind="document";file=m.Document.FileId;}\n            return ValidId(file);\n        }\n        // Returns null for captionless types/long text so callers send the accompanying text\n        // themselves with the original topic and keyboard. Never retries in General.\n        internal static async Task<Message> Send(ITelegramBotClient bot,long chat,int? topic,string encoded,string caption,InlineKeyboardMarkup menu=null)\n        {\n            if(string.IsNullOrWhiteSpace(encoded)) return null;\n            int at=encoded.IndexOf(\':\');\n            string kind=at<0?"document":encoded.Substring(0,at);\n            string file=at<0?encoded:encoded.Substring(at+1);\n            if(!Kinds.Contains(kind)||!ValidId(file)) return null;\n            var input=new InputFileId(file);\n            int visibleLength=System.Net.WebUtility.HtmlDecode(System.Text.RegularExpressions.Regex.Replace(caption??"", "<[^>]*>", "")).Length;\n            bool hasCaption = kind!="sticker"&&kind!="video_note" && visibleLength<=1024;\n            string text=hasCaption?caption:null;\n            var keyboard=hasCaption?menu:null;\n            Message sent;\n            switch(kind)\n            {\n                case "animation": sent=await bot.SendAnimationAsync(chatId:chat,animation:input,messageThreadId:topic,caption:text,parseMode:ParseMode.Html,replyMarkup:keyboard); break;\n                case "photo": sent=await bot.SendPhotoAsync(chatId:chat,photo:input,messageThreadId:topic,caption:text,parseMode:ParseMode.Html,replyMarkup:keyboard); break;\n                case "video": sent=await bot.SendVideoAsync(chatId:chat,video:input,messageThreadId:topic,caption:text,parseMode:ParseMode.Html,replyMarkup:keyboard); break;\n                case "voice": sent=await bot.SendVoiceAsync(chatId:chat,voice:input,messageThreadId:topic,caption:text,parseMode:ParseMode.Html,replyMarkup:keyboard); break;\n                case "audio": sent=await bot.SendAudioAsync(chatId:chat,audio:input,messageThreadId:topic,caption:text,parseMode:ParseMode.Html,replyMarkup:keyboard); break;\n                case "document": sent=await bot.SendDocumentAsync(chatId:chat,document:input,messageThreadId:topic,caption:text,parseMode:ParseMode.Html,replyMarkup:keyboard); break;\n                case "sticker": sent=await bot.SendStickerAsync(chatId:chat,sticker:input,messageThreadId:topic); break;\n                default: sent=await bot.SendVideoNoteAsync(chatId:chat,videoNote:input,messageThreadId:topic); break;\n            }\n            return hasCaption||string.IsNullOrEmpty(caption)?sent:null;\n        }\n    }\n}\n'
PANEL = '\nnamespace Werewolf_Control.Helpers\n{\n    using System;\n    using System.Collections.Generic;\n    using System.Linq;\n    using Telegram.Bot;\n    using Telegram.Bot.Types;\n    using Telegram.Bot.Types.Enums;\n    using Telegram.Bot.Types.ReplyMarkups;\n    using WWGroupMedia;\n\n    internal static class GroupMediaPanel\n    {\n        private sealed class Pending { public long Group; public int Event, Prompt; public DateTime Expiry; }\n        private static readonly object Gate=new object();\n        private static readonly Dictionary<long,Pending> PendingByAdmin=new Dictionary<long,Pending>();\n        private static bool Admin(long user,long group)\n        {\n            try {return Bot.Api.GetChatAdministratorsAsync(chatId:group).GetAwaiter().GetResult().Any(x=>x.User.Id==user);}\n            catch {return false;}\n        }\n        private static InlineKeyboardButton B(string title,long group,string action,int ev=-1,long arg=0)\n            => InlineKeyboardButton.WithCallbackData(title,"gm|"+group+"|"+action+"|"+ev+"|"+arg);\n        private static string GroupLabel(long group)\n        {\n            try { using(var db=new Database.WWContext()) {return db.Groups.Where(x=>x.GroupId==group).OrderBy(x=>x.Id).Select(x=>x.Name).FirstOrDefault()??group.ToString();} } catch {return group.ToString();}\n        }\n        private static void Edit(CallbackQuery q,string text,IEnumerable<InlineKeyboardButton[]> rows)\n        {\n            try { Bot.Api.EditMessageTextAsync(chatId:q.From.Id,messageId:q.Message.MessageId,text:text,replyMarkup:new InlineKeyboardMarkup(rows.ToArray())).GetAwaiter().GetResult(); }\n            catch(Telegram.Bot.Exceptions.ApiRequestException ex) when(ex.Message.IndexOf("message is not modified",StringComparison.OrdinalIgnoreCase)>=0) {}\n        }\n        private static List<InlineKeyboardButton[]> Menu(long group)\n        {\n            var rows=new List<InlineKeyboardButton[]>();\n            var states=MediaStore.States(group);\n            var items=MediaStore.Rows(group);\n            rows.Add(new[]{B(states.TryGetValue("*",out bool on)&&!on?"🔇 الوسائط مطفية — شغلهن":"🔊 الوسائط شغالة — طفّيهن",group,"all")});\n            for(int i=0;i<MediaStore.Keys.Length;i++)\n            {\n                string key=MediaStore.Keys[i];\n                rows.Add(new[]{B(MediaStore.Labels[i]+" · "+items.Count(x=>x.EventKey==key)+(states.TryGetValue(key,out bool enabled)&&!enabled?" 🚫":""),group,"event",i)});\n            }\n            rows.Add(new[]{B("🔙 رجوع للكونفك",group,"back")});\n            return rows;\n        }\n        private static void Event(CallbackQuery q,long group,int ev,int page=0)\n        {\n            string key=MediaStore.Keys[ev];\n            var states=MediaStore.States(group);\n            var items=MediaStore.Rows(group,key);\n            page=Math.Max(0,Math.Min(page,Math.Max(0,(items.Count-1)/8)));\n            var rows=new List<InlineKeyboardButton[]> {\n                new[]{B("➕ ضيف وسيط",group,"add",ev)},\n                new[]{B(states.TryGetValue(key,out bool enabled)&&!enabled?"🚫 مطفي — شغله":"✅ شغال — طفّيه",group,"toggle",ev)}\n            };\n            foreach(var item in items.Skip(page*8).Take(8))\n                rows.Add(new[]{B("👁 "+item.Kind+" #"+item.Id,group,"preview",ev,item.Id),B("🗑 حذف",group,"delete",ev,item.Id)});\n            if(page>0)rows.Add(new[]{B("⬅️ السابق",group,"event",ev,page-1)});\n            if((page+1)*8<items.Count)rows.Add(new[]{B("التالي ➡️",group,"event",ev,page+1)});\n            rows.Add(new[]{B("🔙 للوسائط",group,"menu")});\n            Edit(q,GroupLabel(group)+"\\n"+MediaStore.Labels[ev]+"\\nعدد الوسائط: "+items.Count+"\\nاختار إضافة أو عاين واحذف. التغيير يطبق بالكيم الجاي.",rows);\n        }\n        internal static bool TryCallback(CallbackQuery q)\n        {\n            if(q?.Data==null||!q.Data.StartsWith("gm|",StringComparison.Ordinal))return false;\n            try\n            {\n                string[] a=q.Data.Split(\'|\');\n                if(q.Message?.Chat.Type!=ChatType.Private||q.Message.Chat.Id!=q.From.Id||a.Length!=5||!long.TryParse(a[1],out long group)||group>=0||!int.TryParse(a[3],out int ev)||!long.TryParse(a[4],out long arg)||!Admin(q.From.Id,group))\n                {\n                    Bot.Api.AnswerCallbackQueryAsync(callbackQueryId:q.Id,text:"بس أدمن الكروب يگدر يغيّر الوسائط.",showAlert:true).GetAwaiter().GetResult();return true;\n                }\n                Bot.Api.AnswerCallbackQueryAsync(callbackQueryId:q.Id).GetAwaiter().GetResult();\n                string action=a[2];\n                if(action!="add") lock(Gate) PendingByAdmin.Remove(q.From.Id);\n                if(action=="back")\n                {\n                    var language=Commands.GetLanguage(q.From.Id);\n                    Bot.Api.EditMessageTextAsync(chatId:q.From.Id,messageId:q.Message.MessageId,text:"⚙️ إعدادات الكروب",replyMarkup:Werewolf_Control.Handler.UpdateHandler.GetConfigMenu(group,language)).GetAwaiter().GetResult();\n                }\n                else if(action=="menu"||action=="all")\n                {\n                    if(action=="all")MediaStore.Toggle(group,"*");\n                    Edit(q,"🎬 وسائط "+GroupLabel(group)+"\\nاختار الحدث اللي تريد تضيفله وسائط.",Menu(group));\n                }\n                else if(ev>=0&&ev<MediaStore.Keys.Length)\n                {\n                    string key=MediaStore.Keys[ev];\n                    if(action=="add")\n                    {\n                        var p=Bot.Api.SendTextMessageAsync(chatId:q.From.Id,text:"دز الوسيط اللي تريده لكروب "+GroupLabel(group)+" — "+MediaStore.Labels[ev]+"\\nصورة، GIF، فيديو، فويز، صوت، ستكر، فيديو دائري أو ملف. للإلغاء دز /cancelmedia.",replyMarkup:new ForceReplyMarkup()).GetAwaiter().GetResult();\n                        lock(Gate) PendingByAdmin[q.From.Id]=new Pending{Group=group,Event=ev,Prompt=p.MessageId,Expiry=DateTime.UtcNow.AddMinutes(20)};\n                    }\n                    else if(action=="toggle"){MediaStore.Toggle(group,key);Event(q,group,ev);}\n                    else if(action=="delete")\n                    {\n                        Edit(q,"متأكد تريد تحذف هالوسيط؟",new[]{new[]{B("إي احذفه",group,"confirm",ev,arg),B("لا",group,"event",ev)}});\n                    }\n                    else if(action=="confirm"){MediaStore.Remove(group,key,arg);Event(q,group,ev);}\n                    else if(action=="preview")\n                    {\n                        var item=MediaStore.Rows(group,key).FirstOrDefault(x=>x.Id==arg);\n                        if(item!=null) MediaSender.Send(Bot.Api,q.From.Id,null,item.Encoded,"معاينة الوسيط").GetAwaiter().GetResult();\n                        else Event(q,group,ev);\n                    }\n                    else if(action=="event")Event(q,group,ev,(int)Math.Min(arg,50));\n                }\n            }\n            catch {try{Bot.Api.SendTextMessageAsync(chatId:q.From.Id,text:"ما گدرت أكمل إعداد الوسائط. تأكد من اتصال قاعدة البيانات وصلاحية البوت.").GetAwaiter().GetResult();}catch{}}\n            return true;\n        }\n        internal static bool TryMessage(Message m)\n        {\n            if(m?.From==null||m.Chat.Type!=ChatType.Private)return false;\n            Pending p;\n            lock(Gate)\n            {\n                foreach(var expired in PendingByAdmin.Where(x=>x.Value.Expiry<DateTime.UtcNow).Select(x=>x.Key).ToList())PendingByAdmin.Remove(expired);\n                if(!PendingByAdmin.TryGetValue(m.From.Id,out p))return false;\n                if(m.Text=="/cancelmedia"||m.Text=="/start")\n                {\n                    PendingByAdmin.Remove(m.From.Id);\n                    if(m.Text=="/start")return false;\n                    _=Bot.Api.SendTextMessageAsync(chatId:m.From.Id,text:"تم الإلغاء، ما ضفنا شي.");\n                    return true;\n                }\n                if(m.ReplyToMessage!=null&&m.ReplyToMessage.MessageId!=p.Prompt)return false;\n                if(!MediaSender.FileFrom(m,out string kind,out string file))return false;\n                PendingByAdmin.Remove(m.From.Id);\n            }\n            try\n            {\n                if(!Admin(m.From.Id,p.Group)) {Bot.Api.SendTextMessageAsync(chatId:m.From.Id,text:"صلاحية أدمن الكروب ما متوفرة.").GetAwaiter().GetResult();return true;}\n                MediaSender.FileFrom(m,out string kind,out string file);\n                bool added=MediaStore.Add(p.Group,MediaStore.Keys[p.Event],kind,file);\n                Bot.Api.SendTextMessageAsync(chatId:m.From.Id,text:added?"✅ انحفظ الوسيط لهالكروب.":"الوسيط موجود من قبل أو وصلت للحد (50 وسيط للحدث).",replyMarkup:new InlineKeyboardMarkup(new[]{new[]{B("➕ ضيف غيره",p.Group,"add",p.Event),B("🔙 إدارة الحدث",p.Group,"event",p.Event)}})).GetAwaiter().GetResult();\n            }\n            catch {try{Bot.Api.SendTextMessageAsync(chatId:m.From.Id,text:"ما انحفظ الوسيط، جرّب مرة ثانية.").GetAwaiter().GetResult();}catch{}}\n            return true;\n        }\n    }\n}\n'
edit('Werewolf Control/Helpers/DeadMute.cs',lambda s:s+'\n'+COMMON+'\n'+PANEL)
edit('Werewolf Node/Program.cs',lambda s:s+'\n'+COMMON)
def media_control(s):
    s=swap(s,'            if (DeadMute.TryCallback(query)) return;','            if (GroupMediaPanel.TryCallback(query)) return;\n            if (DeadMute.TryCallback(query)) return;')
    s=swap(s,'            buttons.Add(InlineKeyboardButton.WithCallbackData(GetLocaleString("Done", lang), $"done"));','            buttons.Add(InlineKeyboardButton.WithCallbackData("🎬 وسائط الكروب", $"gm|{id}|menu|-1|0"));\n            buttons.Add(InlineKeyboardButton.WithCallbackData(GetLocaleString("Done", lang), $"done"));')
    return s
edit('Werewolf Control/Handlers/UpdateHandler.cs',media_control)
# In the sequential update receiver, consume pending media only after last words.
# Run upload SQL on the existing worker, so long requests do not stall group deletion.
edit('Werewolf Control/Handlers/UpdateHandler.cs',lambda s:swap(s,'            try { HandleUpdateCore(update); }','            try { if (!GroupMediaPanel.TryMessage(update.Message)) HandleUpdateCore(update); }'))
def no_last_words_deadline(s):
    old=[
        'راحت عليك حبيبي 😂 شنو آخر حچي تحب تكوله للربع؟ رد على هاي الرسالة، عندك 30 ثانية.',
        'عمت عينك، خلص دورك! عندك 30 ثانية تكتب آخر وصية للربع، رد هنا.',
        'ها ولك متت! تريد تكول شي قبل لا تسد حلگك؟ رد خلال 30 ثانية.',
        'خلصت وياك هالمرة، دز آخر حچي للربع برد على هاي الرسالة خلال 30 ثانية.',
        'يلا عيني، آخر كلمة إلك قبل لا تروح. رد هنا خلال 30 ثانية.']
    new=[
        'راحت عليك حبيبي 😂 شنو آخر حچي تحب تكوله للربع؟ رد على هاي الرسالة قبل لا يخلص الكيم.',
        'عمت عينك، خلص دورك! إذا عندك وصية للربع، دزها هنا قبل نهاية الكيم.',
        'ها ولك متت! تريد تكول شي للربع؟ رد هنا والكيم بعده شغال.',
        'خلصت وياك هالمرة، إذا عندك آخر حچي للربع دزه برد على هاي الرسالة.',
        'يلا عيني، آخر كلمة إلك قبل لا يخلص الكيم. رد هنا.']
    for a,b in zip(old,new):s=swap(s,a,b)
    s=swap(s,'public DateTime Seen, DeathObserved, WordsUntil;','public DateTime Seen, DeathObserved;')
    s=swap(s,'                    e.WordsUntil = DateTime.UtcNow.AddSeconds(30);','')
    s=swap(s,' && x.WordsUntil >= DateTime.UtcNow && Active(x)',' && Active(x)')
    s=swap(s,'''                await Bot.Send("🪦 آخر حچي لـ " + name + ":\\n" + text.FormatHTML(), e.Chat,
                    messageThreadId: e.Topic, inheritTopic: false).ConfigureAwait(false);''','''                string caption = "🪦 آخر حچي لـ " + name + ":\\n" + text.FormatHTML();
                string media = WWGroupMedia.MediaStore.Pick(e.Chat,"LastWords");
                lock (Sync) if (!Active(e)) return;
                Telegram.Bot.Types.Message sent = null;
                if (media != null)
                {
                    try { sent = await WWGroupMedia.MediaSender.Send(Bot.Api,e.Chat,e.Topic,media,caption).ConfigureAwait(false); }
                    catch { Console.Error.WriteLine("Last words media rejected; using same topic."); }
                }
                if (sent == null)
                    await Bot.Send(caption, e.Chat, messageThreadId:e.Topic, inheritTopic:false).ConfigureAwait(false);''')
    return s
edit('Werewolf Control/Helpers/DeadMute.cs',no_last_words_deadline)
def node_media(s):
    s=swap(s,'                var media = LoadMediaConfig();','''                var media = LoadMediaConfig();
                try { media = WWGroupMedia.MediaStore.Overlay(chatid,media); }
                catch { Console.Error.WriteLine("Group media SQL unavailable; text only."); media = new Dictionary<string,List<string>>(); }
                GroupMedia = media;''')
    # Existing key lists and private notifications are retained. Newly configurable events use the group snapshot.
    a=s.index('        private async Task<Telegram.Bot.Types.Message> SendMediaWithText(')
    z=s.index('        private void SendGif(',a)
    s=s[:a]+'''        private Dictionary<string,List<string>> GroupMedia = new Dictionary<string,List<string>>();
        private string EventMedia(string key)
        {
            return GetRandomImage(MediaList(GroupMedia,key));
        }
        private async Task<Telegram.Bot.Types.Message> SendMediaWithText(string text, string media, long id, InlineKeyboardMarkup menu = null)
        {
            int? threadId = id == ChatId ? MessageThreadId : null;
            if (!String.IsNullOrWhiteSpace(media))
            {
                try
                {
                    var sent = await WWGroupMedia.MediaSender.Send(Program.Bot,id,threadId,media,text,menu);
                    if (sent != null) return sent;
                }
                catch (Exception e) { Console.Error.WriteLine("Game media rejected; keeping original destination: "+e.GetType().Name); }
            }
            if (String.IsNullOrEmpty(text)) return null;
            return await Program.Send(text, id, customMenu: menu, game: this, preview: false);
        }

'''+s[z:]
    # Add media only to existing announcements, never to secret action messages.
    for key,event in [('DayTime','Day'),('NightTime','Night'),('LynchTime','Vote'),('LynchKill','Lynch'),
                      ('GenericDeathNoReveal','Death'),('IdleKill','Death'),('DefaultShot','Death'),
                      ('Detonation','Death'),('Burning','Death'),('LoverDied','Death')]:
        lines=s.splitlines(keepends=True)
        num=0
        for i,line in enumerate(lines):
            if 'SendWithQueue(' in line and ('GetLocaleString("'+key+'"') in line and line.rstrip().endswith(');'):
                # Calls are on single source lines. Attach the media as the second queue argument.
                pos=line.rfind(');')
                lines[i]=line[:pos]+', EventMedia("'+event+'")'+line[pos:]
                num+=1
        if num==0:raise ValueError('Media event missing '+key)
        s=''.join(lines)
    s=swap(s,'''                    if (!String.IsNullOrEmpty(msg))
                        SendWithQueue(msg);
                    if (!String.IsNullOrEmpty(msg2))''','''                    if (!String.IsNullOrEmpty(msg))
                        SendWithQueue(msg, p.KilledByRole == IRole.Wolf && !p.DiedByVisitingKiller && !p.DiedByVisitingVictim
                            ? (GroupMedia.ContainsKey("WolfDeath") ? EventMedia("WolfDeath") : EventMedia("Death")) : EventMedia("Death"));
                    if (!String.IsNullOrEmpty(msg2))''')
    s=swap(s,'SendWithQueue(GetLocaleString(method == KillMthd.Lynch ? "HunterKilledFinalLynched" : "HunterKilledFinalShot", hunter.GetName(), killed.GetName(), !DbGroup.HasFlag(GroupConfig.ShowRolesDeath) ? "" : $"{killed.GetName()} {GetLocaleString("Was")} {GetDescription(killed.PlayerRole)}"));','SendWithQueue(GetLocaleString(method == KillMthd.Lynch ? "HunterKilledFinalLynched" : "HunterKilledFinalShot", hunter.GetName(), killed.GetName(), !DbGroup.HasFlag(GroupConfig.ShowRolesDeath) ? "" : $"{killed.GetName()} {GetLocaleString("Was")} {GetDescription(killed.PlayerRole)}"), EventMedia("Death"));')
    # Keep the awards at the very end. If either has media, send each as its own named caption.
    s=swap(s,'''                if (ranked.Count > 0)
                {
                    lines.Add("\\n🏅 <b>نجم الكيم:</b> " + ReportName(ranked[0].Player));
                    var worst = ranked.Count > 1 ? ranked.Last().Player : ranked[0].Player;
                    lines.Add("😂 <b>أسوأ لاعب بالكيم:</b> " + ReportName(worst));
                }''','''                string starMedia=EventMedia("Star"), worstMedia=EventMedia("Worst");
                string starText=null,worstText=null;
                if (ranked.Count > 0)
                {
                    starText="🏅 <b>نجم الكيم:</b> " + ReportName(ranked[0].Player);
                    var worst = ranked.Count > 1 ? ranked.Last().Player : ranked[0].Player;
                    worstText="😂 <b>أسوأ لاعب بالكيم:</b> " + ReportName(worst);
                    if(starMedia==null && worstMedia==null) {lines.Add("\\n"+starText);lines.Add(worstText);}
                }''')
    s=swap(s,'''                if (part.Length > 0) Send(part, ChatId).GetAwaiter().GetResult();''','''                if (part.Length > 0) Send(part, ChatId).GetAwaiter().GetResult();
                if(starText!=null && (starMedia!=null||worstMedia!=null))
                {
                    SendMediaWithText(starText,starMedia,ChatId).GetAwaiter().GetResult();
                    SendMediaWithText(worstText,worstMedia,ChatId).GetAwaiter().GetResult();
                }''')
    return s
edit('Werewolf Node/Werewolf.cs',node_media)

# Retain explicit compile items and framework/project references from the upstream projects.
for d in ('Database','Shared','TcpFramework','Werewolf Control','Werewolf Node'):
    folder=base/d; old=E.parse(next(folder.glob('*.csproj'))).getroot()
    p=E.Element('Project',Sdk='Microsoft.NET.Sdk'); g=E.SubElement(p,'PropertyGroup')
    for k,v in {'TargetFramework':'net472','AssemblyName':old.find('m:PropertyGroup/m:AssemblyName',ns).text,'RootNamespace':old.find('m:PropertyGroup/m:RootNamespace',ns).text,'OutputType':'Exe' if d.startswith('Werewolf ') else 'Library','EnableDefaultItems':'false','GenerateAssemblyInfo':'false','LangVersion':'latest','Deterministic':'false','DefineConstants':'RELEASE;RAILWAY','AutoGenerateBindingRedirects':'true','GenerateBindingRedirectsOutputType':'true'}.items(): E.SubElement(g,k).text=v
    i=E.SubElement(p,'ItemGroup')
    E.SubElement(i,'PackageReference',Include='Microsoft.NETFramework.ReferenceAssemblies',Version='1.0.3',PrivateAssets='all')
    for x in E.parse(folder/'packages.config').getroot():
        if x.get('developmentDependency')!='true':
            E.SubElement(i,'PackageReference',Include=x.get('id'),Version=x.get('version'))
    for x in old.findall('.//m:Compile',ns): E.SubElement(i,'Compile',Include=x.get('Include').replace('\\','/'))
    for x in old.findall('.//m:Reference',ns):
        if x.find('m:HintPath',ns) is None: E.SubElement(i,'Reference',Include=x.get('Include'))
    for x in old.findall('.//m:ProjectReference',ns):
        ref=Path(x.get('Include').replace('\\','/')).parent/'Railway.csproj'; E.SubElement(i,'ProjectReference',Include=str(ref))
    if (folder/'App.config').exists(): E.SubElement(g,'AppConfig').text='App.config'
    if d=='Database':
        edmx=E.parse(folder/'WerewolfModel.edmx').getroot()
        for part,ext in [('StorageModels','ssdl'),('ConceptualModels','csdl'),('Mappings','msl')]:
            node=next(x for x in edmx.iter() if x.tag.endswith('}'+part))
            child=list(node)[0]; E.register_namespace('',child.tag.split('}')[0][1:])
            name='WerewolfModel.'+ext
            E.ElementTree(child).write(folder/name,encoding='utf-8',xml_declaration=True)
            E.SubElement(i,'EmbeddedResource',Include=name,LogicalName=name)
    E.indent(p); E.ElementTree(p).write(folder/'Railway.csproj',encoding='utf-8')
# SQL only: skip the original Windows MDF paths and master-level settings.
sql=(root/'werewolf.sql').read_text(encoding='utf-8-sig')
start=sql.index('USE [werewolf]')
end=sql.rindex('USE [master]')
schema=sql[start:end]
# The schema-only dump lacks rows referenced by the game code.
enum=(base/'Werewolf Node/Models/IPlayer.cs').read_text(encoding='utf-8-sig')
members=re.search(r'enum KillMthd\s*\{([^}]+)\}',enum).group(1)
members=[x.strip() for x in members.split(',') if x.strip()]
assert all(re.fullmatch(r'[A-Za-z]+',x) for x in members)
seed="\nSET IDENTITY_INSERT dbo.KillMethod ON;\n"
seed+="\n".join("INSERT dbo.KillMethod (Id,Name) VALUES (%d,N'%s');"%(i,name) for i,name in enumerate(members))
seed+="\nSET IDENTITY_INSERT dbo.KillMethod OFF;\nINSERT dbo.RefreshDate ([Lock],[Date]) VALUES ('X',GETDATE());\nGO\n"
(root/'railway-schema.sql').write_text(schema+seed,encoding='utf-8')
print('Generated five Linux-build projects and portable SQL schema.')
