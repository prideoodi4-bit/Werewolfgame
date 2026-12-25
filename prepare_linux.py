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
    return s.rstrip()[:-1]+'    // Topic-aware moderation is entirely independent of the restriction worker.\n    internal static class TopicModeration\n    {\n        private static readonly object Sync = new object();\n        private static readonly Dictionary<string, Entry> Entries = new Dictionary<string, Entry>();\n        private sealed class Entry\n        {\n            public long Chat, User;\n            public int? Topic;\n            public string Node, Game;\n            public bool DeleteMode, Forum, Exempt, WordsUsed;\n            public DateTime Seen, DeathObserved, WordsUntil;\n            public int Prompt;\n            public System.Threading.Tasks.Task<bool?> Admin;\n        }\n        private static string Key(string game, long user) => game + "|" + user.ToString(CultureInfo.InvariantCulture);\n        private static bool Active(Entry e) =>\n            Entries.TryGetValue(Key(e.Game, e.User), out var current) && current == e &&\n            e.Seen.AddSeconds(12) >= DateTime.UtcNow && DeadMute.Enabled(e.Chat);\n        private static async System.Threading.Tasks.Task<bool?> IsAdmin(long chat, long user)\n        {\n            try\n            {\n                var admins = await Bot.Api.GetChatAdministratorsAsync(chatId: chat).ConfigureAwait(false);\n                return admins.Any(x => x.User.Id == user);\n            }\n            catch { return null; } // Never delete an administrator\'s speech on an unknown result.\n        }\n        internal static void Observe(string node, IEnumerable<GameInfo> games)\n        {\n            var start = new List<Entry>();\n            var running = games.Where(g => g.State == GameState.Running && !string.IsNullOrEmpty(g.Guid)).ToList();\n            lock (Sync)\n            {\n                foreach (var pair in Entries.ToList())\n                {\n                    var e = pair.Value;\n                    if ((e.Node == node && !running.Any(g => g.Guid == e.Game && g.GroupId == e.Chat && g.MessageThreadId == e.Topic))\n                        || e.Seen.AddSeconds(12) < DateTime.UtcNow || !DeadMute.Enabled(e.Chat))\n                        Entries.Remove(pair.Key);\n                    else if (e.Node == node) e.Seen = DateTime.UtcNow;\n                }\n                foreach (var g in running.Where(g => DeadMute.Enabled(g.GroupId)))\n                foreach (long user in g.DeadUsers ?? new HashSet<long>())\n                {\n                    if (user <= 0) continue;\n                    string key = Key(g.Guid, user);\n                    if (Entries.ContainsKey(key)) continue;\n                    var e = new Entry { Chat = g.GroupId, Topic = g.MessageThreadId, Game = g.Guid, Node = node, User = user,\n                        Forum = g.IsForum, DeleteMode = g.UseTopicDeletion || g.MessageThreadId.HasValue,\n                        Seen = DateTime.UtcNow, DeathObserved = DateTime.UtcNow };\n                    e.Admin = IsAdmin(e.Chat, e.User);\n                    Entries.Add(key, e);\n                    start.Add(e);\n                }\n            }\n            foreach (var e in start) _ = Prepare(e);\n        }\n        internal static void End(string node, long chat, int? topic)\n        {\n            lock (Sync)\n                foreach (var pair in Entries.Where(p => p.Value.Node == node && p.Value.Chat == chat && p.Value.Topic == topic).ToList())\n                    Entries.Remove(pair.Key);\n        }\n        private static readonly string[] Prompts = {\n            "راحت عليك حبيبي 😂 شنو آخر حچي تحب تكوله للربع؟ رد على هاي الرسالة، عندك 30 ثانية.",\n            "عمت عينك، خلص دورك! عندك 30 ثانية تكتب آخر وصية للربع، رد هنا.",\n            "ها ولك متت! تريد تكول شي قبل لا تسد حلگك؟ رد خلال 30 ثانية.",\n            "خلصت وياك هالمرة، دز آخر حچي للربع برد على هاي الرسالة خلال 30 ثانية.",\n            "يلا عيني، آخر كلمة إلك قبل لا تروح. رد هنا خلال 30 ثانية."\n        };\n        private static int Choice(Entry e, int n) => (int)((ulong)e.User % (ulong)n);\n        private static async System.Threading.Tasks.Task Prepare(Entry e)\n        {\n            // Start the private prompt independently of the admin lookup/notice.\n            _ = Prompt(e);\n            if (!e.DeleteMode) return;\n            var admin = await e.Admin.ConfigureAwait(false);\n            lock (Sync) if (!Active(e)) return;\n            string prefix = "<a href=\\"tg://user?id=" + e.User + "\\">اللاعب</a>، ";\n            try\n            {\n                if (admin == true)\n                    await Bot.Send(prefix + "انتهى دورك. كونك أدمن ما راح نكتمك، بس لا تحچي بهذا الكيم لحد نهايته.", e.Chat, messageThreadId: e.Topic, inheritTopic: false);\n                else if (admin == false)\n                {\n                    var menu = new InlineKeyboardMarkup(new[] { InlineKeyboardButton.WithCallbackData("🔊 فك كتم اللاعب", "topicmute|" + e.Game + "|" + e.User) });\n                    await Bot.Send(prefix + "انتهى دورك. رسائلك بهالقسم تنمسح لحد نهاية الكيم، والرياكشن يبقى مفتوح.", e.Chat,\n                        customMenu: menu, messageThreadId: e.Topic, inheritTopic: false);\n                }\n                else Console.Error.WriteLine("TopicMute: admin check failed; messages left intact");\n            }\n            catch { Console.Error.WriteLine("TopicMute: notice failed"); }\n        }\n        private static async System.Threading.Tasks.Task Prompt(Entry e)\n        {\n            try\n            {\n                lock (Sync) if (!Active(e)) return;\n                var p = await Bot.Api.SendTextMessageAsync(chatId: e.User, text: Prompts[Choice(e, Prompts.Length)] +\n                    "\\nإذا ما تريد، رد بـ تخطي.", replyMarkup: new ForceReplyMarkup()).ConfigureAwait(false);\n                lock (Sync)\n                {\n                    if (!Active(e)) return;\n                    e.Prompt = p.MessageId;\n                    e.WordsUntil = DateTime.UtcNow.AddSeconds(30);\n                }\n            }\n            catch { Console.Error.WriteLine("TopicMute: last-word prompt not delivered"); }\n        }\n        // Run before the game\'s update queue, spam detector and media filters.\n        internal static bool TryConsume(Message m)\n        {\n            if (m?.From == null || m.Chat == null) return false;\n            if (m.Chat.Type == ChatType.Private)\n            {\n                if (m.ReplyToMessage == null || m.Text == null) return false;\n                Entry e;\n                lock (Sync)\n                {\n                    e = Entries.Values.FirstOrDefault(x => x.User == m.From.Id && x.Prompt != 0 &&\n                        x.Prompt == m.ReplyToMessage.MessageId && !x.WordsUsed && x.WordsUntil >= DateTime.UtcNow && Active(x));\n                    if (e == null) return false;\n                    e.WordsUsed = true; // atomic claim, even if two replies arrive together\n                }\n                if (m.Text.Trim() != "تخطي" && m.Text.Trim() != "/skip")\n                    _ = PublishWords(e, m);\n                return true;\n            }\n            if (m.Chat.Type != ChatType.Group && m.Chat.Type != ChatType.Supergroup) return false;\n            Entry entry;\n            lock (Sync)\n            {\n                var topic = Bot.TopicOf(m);\n                entry = Entries.Values.FirstOrDefault(x => x.DeleteMode && x.Chat == m.Chat.Id && x.Topic == topic &&\n                    x.Forum == (m.Chat.IsForum ?? false) && x.User == m.From.Id && !x.Exempt && Active(x));\n                if (entry == null || m.Date.ToUniversalTime() < entry.DeathObserved.AddSeconds(-2)) return false;\n                if (entry.Admin.IsCompleted && entry.Admin.Status == System.Threading.Tasks.TaskStatus.RanToCompletion && entry.Admin.Result != false) return false;\n            }\n            _ = Delete(entry, m);\n            return true;\n        }\n        private static async System.Threading.Tasks.Task Delete(Entry e, Message m)\n        {\n            try\n            {\n                if (await e.Admin.ConfigureAwait(false) != false) return;\n                lock (Sync) if (!Active(e) || e.Exempt) return;\n                await Bot.Api.DeleteMessageAsync(chatId: m.Chat.Id, messageId: m.MessageId).ConfigureAwait(false);\n            }\n            catch { Console.Error.WriteLine("TopicMute: delete failed (check delete-message permission or Telegram rate limit)"); }\n        }\n        private static async System.Threading.Tasks.Task PublishWords(Entry e, Message m)\n        {\n            try\n            {\n                lock (Sync) if (!Active(e)) return;\n                var name = (m.From.FirstName + " " + m.From.LastName).Trim().FormatHTML();\n                var text = m.Text;\n                if (text.Length > 1000)\n                {\n                    int length = 1000;\n                    if (char.IsHighSurrogate(text[length - 1])) length--;\n                    text = text.Substring(0, length);\n                }\n                await Bot.Send("🪦 آخر حچي لـ " + name + ":\\n" + text.FormatHTML(), e.Chat,\n                    messageThreadId: e.Topic, inheritTopic: false).ConfigureAwait(false);\n            }\n            catch { Console.Error.WriteLine("TopicMute: last words not posted; never routed elsewhere"); }\n        }\n        internal static bool TryCallback(CallbackQuery q)\n        {\n            if (q?.Data == null || !q.Data.StartsWith("topicmute|", StringComparison.Ordinal)) return false;\n            _ = UnmuteAsync(q);\n            return true;\n        }\n        private static async System.Threading.Tasks.Task UnmuteAsync(CallbackQuery q)\n        {\n            string reply = "ما گدرت أفك الكتم.";\n            try\n            {\n                var p = q.Data.Split(\'|\');\n                if (q.Message != null && p.Length == 3 && long.TryParse(p[2], out var user) &&\n                    await IsAdmin(q.Message.Chat.Id, q.From.Id).ConfigureAwait(false) == true)\n                {\n                    lock (Sync)\n                    {\n                        if (Entries.TryGetValue(Key(p[1], user), out var e) && Active(e) &&\n                            e.DeleteMode && e.Chat == q.Message.Chat.Id && e.Topic == Bot.TopicOf(q.Message))\n                        {\n                            e.Exempt = true;\n                            reply = "تمام، فكيت كتمه بهالقسم.";\n                        }\n                        else reply = "هالكتم خلص أو مو تابع لهالكيم.";\n                    }\n                }\n                else reply = "بس أدمن الكروب يگدر يفك الكتم.";\n            }\n            catch { }\n            try { await Bot.Api.AnswerCallbackQueryAsync(q.Id, reply, showAlert: true).ConfigureAwait(false); } catch { }\n        }\n    }\n'+"\n}\n"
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
# Text-only localization pass; preserve keys, metadata and format arguments.
def natural_iraqi(s):
    import collections
    tree=E.fromstring(s)
    messages={
    'PlayerStartedGame':'{0} فتح كيم جديد. القرية تنتظر أهلها، بس مو كلهم نيتهم صافية.',
    'PlayerStartedChaosGame':'{0} فتح كيم فوضى. هالمرة توقعوا كلشي.',
    'PlayerJoined':'{0} انضم للقرية. عددنا {1}، أقل شي {2} وأقصى شي {3}.',
    'AlreadyJoined':'إنت داخل بالكيم من قبل.', 'DeadFlee':'دورك انتهى بالكيم من قبل.', 'Flee':'{0} غادر الكيم، والقرية تكمل بدونه.',
    'DidntAsk':'ما عندك اختيار مطلوب هسه.', 'AskLynch':'الحچي خلص، منو تختار للإعدام؟', 'AskEat':'وقت الصيد. منو ضحيتكم هالليلة؟',
    'WolfVotedKill':'{0} اختار يهجم على {1}.', 'WolvesEatYou':'الذيابة اختارتك هالليلة. انتهى دورك بالكيم.',
    'LynchTime':'⚖️ وقت التصويت. عندكم {0} ثانية حتى تحسمون قراركم.', 'DayTime':'☀️ صبحنا. عندكم {0} ثانية للنقاش.', 'NightTime':'🌙 القرية نامت، بس مو الكل ناوي ينام. عدكم {0} ثانية للحركات الليلية.',
    'LynchKill':'القرية حسمت قرارها، وانعدم {0}. {1}', 'LynchTie':'الأصوات تساوت، والقرية ما حسمت قرارها.', 'NoLynchVotes':'انتهى التصويت بدون أصوات، محد انعدم.',
    'DefaultEaten':'الذيابة افترست {0} البارحة. {1}', 'NoAttack':'صبحنا والكل موجود. ليلة هادئة بشكل يثير الشك.',
    'WolfWins':'🐺 الذيب فاز. القرية ما گدرت تكشفه.', 'WolvesWin':'🐺 الذيابة فازت. القرية جانت تدور عليهم، وهم جانوا يديرون القرية.', 'VillageWins':'🏡 القرية فازت. أخيراً تگدرون تنامون مرتاحين.', 'TannerWins':'الدبّاغ فاز. القرية حققتله هدفه بإيدها.', 'CultWins':'الطايفة فازت، وسيطرت على القرية.', 'ArsonistWins':'الحرّاق فاز، والنار حسمت الكيم.',
    'ChoiceAccepted':'تم تسجيل اختيارك.', 'StartingGameWait':'لحظات ونوزع الأدوار.', 'NotEnoughPlayers':'ما اكتمل العدد المطلوب، تأجل الكيم.',
    }
    roles={
    'Cursed':'إنت الملعون. تلعب ويا القرية، لكن إذا الذيابة هاجمتك تتحول لذيب.',
    'Detective':'إنت المحقّق. بالنهار تختار لاعب وتكشف دوره. انتبه، احتمال 40% الذيابة تعرف هويتك من التحقيق.',
    'Drunk':'إنت السكران. دورك معروف للكل.',
    'GuardianAngel':'إنت الحارس. كل ليلة تختار لاعب تحميه. إذا اخترت ذيب، احتمال 50% تموت.',
    'Gunner':'إنت المسلّح. عندك طلقتين تستخدمهن بالنهار. من تطخ، الكل يعرف إنك المسلّح ومو ذيب.',
    'Harlot':'إنت الزوارة. كل ليلة تختار لاعب تزوره حتى تعرف إذا مو ذيب. إذا زرت ذيب أو ضحية الذيابة تموت. وإذا هاجموا بيتك وإنت خارجه تنجو.',
    'Traitor':'إنت الخاين. بالبداية ويا القرية، وإذا ماتت كل الذيابة تتحول لذيب. العرّاف ممكن يشوفك ذيب أو لا.',
    'Wolf':'إنت الذيب. بالنهار خليك بعيد عن الشبهات، وبالليل اختار ضحية ويا فريقك.',
    'Seer':'إنت العرّاف. كل ليلة تختار لاعب حتى تكشف دوره. استخدم معلوماتك بحذر.',
    'Villager':'إنت القروي. ما عندك قدرة خاصة، بس عندك صوت وعقل. راقب اللاعبين وحاول تكشف الذيابة.',
    'Tanner':'إنت الدبّاغ. هدفك القرية تصوّت عليك وتعدمك، وبهالحالة تفوز.',
    'WildChild':'إنت الولد المتوحّش. اختار لاعب يكون قدوتك، وإذا مات تتحول لذيب.',
    'Beholder':'إنت مراقب العرّاف. البوت يعرفك على العرّاف الحقيقي، وهاي قدرتك.',
    'ApprenticeSeer':'إنت تلميذ العرّاف. إذا مات العرّاف الحقيقي، تستلم دوره.',
    'Cultist':'إنت عضو الطايفة. كل ليلة تختار لاعب تحاول تضمه للطايفة. تفوزون إذا كل اللاعبين الباقين صاروا منكم.',
    'CultistHunter':'إنت صيّاد الطايفة. كل ليلة تختار لاعب، وإذا طلع من الطايفة يموت. وإذا حاولوا يحولونك، أحدث عضو عندهم يموت.',
    'Mason':'إنت البنّاء. تعرف بقية البنّائين إذا موجودين، وغير هذا تلعب مثل القروي.',
    'Cupid':'إنت ملاك الحب. تختار لاعبين يرتبط مصيرهم ببعض، وإذا مات واحد منهم يموت الثاني.',
    'Doppelganger':'اختار لاعب يكون قدوتك. من يموت، تستلم دوره.',
    'Hunter':'إنت الصياد. إذا مت تگدر تختار لاعب تقتله. إذا الذيابة افترستك، عندك فرصة تقتل ذيب بدل الاختيار.',
    'SerialKiller':'إنت السفّاح. تلعب لحسابك، وكل ليلة تختار لاعب تقتله. هدفك تتخلص من البقية.',
    'Mayor':'إنت العمدة. تلعب ويا القرية، ومن تكشف هويتك يصير صوتك بالإعدام بصوتين.',
    'Prince':'إنت الأمير. إذا حاولت القرية تعدمك، تنكشف هويتك وينلغي الإعدام.',
    'ClumsyGuy':'من تصوّت، احتمال 50% يروح صوتك للاعب غير اللي اخترته. إنت ويا القرية.',
    'Sorcerer':'إنت الساحر. تلعب ويا الذيابة، وبالليل تبحث عن الذيابة والعرّاف. تفوز بفوز الذيابة.',
    'Blacksmith':'إنت الحداد. عندك فضة تكفي تمنع هجوم الذيابة ليلة وحدة. تختار تستخدمها بالنهار، وبقية الوقت تلعب مثل القروي.',
    'AlphaWolf':'إنت الذيب الألفا. تختار ضحية كل ليلة، وطالما إنت عايش احتمال 20% الضحية تتحول لذيب.',
    'WolfCub':'إنت جرو الذيب. تصيد ويا فريقك، وإذا مت الذيابة تهاجم ضحيتين بالليلة التالية.',
    'WolfMan':'إنت رجل الغاب. تلعب ويا القرية، بس العرّاف يشوفك ذيب بسبب طبيعة حياتك بالغابة.',
    'Lycan':'إنت الذيب المتنكّر. تلعب ويا الذيابة، بس العرّاف يشوفك قروي.',
    'Oracle':'إنت المخمّن. كل ليلة تختار لاعب، ويطلعلك دور مو دوره من الأدوار اللي أصحابها بعدهم عايشين.',
    'Sandman':'إنت المنوّم. مرة وحدة بالكيم تگدر تنوّم الكل وتمنع استخدام القدرات الليلية.',
    'Pacifist':'إنت المسالم. مرة وحدة بالكيم تگدر تمنع إعدام أي لاعب.',
    'WiseElder':'إنت الشيخ الحكيم. تنجو من أول هجوم للذيابة، والثاني يقتلك. إذا قتلك الصياد أو المسلّح بقدرته، يفقد قدرته ويصير قروي.',
    'Thief':'إنت اللص. بالليلة الأولى تگدر تسرق دور لاعب، وهو يصير قروي.',
    'ThiefFull':'إنت اللص. بوضع اللص الكامل، كل ليلة عندك احتمال 50% تسرق دور لاعب. إذا نجحت، هو يصير اللص الجديد.',
    'Troublemaker':'إنت المشاغب. تگدر تسبب شغب يخلي القرية تعدم مرتين بنفس اليوم.',
    'Chemist':'إنت الكيميائي. كل ثاني ليلة تختار لاعب يشرب وياك من جرعتين، وحدة مسممة والثانية سليمة. إذا أخذ هو السليمة، إنت تموت.',
    'SnowWolf':'إنت الذيب الثلجي. بدل الصيد، تختار لاعب من خارج فريقك وتجمّده حتى ما يستخدم قدرته الليلية. ما تگدر تجمّد نفس اللاعب ليلتين ورا بعض.',
    'GraveDigger':'إنت حفار القبور. تحفر قبور للمتوفين، وبعضها يبقى مفتوح وممكن الزوار يطيحون بيه ويموتون. الذيابة ما تگدر تاكلك لأنك خارج البيت بالليل.',
    'Arsonist':'إنت الحرّاق. كل ليلة تختار ترش وقود على بيت أو تشعل البيوت اللي رشيتها سابقاً. تفوز إذا بقيت الناجي الوحيد.',
    'Augur':'إنت المتنبّئ. تعرف الأدوار اللي مو موجودة بالقرية، وما يتكرر عليك نفس الدور.',
    'Chef':'إنت الطبّاخ. كل يوم تختار باب بيت تنثر يمه تمن، وقبل الغروب تعرف إذا صاحبه طلع وشكد شخص زاره.',
    'Barkeep':'إنت صاحب البار. تفتح كل ليلة، واللي يزورك ثلاث ليالي يصير السكران وتعرفون بعض.',
    }
    messages.update({'RoleInfo'+k:v for k,v in roles.items()}); messages['WolfMan']='رجل الغاب'
    variants={
    'NightTime':['🌙 حلّ الليل. عدكم {0} ثانية للحركات الليلية.','🌙 هدت القرية، وبدأ شغل الليل. عدكم {0} ثانية.','🌙 الليل إله أسراره. عدكم {0} ثانية للحركات الليلية.','🌙 كل واحد يعرف شغله هالليلة. عدكم {0} ثانية.'],
    'DayTime':['☀️ طلع الصبح. عدكم {0} ثانية للنقاش.','☀️ يوم جديد، وعدكم {0} ثانية حتى ترتبون أفكاركم.','☀️ صبحنا، خل نسمع حچيكم. عدكم {0} ثانية.','☀️ وقت النقاش. عدكم {0} ثانية حتى تتفاهمون.'],
    'DefaultEaten':['{0} ما لحق يصبح ويانا. الذيابة افترسته. {1}','ضحية الذيابة هالليلة كانت {0}. {1}','الذيابة اختارت {0} هالمرة. {1}','{0} فارق القرية بعد هجوم الذيابة. {1}'],
    'LynchKill':['انتهى التصويت بإعدام {0}. {1}','الأصوات حسمت مصير {0}، وانعدم. {1}','القرية اختارت {0} للإعدام. {1}','{0} انعدم بقرار القرية. {1}'],
    }
    def args(t): return collections.Counter(re.findall(r'\{\d+(?:[^{}]*)\}',t or ''))
    for e in tree.findall('string'):
        k=e.get('key'); vs=e.findall('value')
        if not vs: continue
        if k in messages and all(args(v.text)==args(messages[k]) for v in vs):
            choices=[messages[k]]+variants.get(k,[])
            for i,v in enumerate(vs): v.text=choices[i%len(choices)]
        else:
            for v in vs:
                if v.text:
                    v.text=v.text.replace('يمعودين','').replace('يمعود','').replace('أيها السكير الوغد','إنت السكران').replace('إنت الخائن الوغد','إنت الخاين').replace('أوه لا....','').replace('أوه لا!','').replace('يا للأسف :(','للأسف.').replace('يا للأسف...','للأسف.').replace(' XD','').replace('o.O','').replace('🖕','').replace('العمل القذر','المهمة').replace('عملكم القذر','مهمتكم').replace('إذا ما عليك أمر','رجاءً').replace('هسّه','هسه').strip()
    return E.tostring(tree,encoding='unicode')
edit('Languages/Iraqi.xml',natural_iraqi)

# Narrative localization only: preserve existing XML structure and arguments.
def narrative_iraqi(s):
    from collections import Counter
    tree=E.fromstring(s)
    choices={'PlayerJoined': ['{0} حجز مكانه بالقرية، ونشوف الحظ راح يخليه ويا منو.\nعدد اللاعبين: {1} | أقل شي: {2} | أقصى شي: {3}', '{0} دخل الكيم، والقرية قربت تكتمل.\nعدد اللاعبين: {1} | أقل شي: {2} | أقصى شي: {3}', 'القرية استقبلت {0}، وبعدنا ما نعرف شنو مخبيله الحظ.\nعدد اللاعبين: {1} | أقل شي: {2} | أقصى شي: {3}', '{0} صار واحد من اللاعبين، منو بعد ينضم؟\nعدد اللاعبين: {1} | أقل شي: {2} | أقصى شي: {3}', 'وصل {0} للقرية، وباقي ننتظر بقية اللاعبين.\nعدد اللاعبين: {1} | أقل شي: {2} | أقصى شي: {3}'], 'NightTime': ['هدت القرية وانغلقت البيبان، بس مو الكل ناوي ينام.\nوقت الحركات الليلية: {0} ثانية.', 'الليل حلّ، وأصحاب القدرات عدهم شغل ينتظرهم.\nوقت الحركات الليلية: {0} ثانية.', 'سكتت أصوات القرية، وهسه تبدي أسرار الليل.\nوقت الحركات الليلية: {0} ثانية.', 'أهل القرية رجعوا لبيوتهم، والليل بعده ببدايته.\nوقت الحركات الليلية: {0} ثانية.', 'الظلام غطّى القرية، وكل واحد يعرف شغله.\nوقت الحركات الليلية: {0} ثانية.'], 'DayTime': ['طلع الصبح، وكل واحد عنده روايته عن اللي صار.\nوقت النقاش: {0} ثانية.', 'انتهى الليل، وهسه وقت ترتبون أفكاركم.\nوقت النقاش: {0} ثانية.', 'القرية تجمعت من جديد، خل نسمع حچيكم.\nوقت النقاش: {0} ثانية.', 'صبحنا، والشكوك بعدهن بين أهل القرية.\nوقت النقاش: {0} ثانية.', 'يوم جديد وفرصة ثانية حتى تعرفون الحقيقة.\nوقت النقاش: {0} ثانية.'], 'LynchTime': ['الحچي خلص، وهسه كل صوت ممكن يغيّر مصير القرية.\nوقت التصويت: {0} ثانية.', 'إجا وقت القرار، اختاروا بعناية.\nوقت التصويت: {0} ثانية.', 'الشكوك وحدها ما تكفي، هسه وقت التصويت.\nوقت التصويت: {0} ثانية.', 'كل واحد سمع رواية الثاني، وهسه لازم يقرر.\nوقت التصويت: {0} ثانية.', 'القرية وصلت للحظة الحسم، وصوتكم هو القرار.\nوقت التصويت: {0} ثانية.'], 'DefaultEaten': ['🩸 صبح ما يبشّر بخير... الذيابة اختارت {0} ضحية إلها هالليلة، والقرية خسرت لاعب جديد. {1}\nالقتلة بعدهم بينكم.', 'طلع الصبح على خبر موت {0}. الذيابة نفذت هجومها بالليل، وما عاد يگدر يكمل وياكم. {1}\nهسه دور القرية تعرف الحقيقة.', 'الليل أخذ ضحية جديدة! الذيابة افترست {0}، والشكوك بالقرية صارت أكبر. {1}', 'ما مرّت الليلة بسلام. {0} راح ضحية هجوم الذيابة، والخطر بعده موجود بين أهل القرية. {1}', '🩸 انتهى الليل، بس {0} ما لحق يصبح ويانا. الذيابة افترسته، والقرية لازم تعيد حساباتها. {1}'], 'LynchKill': ['⚖️ القرية حسمت قرارها! الأصوات اجتمعت على {0} وانعدم.\n{1}\nهسه بان أثر قراركم.', 'انتهى وقت الشك، والأصوات حسمت مصير {0} بالإعدام.\n{1}\nقرار واحد ممكن يغيّر مجرى الكيم.', 'القرية اختارت إعدام {0}، وما عاد مجال للتراجع عن القرار.\n{1}\nنشوف شنو تحمل الليلة الجاية.', '🪦 انتهى التصويت، وانعدم {0} بقرار القرية.\n{1}\nالحقيقة هسه صارت أوضح.', 'كل الأصوات انحسبت، ومصير {0} انحسم بالإعدام.\n{1}\nالقرية تكمل الكيم بدونه.'], 'NoAttack': ['طلع الصبح والكل بعده موجود. ليلة هادئة، بس شنو صار بالظلام؟', 'القرية ما خسرت أحد هالليلة، وهسه تبدي الحسابات من جديد.', 'صبحنا بدون ضحايا، والكل عنده فرصة يكمل.', 'مر الليل والكل نجا، نشوف شنو يحمل اليوم.', 'الليلة عدّت بسلام، بس هذا مو معناه الخطر انتهى.'], 'PlayerStartedGame': ['{0} فتح أبواب القرية من جديد. انضموا وخل نشوف منو يبقى للنهاية.'], 'IdleKill': ['{0} ما صوّت مرتين ورا بعض، وانتهت مشاركته بسبب الخمول. {1}\nالقرية تكمل بدونه.'], 'DefaultKilled': ['🔪 الخطر مو بس من الذيابة. السفّاح نفذ هجومه بالليل، وراح ضحيته {0}. {1}\nالقرية عدها حسابات جديدة من هسه.'], 'LoverDied': ['💔 موت واحد كتب نهاية اثنين. من مات {0}، ما گدر {1} يكمل بدونه وأنهى حياته. {2}'], 'HunterKilledFinalLynched': ['🏹 آخر طلقة! قبل إعدام {0}، وجّه سلاحه نحو {1}. مات {1}. {2}\nالصياد طلع من الكيم، بس ترك أثره.'], 'HunterKilledFinalShot': ['🏹 قبل ما يفارق الحياة، {0} وجّه آخر طلقة نحو {1}. مات {1}. {2}\nطلقة أخيرة غيّرت الحسابات.'], 'GenericDeathNoReveal': ['🩸 صبحنا على خبر موت {0}. القرية خسرت لاعب جديد، وبقية أهلها لازم يكملون الكيم.'], 'SeerSees': ['🔮 نتيجة الكشف: اخترت {0}، وظهر إلك بدور {1}!\nهسه المهم شلون تستخدم هالمعلومة.'], 'GuardSaved': ['🛡️ اختيارك جان بمحله! گدرت تنقذ حياة {0} هالليلة، وحمايتك فرقت بالكيم.'], 'GuardSavedYou': ['الحارس سهر على حمايتك وصد الهجوم عنك. بعدك عايش بالكيم.'], 'PlayerVotedLynch': ['{0} حسم اختياره وصوّت على {1} للإعدام.'], 'WolfWins': ['🐺 الذيب حسم اللعبة! عاش بين أهل القرية لحد ما وصل للنهاية، وما گدروا يوقفونه.\n🏆 الذيب فاز!'], 'WolvesWin': ['🐺 القرية صارت بيد الذيابة! بالنهار جانوا يعيشون بين أهلها، وبالليل جانوا يصطادون ضحاياهم. ومن انحسم الكيم، جان الوقت متأخر على القرية.\n🏆 الذيابة فازت!'], 'VillageWins': ['🏆 انتصار أهل القرية! بعد ليالي من الخوف والشك، القرية گدرت تتخلص من الخطر وتحسم الكيم لصالحها.\nأخيراً، الليل صار وقت للنوم مو للخوف.'], 'TannerWins': ['🎭 منو ضحك على منو؟ القرية اختارت تعدم الدبّاغ، بس هذا بالضبط اللي جان يريده من البداية.\n🏆 الدبّاغ فاز، والقرية حققتله هدفه بإيدها!'], 'CultWins': ['🏆 الطايفة حسمت اللعبة! من مجموعة صغيرة إلى قوة سيطرت على القرية، وبالنهاية صار الفوز إلهم.'], 'ArsonistWins': ['🔥 النار حسمت الكيم! وسط شكوك القرية وصراع الفرق، الحرّاق وصل لهدفه وطلع المنتصر.\n🏆 الحرّاق فاز!'], 'SerialKillerWins': ['🔪 السفّاح حسم اللعبة! بينما القرية والذيابة مشغولين بصراعهم، هو لعب لحسابه ووصل للنهاية منتصر.\n🏆 السفّاح فاز!'], 'LoversWin': ['❤️ العاشقين حسموا الكيم! رغم الخطر والشكوك، مصيرهم المشترك وصلهم للنهاية.\n🏆 العاشقين فازوا!'], 'NoWinner': ['انتهت حكاية القرية، بس محد گدر يحسم الكيم لصالحه. ماكو فريق فائز هالمرة.'], 'AskLynch': ['⚖️ الحچي خلص، وهسه صوتك ممكن يغيّر مصير القرية. منو تختار للإعدام؟'], 'AskEat': ['🐺 القرية نامت، وهسه إجا وقت الصيد. منو تختار ضحيتكم هالليلة؟'], 'WolfVotedKill': ['{0} حسم اختياره للهجوم على {1}.'], 'WolvesEatYou': ['الذيابة اختارتك ضحية هالليلة. انتهت مشاركتك بالكيم.'], 'LynchTie': ['الأصوات تساوت، والقرية ما گدرت تحسم قرارها. محد انعدم اليوم، والحساب تأجل.'], 'NoLynchVotes': ['خلص وقت التصويت بدون أصوات. محد انعدم اليوم، والقرية تكمل الكيم.'], 'Flee': ['{0} قرر يغادر الكيم قبل نهايته. بقية اللاعبين يكملون اللعبة بدونه.']}
    choices.update({'BlacksmithSpreadSilver': ['⚒️ {0} نثر الفضة بأرجاء القرية! الليلة الذيابة ما تگدر تهاجم، وأهل القرية عدهم فرصة يرتاحون من خطرها.'], 'SandmanSleepAll': ['💤 {0} عزف لحن النوم، والقرية كلها راح تغط بنوم عميق. الليلة محد يگدر يستخدم قدرته الليلية.'], 'SandmanNight': ['🌙 ما لحگ أهل القرية يوصلون لفراشهم حتى غلبهم النوم. الليلة تمر بدون حركات ليلية.'], 'MayorReveal': ['📜 {0} أظهر ختم العمادة وكشف هويته! من هسه صوت {0} بالإعدام ينحسب بصوتين.'], 'PacifistNoLynch': ['🕊️ {0}، المسالم، أقنع أهل القرية يوقفون الإعدام اليوم. المشنقة تبقى فارغة هالمرة.'], 'PacifistNoLynchNow': ['🕊️ بفضل خطاب المسالم، اليوم يمر بدون مرحلة الإعدام.'], 'TroublemakerDoubleLynch': ['⚖️ {0}، المشاغب، قلب أجواء القرية! اليوم راح يصير إعدامين بدل واحد.'], 'NegSeerSees': ['🔮 قدرتك كشفت إلك معلومة عن {0}: مو دوره {1}. بعدك تحتاج تجمع بقية الخيوط.'], 'DetectiveSnoop': ['🕵️ تحقيقك وصل للحقيقة: {0} دوره {1}. هسه صار عندك دليل جديد.'], 'DetectiveCaught': ['🕵️ لمحت {0} وهو يحقق! هسه عرفت هوية المحقّق.'], 'GuardNoAttack': ['🛡️ سهرت تحرس {0}، بس ما تعرض لأي هجوم هالليلة.'], 'GuardEmptyHouse': ['🛡️ وصلت لبيت {0} حتى تحميه، بس لگيت البيت فارغ.'], 'GuardBlockedWolf': ['🛡️ وصلتوا لبيت {0}، بس الحارس وقف بطريقكم وصد الهجوم. رجعتوا بدون ضحية.'], 'GuardBlockedKiller': ['🛡️ حاولت تقتل {0}، بس الحارس سبقك وصد هجومك. ما حصلت على ضحية.'], 'GuardWolf': ['🐺 اخترت تحرس ذيب، بس هالمرة اختيارك كلّفك حياتك.'], 'GuardKiller': ['🔪 حاولت تحرس السفّاح، لكنه هاجمك وقتلك.'], 'Doused': ['🔥 رشّيت بيت {0} بالوقود بنجاح. خطوة جديدة بخطتك.'], 'Burning': ['🔥 صبح القرية على ريحة الدخان! النار انتشرت، ومحاولات الإنقاذ ما كفت. ضحايا الحريق:\n{0}'], 'Burn': ['🔥 النار وصلت لبيتك، وما لحگت تطلع منه. انتهى دورك بالكيم.'], 'GuardSavedFromFire': ['🛡️ النار اشتعلت ببيت {0}، بس وجودك هناك أنقذ حياته.'], 'GuardSavedYouFromFire': ['🛡️ النار وصلت لبيتك، بس الحارس أخمدها وأنقذك.'], 'CleanDoused': ['🛡️ ما صار هجوم على بيت {0}، بس لاحظت الوقود ونظفت البيت منه.'], 'SuccessfulFreeze': ['❄️ جمّدت {0} بنجاح! هالليلة ما يگدر يستخدم قدرته الليلية إذا عنده قدرة.'], 'GuardBlockedSnowWolf': ['❄️ حاولت تجمّد {0}، بس الحارس صدك ورجعت بدون ما تنفذ خطتك.'], 'CultConvertYou': ['👤 الطايفة گدرت تضمك إلها. هسه إنت عضو الطايفة، وتگدر تشارك بمحاولات تحويل اللاعبين كل ليلة.'], 'CultJoin': ['👤 {0} انضم للطايفة! جماعتكم زادوا واحد.'], 'CultUnableToConvert': ['👤 {0} حاول يضم {1} للطايفة، بس المحاولة فشلت.'], 'CultVisitEmpty': ['👤 {0} راح حتى يضم {1} للطايفة، بس البيت جان فارغ.'], 'CultAttempt': ['👤 واحد من الطايفة حاول يضمك إلهم، بس محاولته فشلت.'], 'HunterFindCultist': ['⚔️ وصلت لبيت {0} واكتشفت إنه من الطايفة. نفذت مهمتك وقتلته.'], 'HunterVisitDead': ['⚔️ رحت تدور على {0}، بس طلع ميت من قبل.'], 'CupidChosen': ['❤️ ارتبط مصيرك بمصير {0}. إذا مات واحد منكم يموت الثاني، وإذا فاز واحد منكم يفوز الثاني وياه.'], 'WildChildTransform': ['🐺 مات {0}، قدوتك، وتغيّر مصيرك. هسه صرت ذيب. رفاقك الجدد: {1}'], 'ApprenticeNowSeer': ['🔮 {0} جان العرّاف. هسه إجا دورك تستلم مكانه وتصير العرّاف الجديد.'], 'BeholderNewSeer': ['🔮 {0} استلم دور العرّاف بدل {1}.'], 'ThiefStealFailed': ['🎭 حاولت تسرق دور {0}، بس المحاولة ما نجحت.'], 'ThiefStoleRole': ['🎭 خطتك نجحت! سرقت دور {0}.'], 'ThiefStoleYourRole': ['🎭 دورك انسرق! دورك الجديد هو {0}.'], 'ThiefStoleYourRoleThief': ['🎭 دورك انسرق، وهسه إنت اللص الجديد. تگدر تحاول تسرق دور بالليلة الجاية.'], 'ThiefStoleYourRoleVillager': ['🎭 دورك انسرق، وهسه صرت القروي.'], 'WolvesAteWiseElderPM': ['📚 الذيابة حاولت تفترسك، بس گدرت تصد الهجوم. ما عرفت هوية أي واحد منهم.'], 'WolvesTriedToEatWiseElder': ['📚 حاولتوا تفترسون {0}، بس طلع الشيخ الحكيم! {0} صد الهجوم وما عرف هويتكم.'], 'HunterShotWolf': ['🏹 الذيب هاجم الصياد، بس الصياد گدر يقتل {0} بآخر مواجهة.'], 'HunterShotWolfMulti': ['🏹 الذيابة هاجمت الصياد، بس ما طلعت من المواجهة بدون خسارة. الصياد قتل {0} — الذيب.'], 'HunterLynchedChoice': ['🏹 القرية قررت تعدمك. عدك فرصة أخيرة تطلق النار على لاعب، اختار بسرعة.'], 'HunterShotChoice': ['🏹 انقتلت، بس بعد عدك طلقة أخيرة. منو تختار قبل لا ينتهي دورك؟'], 'HarlotVisitNonWolf': ['🌙 زرت {0} ورجعت بسلام. عرفت إنه مو ذيب.'], 'HarlotVisitNotHome': ['🌙 وصلت لبيت {0}، بس ما لگيت أحد بالبيت.'], 'DigGraves': ['🪦 قضيت الليل تحفر قبور لـ {0}. انتهت مهمتك هالليلة.'], 'DigNoGraves': ['🪦 ماكو قبور جديدة تحتاج حفر. الليلة تگدر ترتاح.'], 'SorcererOther': ['🔮 حاولت تعرف حقيقة {0}، بس ما عرفت دوره بالتحديد. اللي عرفته إنه مو العرّاف ولا ذيب.'], 'AskGuard': ['🛡️ منو تختار تحميه هالليلة؟'], 'AskDetect': ['🕵️ منو تريد تحقق وياه اليوم؟'], 'AskConvert': ['👤 منو تحاول تضمه للطايفة هالليلة؟'], 'AskSandman': ['💤 تريد تستخدم قدرتك وتنوّم القرية كلها هالليلة؟'], 'AskTroublemaker': ['⚖️ تريد تفتعل الشغب وتخلي اليوم بيه إعدامين؟'], 'AskThief': ['🎭 منو تختار حتى تحاول تسرق دوره؟'], 'AskArsonist': ['🔥 تريد ترش بيت جديد بالوقود لو تشعل البيوت اللي رشيتها؟'], 'AskArsonistNoDoused': ['🔥 بيت منو تختار ترش عليه الوقود؟'], 'AskChef': ['🍚 بباب بيت منو تريد تنثر التمن اليوم؟']})
    def signature(t): return Counter(re.findall(r'\{\d+(?:[^{}]*)\}',t or ''))
    for node in tree.findall('string'):
        variants=choices.get(node.get('key'))
        if not variants: continue
        for i,v in enumerate(node.findall('value')):
            candidate=variants[i%len(variants)]
            if signature(v.text)==signature(candidate): v.text=candidate
    return E.tostring(tree,encoding='unicode')
edit('Languages/Iraqi.xml',narrative_iraqi)

# Additional narrative variants, including private prompts. Only expand plain value nodes.
def expanded_iraqi(s):
    from collections import Counter
    tree=E.fromstring(s)
    variants={'BlacksmithSpreadSilver': ['⚒️ {0} نثر الفضة بأرجاء القرية! الليلة الذيابة ما تگدر تهاجم، وأهل القرية عدهم فرصة يرتاحون من خطرها.', '⚒️ {0} نثر الفضة بالقرية، وعطّل افتراس الذيابة لهالليلة.', '🌙 بفضل فضة {0}، الذيابة ما تگدر تفترس أحد هالليلة.', '🐺 خطة الصيد تعطلت! {0} استخدم الفضة ومنع افتراس الذيابة الليلة.', '✨ {0} نشر الفضة، وأهل القرية حصلوا على ليلة أمان من الافتراس.'], 'SeerSees': ['🔮 نتيجة الكشف: اخترت {0}، وظهر إلك بدور {1}!\nهسه المهم شلون تستخدم هالمعلومة.', '🔮 كشفت {0}، والنتيجة اللي ظهرت إلك: {1}.', '🔮 الليلة قدرتك أظهرت إلك {0} بدور {1}.', '🔮 صار عندك خيط جديد: {0} ظهر بالكشف بدور {1}.', '🔮 انتهى الكشف. اللاعب {0}، والنتيجة {1}. احسب خطوتك الجاية.'], 'AskGuard': ['🛡️ منو تختار تحميه هالليلة؟', '🛡️ الليل قرب. منو تريد تحميه؟', '🛡️ اختار اللاعب اللي تريد تسهر على حمايته.', '🛡️ قرارك ممكن ينقذ حياة. منو تحرس؟', '🛡️ إجا وقت الحراسة. اختار هدف حمايتك.'], 'AskEat': ['🐺 القرية نامت، وهسه إجا وقت الصيد. منو تختار ضحيتكم هالليلة؟', '🐺 هدت القرية. منو تختار للصيد؟', '🐺 إجا دوركم بالليل. اختار ضحيتكم.', '🐺 اختار هدف الافتراس هالليلة.', '🐺 كل اختيار يفرق. منو تريد تفترسون؟'], 'AskDetect': ['🕵️ منو تريد تحقق وياه اليوم؟', '🕵️ عندك فرصة تحقيق جديدة. منو تختار؟', '🕵️ منو تريد تعرف دوره اليوم؟', '🕵️ إجا وقت التحقيق. اختار لاعب.', '🕵️ اختار الشخص اللي تريد تحقق بحقيقته.'], 'AskSandman': ['💤 تريد تستخدم قدرتك وتنوّم القرية كلها هالليلة؟', '💤 تستخدم قدرتك وتخلي القرية تنام؟', '💤 هالليلة تستاهل تستخدم قدرة النوم؟', '💤 تريد تنوّم القرية لو تحتفظ بقدرتك؟', '💤 القرار إلك: تستخدم النوم هالليلة؟'], 'GuardSaved': ['🛡️ اختيارك جان بمحله! گدرت تنقذ حياة {0} هالليلة، وحمايتك فرقت بالكيم.', '🛡️ حمايتك نجحت، وأنقذت {0} من الخطر.', '🛡️ سهرك ما راح عبث! {0} نجا بفضل حمايتك.', '🛡️ لحگت على {0} بالوقت المناسب وأنقذته.', '🛡️ اختيار موفق! {0} بعده عايش بفضل حمايتك.'], 'AskLynch': ['⚖️ الحچي خلص، وهسه صوتك ممكن يغيّر مصير القرية. منو تختار للإعدام؟', '⚖️ إجا وقت القرار. منو تختار للإعدام؟', '⚖️ خلص النقاش. اختار الشخص اللي تريد تعدمه.', '⚖️ صوتك ممكن يحسم اليوم. منو تختار؟', '⚖️ بعد كل الحچي، منو تصوّت لإعدامه؟'], 'AskConvert': ['👤 منو تحاول تضمه للطايفة هالليلة؟', '👤 منو تريد تحاول تضمه لجماعتكم؟', '👤 اختار هدف التحويل هالليلة.', '👤 إجا وقت توسعون جماعتكم. منو تختار؟', '👤 اختار اللاعب اللي تحاول تضمه للطايفة.'], 'AskThief': ['🎭 منو تختار حتى تحاول تسرق دوره؟', '🎭 منو تريد تحاول تاخذ دوره؟', '🎭 اختار هدف محاولة السرقة.', '🎭 إجا وقت قدرتك. منو تختار تسرق دوره؟', '🎭 دور منو تريد تحاول تسرقه؟'], 'AskArsonistNoDoused': ['🔥 بيت منو تختار ترش عليه الوقود؟', '🔥 اختار البيت اللي تريد ترشه بالوقود.', '🔥 منو يكون هدف الرش هالليلة؟', '🔥 خطتك تبدي من اختيار بيت. منو تختار؟', '🔥 إجا وقت الرش. اختار لاعب.'], 'HunterShotChoice': ['🏹 انقتلت، بس بعد عدك طلقة أخيرة. منو تختار قبل لا ينتهي دورك؟', '🏹 بعد عدك فرصة أخيرة. منو تختار تطخ؟', '🏹 دورك قرب ينتهي، اختار هدف طلقتك الأخيرة.', '🏹 طلقة أخيرة ممكن تغيّر الكيم. اختار هدفك.', '🏹 قبل لا تودع القرية، منو تختار لآخر طلقة؟']}
    def sig(t): return Counter(re.findall(r'\{\d+(?:[^{}]*)\}',t or ''))
    for node in tree.findall('string'):
        vs=node.findall('value')
        options=variants.get(node.get('key'))
        if not options or not vs or any(v.attrib or len(v) for v in vs): continue
        if not all(sig(v.text)==sig(options[0]) for v in vs): continue
        for i,v in enumerate(vs): v.text=options[i%len(options)]
        for i in range(len(vs),len(options)):
            E.SubElement(node,'value').text=options[i]
    return E.tostring(tree,encoding='unicode')
edit('Languages/Iraqi.xml',expanded_iraqi)

# Expanded Iraqi game and private messages. Only language values are changed.
IRAQI_EVENT_VARIANTS = {'NotInGame': ['إنت مو داخل بأي كيم هسه.',
               'تنبيه: إنت مو داخل بأي كيم هسه.',
               'للتوضيح: إنت مو داخل بأي كيم هسه.',
               'هسه الوضع: إنت مو داخل بأي كيم هسه.',
               'ملاحظة: إنت مو داخل بأي كيم هسه.'],
 'PlayerStartedGame': ['🐺 {0} فتح كيم جديد. منو يگدر يعيش للصبح ومنو تطلع عليه الشبهات؟',
                       '{0} فتح أبواب القرية. اللي يريد يلعب ينضم، ونشوف منو يظل للنهاية.',
                       'كيم جديد بدا على إيد {0}. بعدكم ما تعرفون منو الصديق ومنو العدو.',
                       'أهل القرية ينتظرون البقية. {0} فتح الكيم، تعالوا اختبروا حظكم.',
                       '{0} فتح كيم ذيب. اللي واثق بحدسه يدخل، والحكم بالنهاية.'],
 'PlayerStartedChaosGame': ['🎲 {0} فتح كيم فوضى. الأدوار هالمرة ممكن تقلب كل التوقعات.',
                            '{0} فتح باب الفوضى، هالمرة حتى الحسابات الاعتيادية ما تكفي.',
                            'كيم فوضى جديد من {0}. تعالوا نشوف شنو مخبيلكم الحظ.',
                            '{0} اختار الفوضى هالمرة. القرية تنتظر لاعبيها.',
                            '🎲 ويا {0} بدت سالفة الفوضى. انضموا وخل نشوف شنو يصير.'],
 'NoJoinGameRunning': ['الكيم بدا وانسد باب الانضمام. تلحقنا بالجولة الجاية.',
                       'اللي صار: الكيم بدا وانسد باب الانضمام. تلحقنا بالجولة الجاية.',
                       'هسه الخبر: الكيم بدا وانسد باب الانضمام. تلحقنا بالجولة الجاية.',
                       'من أحداث الكيم: الكيم بدا وانسد باب الانضمام. تلحقنا بالجولة الجاية.',
                       'تفاصيل الحدث: الكيم بدا وانسد باب الانضمام. تلحقنا بالجولة الجاية.'],
 'AlreadyJoined': ['إنت مسجّل ويانا من قبل، ما تحتاج تنضم مرة ثانية.',
                   'تنبيه: إنت مسجّل ويانا من قبل، ما تحتاج تنضم مرة ثانية.',
                   'للتوضيح: إنت مسجّل ويانا من قبل، ما تحتاج تنضم مرة ثانية.',
                   'هسه الوضع: إنت مسجّل ويانا من قبل، ما تحتاج تنضم مرة ثانية.',
                   'ملاحظة: إنت مسجّل ويانا من قبل، ما تحتاج تنضم مرة ثانية.'],
 'MinuteLeftToJoin': ['باقي دقيقة وحدة وينسد باب الانضمام.',
                      'اللي صار: باقي دقيقة وحدة وينسد باب الانضمام.',
                      'هسه الخبر: باقي دقيقة وحدة وينسد باب الانضمام.',
                      'من أحداث الكيم: باقي دقيقة وحدة وينسد باب الانضمام.',
                      'تفاصيل الحدث: باقي دقيقة وحدة وينسد باب الانضمام.'],
 'SecondsLeftToJoin': ['باقي {0} ثانية على بداية الكيم، اللي يريد يدخل يلحق.',
                       'اللي صار: باقي {0} ثانية على بداية الكيم، اللي يريد يدخل يلحق.',
                       'هسه الخبر: باقي {0} ثانية على بداية الكيم، اللي يريد يدخل يلحق.',
                       'من أحداث الكيم: باقي {0} ثانية على بداية الكيم، اللي يريد يدخل يلحق.',
                       'تفاصيل الحدث: باقي {0} ثانية على بداية الكيم، اللي يريد يدخل يلحق.'],
 'NotEnoughPlayers': ['ما اكتمل العدد المطلوب، وما نكدر نبدي هالكيم.',
                      'اللي صار: ما اكتمل العدد المطلوب، وما نكدر نبدي هالكيم.',
                      'هسه الخبر: ما اكتمل العدد المطلوب، وما نكدر نبدي هالكيم.',
                      'من أحداث الكيم: ما اكتمل العدد المطلوب، وما نكدر نبدي هالكيم.',
                      'تفاصيل الحدث: ما اكتمل العدد المطلوب، وما نكدر نبدي هالكيم.'],
 'StartingGameWait': ['اكتمل وقت الانضمام. لحظات ونوزّع الأدوار.',
                      'اللي صار: اكتمل وقت الانضمام. لحظات ونوزّع الأدوار.',
                      'هسه الخبر: اكتمل وقت الانضمام. لحظات ونوزّع الأدوار.',
                      'من أحداث الكيم: اكتمل وقت الانضمام. لحظات ونوزّع الأدوار.',
                      'تفاصيل الحدث: اكتمل وقت الانضمام. لحظات ونوزّع الأدوار.'],
 'BannedForExploit': ['{0} انحظر بسبب محاولة استغلال البوت. الأسماء اللي تبدي بـ / ممنوعة.',
                      'اللي صار: {0} انحظر بسبب محاولة استغلال البوت. الأسماء اللي تبدي بـ / ممنوعة.',
                      'هسه الخبر: {0} انحظر بسبب محاولة استغلال البوت. الأسماء اللي تبدي بـ / ممنوعة.',
                      'من أحداث الكيم: {0} انحظر بسبب محاولة استغلال البوت. الأسماء اللي تبدي بـ / ممنوعة.',
                      'تفاصيل الحدث: {0} انحظر بسبب محاولة استغلال البوت. الأسماء اللي تبدي بـ / ممنوعة.'],
 'ChangeNameToJoin': ['{0}، غيّر اسمك حتى تگدر تنضم.',
                      '{0}، غيّر اسمك حتى تگدر هسه تنضم.',
                      'اللي صار: {0}، غيّر اسمك حتى تگدر تنضم.',
                      'هسه الخبر: {0}، غيّر اسمك حتى تگدر تنضم.',
                      'من أحداث الكيم: {0}، غيّر اسمك حتى تگدر تنضم.'],
 'PlayerLimitReached': ['وصلنا للعدد الأقصى، ما بقى مكان بالكيم.',
                        'اللي صار: وصلنا للعدد الأقصى، ما بقى مكان بالكيم.',
                        'هسه الخبر: وصلنا للعدد الأقصى، ما بقى مكان بالكيم.',
                        'من أحداث الكيم: وصلنا للعدد الأقصى، ما بقى مكان بالكيم.',
                        'تفاصيل الحدث: وصلنا للعدد الأقصى، ما بقى مكان بالكيم.'],
 'PlayerJoined': ['{0} انضم للقرية.\\nعدد اللاعبين: {1} | أقل شي: {2} | أقصى شي: {3}.',
                  '{0} حجز مكانه بالكيم، وبعدنا ننتظر البقية.\\nعدد اللاعبين: {1} | أقل شي: {2} | أقصى شي: {3}.',
                  'وصل {0} وصار واحد من أهل القرية.\\nعدد اللاعبين: {1} | أقل شي: {2} | أقصى شي: {3}.',
                  'اسم جديد دخل الكيم: {0}.\\nعدد اللاعبين: {1} | أقل شي: {2} | أقصى شي: {3}.',
                  '{0} صار ويانا؛ القرية قربت تكتمل.\\nعدد اللاعبين: {1} | أقل شي: {2} | أقصى شي: {3}.'],
 'PMTheBot': ['{0}، افتح الخاص ويا البوت من الزر أو {1} حتى يوصل لك دورك وتگدر تنضم.',
              '{0}، افتح الخاص ويا البوت من الزر أو {1} حتى يوصل لك دورك وتگدر هسه تنضم.',
              'اللي صار: {0}، افتح الخاص ويا البوت من الزر أو {1} حتى يوصل لك دورك وتگدر تنضم.',
              'هسه الخبر: {0}، افتح الخاص ويا البوت من الزر أو {1} حتى يوصل لك دورك وتگدر تنضم.',
              'من أحداث الكيم: {0}، افتح الخاص ويا البوت من الزر أو {1} حتى يوصل لك دورك وتگدر تنضم.'],
 'DeadFlee': ['إنت ميت بالكيم، فما عندك شي تغادره بعد.',
              'إنت ميت بالكيم، فما عدك شي تغادره بعد.',
              'اللي صار: إنت ميت بالكيم، فما عندك شي تغادره بعد.',
              'هسه الخبر: إنت ميت بالكيم، فما عندك شي تغادره بعد.',
              'من أحداث الكيم: إنت ميت بالكيم، فما عندك شي تغادره بعد.'],
 'Flee': ['{0} غادر الكيم، والقرية تكمل بدونه.',
          'اللي صار: {0} غادر الكيم، والقرية تكمل بدونه.',
          'هسه الخبر: {0} غادر الكيم، والقرية تكمل بدونه.',
          'من أحداث الكيم: {0} غادر الكيم، والقرية تكمل بدونه.',
          'تفاصيل الحدث: {0} غادر الكيم، والقرية تكمل بدونه.'],
 'PlayerRoleWas': ['دور {0} جان {1}.',
                   'اللي صار: دور {0} جان {1}.',
                   'هسه الخبر: دور {0} جان {1}.',
                   'من أحداث الكيم: دور {0} جان {1}.',
                   'تفاصيل الحدث: دور {0} جان {1}.'],
 'CountPlayersRemain': ['باقي {0} لاعب بالكيم.',
                        'اللي صار: باقي {0} لاعب بالكيم.',
                        'هسه الخبر: باقي {0} لاعب بالكيم.',
                        'من أحداث الكيم: باقي {0} لاعب بالكيم.',
                        'تفاصيل الحدث: باقي {0} لاعب بالكيم.'],
 'DidntAsk': ['ما عندك اختيار مطلوب هسه.',
              'ما عدك اختيار مطلوب هسه.',
              'تنبيه: ما عندك اختيار مطلوب هسه.',
              'للتوضيح: ما عندك اختيار مطلوب هسه.',
              'هسه الوضع: ما عندك اختيار مطلوب هسه.'],
 'NotPlaying': ['إنت مو من لاعبين هالكيم.',
                'تنبيه: إنت مو من لاعبين هالكيم.',
                'للتوضيح: إنت مو من لاعبين هالكيم.',
                'هسه الوضع: إنت مو من لاعبين هالكيم.',
                'ملاحظة: إنت مو من لاعبين هالكيم.'],
 'NoPlayerName': ['ما لگيت اللاعب المطلوب.',
                  'ما شفت اللاعب المطلوب.',
                  'تنبيه: ما لگيت اللاعب المطلوب.',
                  'للتوضيح: ما لگيت اللاعب المطلوب.',
                  'هسه الوضع: ما لگيت اللاعب المطلوب.'],
 'AnswerNonValid': ['الاختيار مو صالح، جرّب من الخيارات الموجودة.',
                    'تنبيه: الاختيار مو صالح، جرّب من الخيارات الموجودة.',
                    'للتوضيح: الاختيار مو صالح، جرّب من الخيارات الموجودة.',
                    'هسه الوضع: الاختيار مو صالح، جرّب من الخيارات الموجودة.',
                    'ملاحظة: الاختيار مو صالح، جرّب من الخيارات الموجودة.'],
 'WolfVotedKill': ['🐺 {0} اختار يهجم على {1}.',
                   'اللي صار: 🐺 {0} اختار يهجم على {1}.',
                   'هسه الخبر: 🐺 {0} اختار يهجم على {1}.',
                   'من أحداث الكيم: 🐺 {0} اختار يهجم على {1}.',
                   'تفاصيل الحدث: 🐺 {0} اختار يهجم على {1}.'],
 'PlayerVotedLynch': ['🗳️ {0} صوّت لإعدام {1}.',
                      'اللي صار: 🗳️ {0} صوّت لإعدام {1}.',
                      'هسه الخبر: 🗳️ {0} صوّت لإعدام {1}.',
                      'من أحداث الكيم: 🗳️ {0} صوّت لإعدام {1}.',
                      'تفاصيل الحدث: 🗳️ {0} صوّت لإعدام {1}.'],
 'IdleKill': ['{0} ما صوّت مرتين ورا بعض، فطلع من الكيم بسبب الخمول. {1}',
              'اللي صار: {0} ما صوّت مرتين ورا بعض، فطلع من الكيم بسبب الخمول. {1}',
              'هسه الخبر: {0} ما صوّت مرتين ورا بعض، فطلع من الكيم بسبب الخمول. {1}',
              'من أحداث الكيم: {0} ما صوّت مرتين ورا بعض، فطلع من الكيم بسبب الخمول. {1}',
              'تفاصيل الحدث: {0} ما صوّت مرتين ورا بعض، فطلع من الكيم بسبب الخمول. {1}'],
 'TraitorTurnWolf': ['🐺 ما بقى أي ذيب. هسه إنت تحوّلت لذيب.',
                     'تغيّر بالدور: 🐺 ما بقى أي ذيب. هسه إنت تحوّلت لذيب.',
                     'تحوّل جديد: 🐺 ما بقى أي ذيب. هسه إنت تحوّلت لذيب.',
                     'الدور تبدّل: 🐺 ما بقى أي ذيب. هسه إنت تحوّلت لذيب.',
                     'هسه تغير الوضع: 🐺 ما بقى أي ذيب. هسه إنت تحوّلت لذيب.'],
 'ChoiceAccepted': ['ثبتنا اختيارك.',
                    'وصل اختيارك وتسجّل.',
                    'اختيارك انحفظ.',
                    'تمام، سجلنا القرار.',
                    'تم تسجيل اختيارك.'],
 'BeholderSeer': ['\\nالعرّاف الحقيقي هو {0}.',
                  'اللي صار: \\nالعرّاف الحقيقي هو {0}.',
                  'هسه الخبر: \\nالعرّاف الحقيقي هو {0}.',
                  'من أحداث الكيم: \\nالعرّاف الحقيقي هو {0}.',
                  'تفاصيل الحدث: \\nالعرّاف الحقيقي هو {0}.'],
 'ApprenticeNowSeer': ['🔮 {0} جان العرّاف، وهسه إنت تستلم مكانه وتصير العرّاف الجديد.',
                       'اللي صار: 🔮 {0} جان العرّاف، وهسه إنت تستلم مكانه وتصير العرّاف الجديد.',
                       'هسه الخبر: 🔮 {0} جان العرّاف، وهسه إنت تستلم مكانه وتصير العرّاف الجديد.',
                       'من أحداث الكيم: 🔮 {0} جان العرّاف، وهسه إنت تستلم مكانه وتصير العرّاف الجديد.',
                       'تفاصيل الحدث: 🔮 {0} جان العرّاف، وهسه إنت تستلم مكانه وتصير العرّاف الجديد.'],
 'BeholderNewSeer': ['🔮 {0} صار العرّاف الجديد بدل {1}.',
                     'اللي صار: 🔮 {0} صار العرّاف الجديد بدل {1}.',
                     'هسه الخبر: 🔮 {0} صار العرّاف الجديد بدل {1}.',
                     'من أحداث الكيم: 🔮 {0} صار العرّاف الجديد بدل {1}.',
                     'تفاصيل الحدث: 🔮 {0} صار العرّاف الجديد بدل {1}.'],
 'SeerSees': ['🔮 نتيجة الكشف: {0} دوره {1}.',
              '🔮 انكشف الدور إلك: {0} هو {1}.',
              '🔮 بعد الكشف، عرفت إن {0} دوره {1}.',
              '🔮 هسه عرفت الحقيقة: {0} طلع {1}.',
              '🔮 معلومة جديدة إلك، {0} دوره {1}.'],
 'AskLynch': ['⚖️ منو تختار للإعدام اليوم؟',
              '⚖️ القرار بإيدك. على منو راح تصوّت؟',
              '⚖️ اختار اللاعب اللي تريد القرية تعدمه.',
              '⚖️ بعد كل الحچي، منو صوتك يروح إله؟',
              '⚖️ فكّر بالأدلة وصوّت على اللي تشك بيه.'],
 'AskDetect': ['🕵️ منو تريد تحقق وياه وتكشف دوره؟',
               '🕵️ اليوم عندك فرصة جديدة للتحقيق. منو تختار؟',
               '🕵️ حدّد اللاعب اللي تريد تفتّش وراه.',
               '🕵️ منو تشك بيه وتريد تعرف دوره من التحقيق؟',
               '🕵️ اختار هدف تحقيقك اليوم.'],
 'AskShoot': ['🔫 منو تختار تطخ؟ باقي عندك {0} طلقة.',
              '🔫 عدك {0} طلقة. فكّر زين واختار هدفك.',
              '🔫 حدد اللاعب اللي تريد تطخه. ذخرتك {0} طلقة.',
              '🔫 باقي عندك {0} طلقة، منو يستحق تستخدمها عليه؟',
              '🔫 إذا تريد تستخدم سلاحك، اختار هدفك. باقي {0} طلقة.'],
 'AskVisit': ['🌙 بيت منو تريد تزوره هالليلة؟',
              '🌙 اختار اللاعب اللي تروح لبيته بالليل.',
              '🌙 على منو راح تكون زيارتك اليوم؟',
              '🌙 إذا تريد تطلع للزيارة، اختار بيت اللاعب.',
              '🌙 منو تريد تتأكد منه بالزيارة؟'],
 'AskSee': ['🔮 منو تريد تكشف دوره هالليلة؟',
            '🔮 عندك فرصة تعرف دور لاعب. منو تختار؟',
            '🔮 منو تريد تتحرى عن دوره هالليلة؟',
            '🔮 اختار اللاعب اللي تريد تشوف دوره.',
            '🔮 الليل إلك فرصة تكشف الحقيقة. منو تختار؟'],
 'AskGuard': ['🛡️ منو تختار تحميه هالليلة؟',
              '🛡️ اختار اللاعب اللي تريد تسهر على حمايته.',
              '🛡️ الليل بدا، بيت منو تريد تحرس؟',
              '🛡️ حمايتك هالليلة تروح لمنو؟',
              '🛡️ حدّد الشخص اللي تريد تحميه من الهجوم.'],
 'AskEat': ['🐺 منو تختارون ضحية لهالليلة؟',
            '🐺 القطيع ينتظر القرار. منو تختارون للهجوم؟',
            '🐺 وقت الصيد، اتفقوا على الهدف.',
            '🐺 اختار اللاعب اللي تريد تهاجمه ويا القطيع.',
            '🐺 الليل بدا، على بيت منو راح يكون الهجوم؟'],
 'AskHunt': ['⚔️ منو تختار تروح تتحرى عنه هالليلة؟',
             '⚔️ منو تختار تروح تتحرى عنه الليلة؟',
             'اختيارك هسه: ⚔️ منو تختار تروح تتحرى عنه هالليلة؟',
             'القرار إلك: ⚔️ منو تختار تروح تتحرى عنه هالليلة؟',
             'دورك تختار: ⚔️ منو تختار تروح تتحرى عنه هالليلة؟'],
 'AskRoleModel': ['منو تختار يكون قدوتك؟',
                  'اختيارك هسه: منو تختار يكون قدوتك؟',
                  'القرار إلك: منو تختار يكون قدوتك؟',
                  'دورك تختار: منو تختار يكون قدوتك؟',
                  'حدّد اختيارك: منو تختار يكون قدوتك؟'],
 'DiscussWith': ['اتفق ويا {0} قبل لا تحسم اختيارك.',
                 'اتفق ويا {0} قبل لا تحسم قرارك.',
                 'اللي صار: اتفق ويا {0} قبل لا تحسم اختيارك.',
                 'هسه الخبر: اتفق ويا {0} قبل لا تحسم اختيارك.',
                 'من أحداث الكيم: اتفق ويا {0} قبل لا تحسم اختيارك.'],
 'LynchTime': ['⚖️ وقت التصويت. عدكم {0} ثانية حتى تحسمون قراركم.',
               '⚖️ خلص النقاش، هسه القرار بإيدكم. باقي {0} ثانية للتصويت.',
               '⚖️ كل صوت إله وزن. اختاروا خلال {0} ثانية.',
               '⚖️ القرية تنتظر قراركم. وقت التصويت {0} ثانية.',
               '⚖️ حان وقت الحسم، عدكم {0} ثانية حتى تصوّتون.'],
 'DayTime': ['☀️ صبحنا، والقرية تنتظر حچيكم. عدكم {0} ثانية للنقاش.',
             '☀️ يوم جديد، ووقتكم {0} ثانية حتى ترتبون أفكاركم.',
             '☀️ طلع الصبح. ناقشوا اللي صار، عدكم {0} ثانية.',
             '☀️ اجتمعوا أهل القرية، وقت النقاش {0} ثانية.',
             '☀️ رجع النهار. عدكم {0} ثانية قبل التصويت.'],
 'NightTime': ['🌙 هدت القرية وبدأ شغل الليل. عدكم {0} ثانية.',
               '🌙 حلّ الليل، وأصحاب القدرات عدهم {0} ثانية حتى يختارون.',
               '🌙 الأبواب انسدت، بس مو الكل راح ينام. وقت الليل: {0} ثانية.',
               '🌙 الليل إله أسراره. عدكم {0} ثانية للقدرات الليلية.',
               '🌙 غربت الشمس. عدكم {0} ثانية حتى تكملون حركات الليل.'],
 'LynchKill': ['⚖️ الأصوات حسمت مصير {0}، والقرية عدَمته. {1}',
               '⚖️ وصل التصويت لنهايته واختارت القرية إعدام {0}. {1}',
               '⚖️ ما بقى مجال للتراجع، {0} انعدم بقرار القرية. {1}',
               '⚖️ أهل القرية اجتمعوا على اسم واحد: {0}. تم إعدامه. {1}',
               '⚖️ قرار التصويت صار نهائي. {0} فارق الكيم بعد إعدامه. {1}'],
 'LynchTie': ['الأصوات تعادلت، والمشنقة بقت فارغة.',
              'انتهى التصويت وما تفوّق أحد بالأصوات. محد انعدم.',
              'القرية انقسمت بالتصويت، وصار تعادل. ماكو إعدام.',
              'القرار ما انحسم بسبب التعادل. الكل يظل بالكيم.',
              'تساوت الأصوات باللحظة الأخيرة. هالمرة ماكو إعدام.'],
 'NoLynchVotes': ['انتهى التصويت بدون أصوات، ومحد انعدم.',
                  'ماكو أحد صوّت، فاليوم خلص بدون إعدام.',
                  'الوقت انتهى وما تسجّل أي صوت. المشنقة فارغة.',
                  'بقى التصويت بدون مشاركة، وما صار إعدام.',
                  'ولا صوت وصل. انتهت المرحلة بدون ضحية.'],
 'DefaultEaten': ['🐺 طلع الصبح و{0} ما رجع. الذيابة افترسته هالليلة. {1}',
                  '🐺 انسمع خبر الهجوم من الصبح. الضحية جانت {0}. {1}',
                  '🐺 ما مر الليل بسلام، الذيابة اختارت {0} وما نجا من هجومها. {1}',
                  '🐺 القرية خسرت واحد من أهلها. {0} انقتل بهجوم الذيابة. {1}',
                  '🐺 انتهت ليلة الصيد، والضحية هالمرة {0}. {1}'],
 'HunterKilledCultist': ['⚔️ صبحنا على خبر موت {0}. صيّاد الطايفة كشفه وقتله.',
                         'نتيجة المواجهة: ⚔️ صبحنا على خبر موت {0}. صيّاد الطايفة كشفه وقتله.',
                         'من أحداث الكيم: ⚔️ صبحنا على خبر موت {0}. صيّاد الطايفة كشفه وقتله.',
                         'اللي صار بالمواجهة: ⚔️ صبحنا على خبر موت {0}. صيّاد الطايفة كشفه وقتله.',
                         'تفاصيل الحدث: ⚔️ صبحنا على خبر موت {0}. صيّاد الطايفة كشفه وقتله.'],
 'NoAttack': ['صبحنا وماكو ضحية جديدة معلنة هالليلة.',
              'صبحنا وماكو ضحية جديدة معلنة الليلة.',
              'اللي صار: صبحنا وماكو ضحية جديدة معلنة هالليلة.',
              'هسه الخبر: صبحنا وماكو ضحية جديدة معلنة هالليلة.',
              'من أحداث الكيم: صبحنا وماكو ضحية جديدة معلنة هالليلة.'],
 'CursedBitten': ['🐺 الذيابة هاجمتك، بس لأنك الملعون تحوّلت لذيب بدل ما تموت.',
                  '🐺 الذيابة هاجمتك، لكن لأنك الملعون تحوّلت لذيب بدل ما تموت.',
                  'تغيّر بالدور: 🐺 الذيابة هاجمتك، بس لأنك الملعون تحوّلت لذيب بدل ما تموت.',
                  'تحوّل جديد: 🐺 الذيابة هاجمتك، بس لأنك الملعون تحوّلت لذيب بدل ما تموت.',
                  'الدور تبدّل: 🐺 الذيابة هاجمتك، بس لأنك الملعون تحوّلت لذيب بدل ما تموت.'],
 'WolfTeam': ['🐺 رفاقك الذيابة: {0}',
              'اللي صار: 🐺 رفاقك الذيابة: {0}',
              'هسه الخبر: 🐺 رفاقك الذيابة: {0}',
              'من أحداث الكيم: 🐺 رفاقك الذيابة: {0}',
              'تفاصيل الحدث: 🐺 رفاقك الذيابة: {0}'],
 'CursedBittenToWolves': ['🐺 {0} طلع الملعون! الهجوم حوّله لذيب وصار وياكم.',
                          'تغيّر بالدور: 🐺 {0} طلع الملعون! الهجوم حوّله لذيب وصار وياكم.',
                          'تحوّل جديد: 🐺 {0} طلع الملعون! الهجوم حوّله لذيب وصار وياكم.',
                          'الدور تبدّل: 🐺 {0} طلع الملعون! الهجوم حوّله لذيب وصار وياكم.',
                          'هسه تغير الوضع: 🐺 {0} طلع الملعون! الهجوم حوّله لذيب وصار وياكم.'],
 'WolvesEatYou': ['🐺 الذيابة اختارتك ضحية هالليلة. انتهى دورك بالكيم.',
                  '🐺 هجوم القطيع وصل لبيتك، وما نجيت منه. طلعت من الكيم.',
                  '🐺 صرت ضحية صيد الذيابة. هالمرة انتهت مشاركتك.',
                  '🐺 الذيابة هاجمتك وقتلتك. الكيم يكمل بدونك.',
                  '🐺 الليل جان آخر ليلة إلك بالكيم، القطيع افترسك.'],
 'WolvesEatDrunk': ['{0} طلع السكران. سكرتوا من وراه وما تگدرون تهاجمون الليلة الجاية.',
                    '{0} طلع السكران. سكرتوا من وراه وما تگدر هسهون تهاجمون الليلة الجاية.',
                    'نتيجة المواجهة: {0} طلع السكران. سكرتوا من وراه وما تگدرون تهاجمون الليلة الجاية.',
                    'من أحداث الكيم: {0} طلع السكران. سكرتوا من وراه وما تگدرون تهاجمون الليلة الجاية.',
                    'اللي صار بالمواجهة: {0} طلع السكران. سكرتوا من وراه وما تگدرون تهاجمون الليلة الجاية.'],
 'GuardWolf': ['🛡️ اخترت تحرس ذيب، بس هو هاجمك وقتلك.',
               '🛡️ اخترت تحرس ذيب، لكن هو هاجمك وقتلك.',
               '🛡️ تقرير الحراسة: 🛡️ اخترت تحرس ذيب، بس هو هاجمك وقتلك.',
               'نتيجة الحماية: 🛡️ اخترت تحرس ذيب، بس هو هاجمك وقتلك.',
               'هذا اللي صار بالحراسة: 🛡️ اخترت تحرس ذيب، بس هو هاجمك وقتلك.'],
 'GuardSaved': ['🛡️ حمايتك لـ {0} نجحت. صدّيت الهجوم وأنقذته.',
                '🛡️ الخطر وصل لبيت {0}، بس إنت گدرت تمنعه.',
                '🛡️ سهرت على حراسة {0}، وأنقذته من الهجوم.',
                '🛡️ اختيارك جان بمكانه. {0} نجا بفضل حمايتك.',
                '🛡️ الهجوم على {0} فشل لأنك جنت تحرسه.'],
 'GuardNoAttack': ['سهرت تحرس {0}، بس ما تعرض لهجوم هالليلة.',
                   'سهرت تحرس {0}، بس ما تعرض لهجوم الليلة.',
                   'سهرت تحرس {0}، لكن ما تعرض لهجوم هالليلة.',
                   '🛡️ تقرير الحراسة: سهرت تحرس {0}، بس ما تعرض لهجوم هالليلة.',
                   'نتيجة الحماية: سهرت تحرس {0}، بس ما تعرض لهجوم هالليلة.'],
 'GuardEmptyHouse': ['وصلت تحرس {0}، بس البيت جان فارغ.',
                     'وصلت تحرس {0}، لكن البيت جان فارغ.',
                     '🛡️ تقرير الحراسة: وصلت تحرس {0}، بس البيت جان فارغ.',
                     'نتيجة الحماية: وصلت تحرس {0}، بس البيت جان فارغ.',
                     'هذا اللي صار بالحراسة: وصلت تحرس {0}، بس البيت جان فارغ.'],
 'GuardSavedYou': ['🛡️ الحارس صد الهجوم عليك. بعدك عايش بالكيم.',
                   '🛡️ كنت قريب من الموت، بس الحارس گدر ينقذك.',
                   '🛡️ الهجوم عليك فشل بفضل الحارس. كمل كيمك.',
                   '🛡️ حمايتك هالليلة نجحت، الحارس أنقذك من الهجوم.',
                   '🛡️ الحارس جان بمكانه الصحيح وصد الخطر عنك.'],
 'HarlotNotHome': ['وصلتوا لبيت {0}، بس ما جان موجود.',
                   'وصلتوا لبيت {0}، لكن ما جان موجود.',
                   'وصلتوا لبيت {0}، بس ما كان موجود.',
                   'من أحداث الزيارة: وصلتوا لبيت {0}، بس ما جان موجود.',
                   'نتيجة الزيارة: وصلتوا لبيت {0}، بس ما جان موجود.'],
 'HarlotFuckWolf': ['زرت {0}، وطلع ذيب. ما گدرت ترجع حي من الزيارة.',
                    'زرت {0}، وطلع ذيب. ما لحگت ترجع حي من الزيارة.',
                    'من أحداث الزيارة: زرت {0}، وطلع ذيب. ما گدرت ترجع حي من الزيارة.',
                    'نتيجة الزيارة: زرت {0}، وطلع ذيب. ما گدرت ترجع حي من الزيارة.',
                    'هذا اللي صار بالزيارة: زرت {0}، وطلع ذيب. ما گدرت ترجع حي من الزيارة.'],
 'HarlotFuckedWolfPublic': ['صبحنا على خبر موت {0}. البيت اللي زاره طلع بيت ذيب، و{0} ما نجا.',
                            'من أحداث الزيارة: صبحنا على خبر موت {0}. البيت اللي زاره طلع بيت ذيب، و{0} ما نجا.',
                            'نتيجة الزيارة: صبحنا على خبر موت {0}. البيت اللي زاره طلع بيت ذيب، و{0} ما نجا.',
                            'هذا اللي صار بالزيارة: صبحنا على خبر موت {0}. البيت اللي زاره طلع بيت ذيب، و{0} ما نجا.',
                            'تفاصيل الزيارة: صبحنا على خبر موت {0}. البيت اللي زاره طلع بيت ذيب، و{0} ما نجا.'],
 'HarlotFuckedVictimPublic': ['{0} راح لبيت {1} وصادف الذيابة وهي تهاجم. ما نجت الزوارة من المواجهة.',
                              'من أحداث الزيارة: {0} راح لبيت {1} وصادف الذيابة وهي تهاجم. ما نجت الزوارة من المواجهة.',
                              'نتيجة الزيارة: {0} راح لبيت {1} وصادف الذيابة وهي تهاجم. ما نجت الزوارة من المواجهة.',
                              'هذا اللي صار بالزيارة: {0} راح لبيت {1} وصادف الذيابة وهي تهاجم. ما نجت الزوارة من '
                              'المواجهة.',
                              'تفاصيل الزيارة: {0} راح لبيت {1} وصادف الذيابة وهي تهاجم. ما نجت الزوارة من المواجهة.'],
 'HarlotVisitNonWolf': ['زرت {0} ورجعت بسلام. نتيجة الزيارة: مو ذيب.',
                        'من أحداث الزيارة: زرت {0} ورجعت بسلام. نتيجة الزيارة: مو ذيب.',
                        'نتيجة الزيارة: زرت {0} ورجعت بسلام. نتيجة الزيارة: مو ذيب.',
                        'هذا اللي صار بالزيارة: زرت {0} ورجعت بسلام. نتيجة الزيارة: مو ذيب.',
                        'تفاصيل الزيارة: زرت {0} ورجعت بسلام. نتيجة الزيارة: مو ذيب.'],
 'HarlotVisitYou': ['الزوارة زارتك بالليل، وبعدها رجعت لبيتها.',
                    'الزوارة زارتك أثناء الليل، وبعدها رجعت لبيتها.',
                    'من أحداث الزيارة: الزوارة زارتك بالليل، وبعدها رجعت لبيتها.',
                    'نتيجة الزيارة: الزوارة زارتك بالليل، وبعدها رجعت لبيتها.',
                    'هذا اللي صار بالزيارة: الزوارة زارتك بالليل، وبعدها رجعت لبيتها.'],
 'DetectiveCaught': ['لمحت {0} وهو يحقق، وعرفت إن دوره المحقّق.',
                     'نتيجة التحري: لمحت {0} وهو يحقق، وعرفت إن دوره المحقّق.',
                     'معلومة جديدة: لمحت {0} وهو يحقق، وعرفت إن دوره المحقّق.',
                     'هذا اللي انكشف: لمحت {0} وهو يحقق، وعرفت إن دوره المحقّق.',
                     'نتيجة قدرتك: لمحت {0} وهو يحقق، وعرفت إن دوره المحقّق.'],
 'DetectiveSnoop': ['🕵️ تحقيقك خلص: {0} دوره {1}.',
                    '🕵️ نتيجة التحقيق أكدت إن {0} هو {1}.',
                    '🕵️ وصلت لنهاية التحقيق، واكتشفت دور {0}: {1}.',
                    '🕵️ الدليل صار بيدك. {0} طلع {1}.',
                    '🕵️ فتّشت ورا {0}، وهسه عرفت دوره: {1}.'],
 'HarlotShot': ['🔫 المسلّح {0} أطلق النار على الزوارة {1} وقتلها.',
                'من أحداث الزيارة: 🔫 المسلّح {0} أطلق النار على الزوارة {1} وقتلها.',
                'نتيجة الزيارة: 🔫 المسلّح {0} أطلق النار على الزوارة {1} وقتلها.',
                'هذا اللي صار بالزيارة: 🔫 المسلّح {0} أطلق النار على الزوارة {1} وقتلها.',
                'تفاصيل الزيارة: 🔫 المسلّح {0} أطلق النار على الزوارة {1} وقتلها.'],
 'DefaultShot': ['🔫 صوت طلقة دوّى بالقرية! {0} طخ {1} وقتله. {2}',
                 'اللي صار: 🔫 صوت طلقة دوّى بالقرية! {0} طخ {1} وقتله. {2}',
                 'هسه الخبر: 🔫 صوت طلقة دوّى بالقرية! {0} طخ {1} وقتله. {2}',
                 'من أحداث الكيم: 🔫 صوت طلقة دوّى بالقرية! {0} طخ {1} وقتله. {2}',
                 'تفاصيل الحدث: 🔫 صوت طلقة دوّى بالقرية! {0} طخ {1} وقتله. {2}'],
 'WolfWins': ['🏆 الذيب فاز! ظل يناور لحد ما حسم الكيم لصالحه.',
              '🏆 الذيب وصل للنهاية منتصر، والقرية ما گدرت توقفه.',
              '🏆 الصراع انتهى، والذيِب هو اللي حسم الكيم.',
              '🏆 هالمرة الفوز للذيب، والقرية خسرت المواجهة.',
              '🏆 الذيب گدر يحسم آخر المواجهات ويطلع فائز.'],
 'WolvesWin': ['🏆 الذيابة فازت! القرية حاولت تكشفهم، بس القطيع حسم المواجهة.',
               '🏆 خطط الذيابة نجحت، والقرية فقدت فرصتها بالحسم. الفوز للقطيع.',
               '🏆 القطيع سيطر على الكيم، وهالمرة الانتصار للذيابة.',
               '🏆 صراع الليل والنهار انتهى لصالح الذيابة.',
               '🏆 الذيابة گدرت تتفوق على القرية وتحسم الجولة.'],
 'VillageWins': ['🏆 القرية فازت! طلعوا من دوامة الشك وحسموا الكيم لصالحهم.',
                 '🏆 أهل القرية گدروا يرجّعون الأمان للقرية. انتهى الكيم بفوزهم.',
                 '🏆 بعد ليالي من الخوف والتصويت، القرية طلعت منتصرة.',
                 '🏆 القرية حسمتها بالنهاية. أهلها فازوا بعد كل المواجهات.',
                 '🏆 آخر خطر انتهى. الفوز من نصيب أهل القرية!'],
 'TannerWins': ['🏆 الدبّاغ فاز! أهل القرية حسبوا الإعدام ضدّه، بس هذا بالضبط اللي جان يريده.',
                '🏆 الدبّاغ فاز! أهل القرية حسبوا الإعدام ضدّه، لكن هذا بالضبط اللي جان يريده.',
                '🏆 ختام الكيم: 🏆 الدبّاغ فاز! أهل القرية حسبوا الإعدام ضدّه، بس هذا بالضبط اللي جان يريده.',
                'المواجهة الأخيرة: 🏆 الدبّاغ فاز! أهل القرية حسبوا الإعدام ضدّه، بس هذا بالضبط اللي جان يريده.',
                'النتيجة النهائية: 🏆 الدبّاغ فاز! أهل القرية حسبوا الإعدام ضدّه، بس هذا بالضبط اللي جان يريده.'],
 'CultistVotedConvert': ['{0} اختار يحاول يضم {1} للطايفة.',
                         'من أحداث الطايفة: {0} اختار يحاول يضم {1} للطايفة.',
                         'نتيجة المحاولة: {0} اختار يحاول يضم {1} للطايفة.',
                         'اللي صار ويا الطايفة: {0} اختار يحاول يضم {1} للطايفة.',
                         'تفاصيل الحدث: {0} اختار يحاول يضم {1} للطايفة.'],
 'CultConvertCultHunter': ['الطايفة أرسلت {0} حتى يضم {1}، بس طلع صيّاد الطايفة وقتله.',
                           'الطايفة أرسلت {0} حتى يضم {1}، لكن طلع صيّاد الطايفة وقتله.',
                           'من أحداث الطايفة: الطايفة أرسلت {0} حتى يضم {1}، بس طلع صيّاد الطايفة وقتله.',
                           'نتيجة المحاولة: الطايفة أرسلت {0} حتى يضم {1}، بس طلع صيّاد الطايفة وقتله.',
                           'اللي صار ويا الطايفة: الطايفة أرسلت {0} حتى يضم {1}، بس طلع صيّاد الطايفة وقتله.'],
 'CultHunterKilledCultVisit': ['{0} حاول يضمك للطايفة، بس إنت قتلته. باقي من الطايفة: {1}.',
                               '{0} حاول يضمك للطايفة، لكن إنت قتلته. باقي من الطايفة: {1}.',
                               'من أحداث الطايفة: {0} حاول يضمك للطايفة، بس إنت قتلته. باقي من الطايفة: {1}.',
                               'نتيجة المحاولة: {0} حاول يضمك للطايفة، بس إنت قتلته. باقي من الطايفة: {1}.',
                               'اللي صار ويا الطايفة: {0} حاول يضمك للطايفة، بس إنت قتلته. باقي من الطايفة: {1}.'],
 'CultConvertYou': ['الطايفة نجحت بتحويلك. هسه دورك عضو الطايفة، وتشارك وياهم بمحاولات الضم.',
                    'من أحداث الطايفة: الطايفة نجحت بتحويلك. هسه دورك عضو الطايفة، وتشارك وياهم بمحاولات الضم.',
                    'نتيجة المحاولة: الطايفة نجحت بتحويلك. هسه دورك عضو الطايفة، وتشارك وياهم بمحاولات الضم.',
                    'اللي صار ويا الطايفة: الطايفة نجحت بتحويلك. هسه دورك عضو الطايفة، وتشارك وياهم بمحاولات الضم.',
                    'تفاصيل الحدث: الطايفة نجحت بتحويلك. هسه دورك عضو الطايفة، وتشارك وياهم بمحاولات الضم.'],
 'CultJoin': ['{0} انضم للطايفة، وصار وياكم عضو جديد.',
              'من أحداث الطايفة: {0} انضم للطايفة، وصار وياكم عضو جديد.',
              'نتيجة المحاولة: {0} انضم للطايفة، وصار وياكم عضو جديد.',
              'اللي صار ويا الطايفة: {0} انضم للطايفة، وصار وياكم عضو جديد.',
              'تفاصيل الحدث: {0} انضم للطايفة، وصار وياكم عضو جديد.'],
 'CultVisitEmpty': ['{0} راح حتى يضم {1} للطايفة، بس البيت جان فارغ.',
                    '{0} راح حتى يضم {1} للطايفة، لكن البيت جان فارغ.',
                    'من أحداث الطايفة: {0} راح حتى يضم {1} للطايفة، بس البيت جان فارغ.',
                    'نتيجة المحاولة: {0} راح حتى يضم {1} للطايفة، بس البيت جان فارغ.',
                    'اللي صار ويا الطايفة: {0} راح حتى يضم {1} للطايفة، بس البيت جان فارغ.'],
 'CultWins': ['🏆 الطايفة فازت! ما بقى أحد خارج فريقها.',
              '🏆 ختام الكيم: 🏆 الطايفة فازت! ما بقى أحد خارج فريقها.',
              'المواجهة الأخيرة: 🏆 الطايفة فازت! ما بقى أحد خارج فريقها.',
              'النتيجة النهائية: 🏆 الطايفة فازت! ما بقى أحد خارج فريقها.',
              'هنا انتهت السالفة: 🏆 الطايفة فازت! ما بقى أحد خارج فريقها.'],
 'HunterVisitDead': ['رحت تتحرى عن {0}، بس لگيته ميت من قبل.',
                     'رحت تتحرى عن {0}، لكن لگيته ميت من قبل.',
                     'من أحداث الزيارة: رحت تتحرى عن {0}، بس لگيته ميت من قبل.',
                     'نتيجة الزيارة: رحت تتحرى عن {0}، بس لگيته ميت من قبل.',
                     'هذا اللي صار بالزيارة: رحت تتحرى عن {0}، بس لگيته ميت من قبل.'],
 'HunterFindCultist': ['⚔️ كشفت {0} عضو بالطايفة وقتلته.',
                       'من أحداث الزيارة: ⚔️ كشفت {0} عضو بالطايفة وقتلته.',
                       'نتيجة الزيارة: ⚔️ كشفت {0} عضو بالطايفة وقتلته.',
                       'هذا اللي صار بالزيارة: ⚔️ كشفت {0} عضو بالطايفة وقتلته.',
                       'تفاصيل الزيارة: ⚔️ كشفت {0} عضو بالطايفة وقتلته.'],
 'HunterFailedToFind': ['رحت لبيت {0}، وما لگيت دليل على أنه من الطايفة. {0} مو عضو بيها.',
                        'رحت لبيت {0}، وما شفت دليل على أنه من الطايفة. {0} مو عضو بيها.',
                        'من أحداث الزيارة: رحت لبيت {0}، وما لگيت دليل على أنه من الطايفة. {0} مو عضو بيها.',
                        'نتيجة الزيارة: رحت لبيت {0}، وما لگيت دليل على أنه من الطايفة. {0} مو عضو بيها.',
                        'هذا اللي صار بالزيارة: رحت لبيت {0}، وما لگيت دليل على أنه من الطايفة. {0} مو عضو بيها.'],
 'WildChildToWolves': ['ماتت قدوة {0}، وهسه هو تحوّل لذيب.',
                       'تغيّر بالدور: ماتت قدوة {0}، وهسه هو تحوّل لذيب.',
                       'تحوّل جديد: ماتت قدوة {0}، وهسه هو تحوّل لذيب.',
                       'الدور تبدّل: ماتت قدوة {0}، وهسه هو تحوّل لذيب.',
                       'هسه تغير الوضع: ماتت قدوة {0}، وهسه هو تحوّل لذيب.'],
 'WildChildTransform': ['مات {0}، قدوتك. هسه تحوّلت لذيب. رفاقك الجدد: {1}.',
                        'تغيّر بالدور: مات {0}، قدوتك. هسه تحوّلت لذيب. رفاقك الجدد: {1}.',
                        'تحوّل جديد: مات {0}، قدوتك. هسه تحوّلت لذيب. رفاقك الجدد: {1}.',
                        'الدور تبدّل: مات {0}، قدوتك. هسه تحوّلت لذيب. رفاقك الجدد: {1}.',
                        'هسه تغير الوضع: مات {0}، قدوتك. هسه تحوّلت لذيب. رفاقك الجدد: {1}.'],
 'MasonTeam': ['رفاقك البنّائين: {0}',
               'اللي صار: رفاقك البنّائين: {0}',
               'هسه الخبر: رفاقك البنّائين: {0}',
               'من أحداث الكيم: رفاقك البنّائين: {0}',
               'تفاصيل الحدث: رفاقك البنّائين: {0}'],
 'CultTargetDead': ['الطايفة راحت لبيت {0} حتى تضمه، بس لگته ميت.',
                    'الطايفة راحت لبيت {0} حتى تضمه، لكن لگته ميت.',
                    'من أحداث الطايفة: الطايفة راحت لبيت {0} حتى تضمه، بس لگته ميت.',
                    'نتيجة المحاولة: الطايفة راحت لبيت {0} حتى تضمه، بس لگته ميت.',
                    'اللي صار ويا الطايفة: الطايفة راحت لبيت {0} حتى تضمه، بس لگته ميت.'],
 'GuardBlockedWolf': ['وصلتوا لبيت {0} والحارس صد هجومكم. رجعتوا بدون ضحية.',
                      '🛡️ تقرير الحراسة: وصلتوا لبيت {0} والحارس صد هجومكم. رجعتوا بدون ضحية.',
                      'نتيجة الحماية: وصلتوا لبيت {0} والحارس صد هجومكم. رجعتوا بدون ضحية.',
                      'هذا اللي صار بالحراسة: وصلتوا لبيت {0} والحارس صد هجومكم. رجعتوا بدون ضحية.',
                      'من أحداث الحراسة: وصلتوا لبيت {0} والحارس صد هجومكم. رجعتوا بدون ضحية.'],
 'CultUnableToConvert': ['{0} حاول يضم {1} للطايفة، بس ما نجحت المحاولة.',
                         '{0} حاول يضم {1} للطايفة، لكن ما نجحت المحاولة.',
                         '{0} حاول يضم {1} للطايفة، بس فشلت المحاولة.',
                         'من أحداث الطايفة: {0} حاول يضم {1} للطايفة، بس ما نجحت المحاولة.',
                         'نتيجة المحاولة: {0} حاول يضم {1} للطايفة، بس ما نجحت المحاولة.'],
 'NameExists': ['يا @{1}، الاسم {0} موجود بالكيم من قبل. غيّره حتى تگدر تنضم.',
                'يا @{1}، الاسم {0} موجود بالكيم من قبل. غيّره حتى تگدر هسه تنضم.',
                'اللي صار: يا @{1}، الاسم {0} موجود بالكيم من قبل. غيّره حتى تگدر تنضم.',
                'هسه الخبر: يا @{1}، الاسم {0} موجود بالكيم من قبل. غيّره حتى تگدر تنضم.',
                'من أحداث الكيم: يا @{1}، الاسم {0} موجود بالكيم من قبل. غيّره حتى تگدر تنضم.'],
 'HarlotDiscoverCult': ['🌙 زرت {0} ولمحت شي يدل على أنه عضو بالطايفة.',
                        'من أحداث الزيارة: 🌙 زرت {0} ولمحت شي يدل على أنه عضو بالطايفة.',
                        'نتيجة الزيارة: 🌙 زرت {0} ولمحت شي يدل على أنه عضو بالطايفة.',
                        'هذا اللي صار بالزيارة: 🌙 زرت {0} ولمحت شي يدل على أنه عضو بالطايفة.',
                        'تفاصيل الزيارة: 🌙 زرت {0} ولمحت شي يدل على أنه عضو بالطايفة.'],
 'GenericDeathNoReveal': ['صبحنا على خبر موت {0}. القرية خسرت لاعب جديد.',
                          'اللي صار: صبحنا على خبر موت {0}. القرية خسرت لاعب جديد.',
                          'هسه الخبر: صبحنا على خبر موت {0}. القرية خسرت لاعب جديد.',
                          'من أحداث الكيم: صبحنا على خبر موت {0}. القرية خسرت لاعب جديد.',
                          'تفاصيل الحدث: صبحنا على خبر موت {0}. القرية خسرت لاعب جديد.'],
 'MasonConverted': ['{0} ما حضر اجتماع البنّائين هالصبح.',
                    '{0} ما حضر اجتماع البنّائين هذا الصبح.',
                    'اللي صار: {0} ما حضر اجتماع البنّائين هالصبح.',
                    'هسه الخبر: {0} ما حضر اجتماع البنّائين هالصبح.',
                    'من أحداث الكيم: {0} ما حضر اجتماع البنّائين هالصبح.'],
 'FleeDisabled': ['أدمنية الكروب معطّلين خيار المغادرة أثناء الكيم.',
                  'اللي صار: أدمنية الكروب معطّلين خيار المغادرة أثناء الكيم.',
                  'هسه الخبر: أدمنية الكروب معطّلين خيار المغادرة أثناء الكيم.',
                  'من أحداث الكيم: أدمنية الكروب معطّلين خيار المغادرة أثناء الكيم.',
                  'تفاصيل الحدث: أدمنية الكروب معطّلين خيار المغادرة أثناء الكيم.'],
 'AlreadyInGame': ['إنت داخل بكيم ثاني ({0})، لازم تخلصه أول.',
                   'اللي صار: إنت داخل بكيم ثاني ({0})، لازم تخلصه أول.',
                   'هسه الخبر: إنت داخل بكيم ثاني ({0})، لازم تخلصه أول.',
                   'من أحداث الكيم: إنت داخل بكيم ثاني ({0})، لازم تخلصه أول.',
                   'تفاصيل الحدث: إنت داخل بكيم ثاني ({0})، لازم تخلصه أول.'],
 'NoGame': ['ماكو كيم هسه. افتح كيم بـ /startgame أو فوضى بـ /startchaos.',
            'اللي صار: ماكو كيم هسه. افتح كيم بـ /startgame أو فوضى بـ /startchaos.',
            'هسه الخبر: ماكو كيم هسه. افتح كيم بـ /startgame أو فوضى بـ /startchaos.',
            'من أحداث الكيم: ماكو كيم هسه. افتح كيم بـ /startgame أو فوضى بـ /startchaos.',
            'تفاصيل الحدث: ماكو كيم هسه. افتح كيم بـ /startgame أو فوضى بـ /startchaos.'],
 'NoSeer': ['ماكو عرّاف حالياً.',
            'اللي صار: ماكو عرّاف حالياً.',
            'هسه الخبر: ماكو عرّاف حالياً.',
            'من أحداث الكيم: ماكو عرّاف حالياً.',
            'تفاصيل الحدث: ماكو عرّاف حالياً.'],
 'TimesUp': ['انتهى الوقت.',
             'تنبيه: انتهى الوقت.',
             'للتوضيح: انتهى الوقت.',
             'هسه الوضع: انتهى الوقت.',
             'ملاحظة: انتهى الوقت.'],
 'CupidChosen': ['❤️ مصيرك ارتبط بـ {0}. إذا مات واحد منكم يموت الثاني، وإذا فاز واحد يفوز الثاني.',
                 '❤️ هسه إنت و{0} عاشقين. الفوز والموت صاروا مصير مشترك بينكم.',
                 '❤️ {0} صار حبيبك بالكيم. إذا مات واحد منكم، الثاني يموت وياه؛ والفوز إلكم سوا.',
                 '❤️ الخطّابة ربطتك بـ {0}. إذا واحد مات يموت الثاني، وفوز واحد يعني فوز الاثنين.',
                 '❤️ إنت و{0} صرتوا مرتبطين. موت واحد يعني موت الاثنين، وفوز واحد يعني فوز الاثنين.'],
 'HunterLynchedChoice': ['🏹 القرية قررت تعدمك، بس عدك طلقة أخيرة. منو تختار تطخ؟',
                         '🏹 القرية قررت تعدمك، لكن عدك طلقة أخيرة. منو تختار تطخ؟',
                         'نتيجة المواجهة: 🏹 القرية قررت تعدمك، بس عدك طلقة أخيرة. منو تختار تطخ؟',
                         'من أحداث الكيم: 🏹 القرية قررت تعدمك، بس عدك طلقة أخيرة. منو تختار تطخ؟',
                         'اللي صار بالمواجهة: 🏹 القرية قررت تعدمك، بس عدك طلقة أخيرة. منو تختار تطخ؟'],
 'HunterNoChoiceLynched': ['{0} ما لحق يستخدم طلقته الأخيرة قبل الإعدام.',
                           'نتيجة المواجهة: {0} ما لحق يستخدم طلقته الأخيرة قبل الإعدام.',
                           'من أحداث الكيم: {0} ما لحق يستخدم طلقته الأخيرة قبل الإعدام.',
                           'اللي صار بالمواجهة: {0} ما لحق يستخدم طلقته الأخيرة قبل الإعدام.',
                           'تفاصيل الحدث: {0} ما لحق يستخدم طلقته الأخيرة قبل الإعدام.'],
 'HunterSkipChoiceLynched': ['{0} انعدم واختار ما يستخدم طلقته الأخيرة.',
                             'نتيجة المواجهة: {0} انعدم واختار ما يستخدم طلقته الأخيرة.',
                             'من أحداث الكيم: {0} انعدم واختار ما يستخدم طلقته الأخيرة.',
                             'اللي صار بالمواجهة: {0} انعدم واختار ما يستخدم طلقته الأخيرة.',
                             'تفاصيل الحدث: {0} انعدم واختار ما يستخدم طلقته الأخيرة.'],
 'HunterKilledFinalLynched': ['🏹 قبل إعدامه، {0} استخدم طلقته الأخيرة وقتل {1}. {2}',
                              'نتيجة المواجهة: 🏹 قبل إعدامه، {0} استخدم طلقته الأخيرة وقتل {1}. {2}',
                              'من أحداث الكيم: 🏹 قبل إعدامه، {0} استخدم طلقته الأخيرة وقتل {1}. {2}',
                              'اللي صار بالمواجهة: 🏹 قبل إعدامه، {0} استخدم طلقته الأخيرة وقتل {1}. {2}',
                              'تفاصيل الحدث: 🏹 قبل إعدامه، {0} استخدم طلقته الأخيرة وقتل {1}. {2}'],
 'HunterShotChoice': ['🏹 انقتلت، بس عدك طلقة أخيرة. اختار اللاعب اللي تريد تطخه.',
                      '🏹 انقتلت، لكن عدك طلقة أخيرة. اختار اللاعب اللي تريد تطخه.',
                      '🏹 ماتت، بس عدك طلقة أخيرة. اختار اللاعب اللي تريد تطخه.',
                      '🏹 انقتلت، بس عدك طلقة أخيرة. اختار اللاعب اللي تختار تطخه.',
                      'نتيجة المواجهة: 🏹 انقتلت، بس عدك طلقة أخيرة. اختار اللاعب اللي تريد تطخه.'],
 'HunterNoChoiceShot': ['{0} مات قبل ما يلحق يستخدم طلقته الأخيرة.',
                        'نتيجة المواجهة: {0} مات قبل ما يلحق يستخدم طلقته الأخيرة.',
                        'من أحداث الكيم: {0} مات قبل ما يلحق يستخدم طلقته الأخيرة.',
                        'اللي صار بالمواجهة: {0} مات قبل ما يلحق يستخدم طلقته الأخيرة.',
                        'تفاصيل الحدث: {0} مات قبل ما يلحق يستخدم طلقته الأخيرة.'],
 'HunterSkipChoiceShot': ['{0} اختار ما يستخدم طلقته الأخيرة، وطلع من الكيم.',
                          'نتيجة المواجهة: {0} اختار ما يستخدم طلقته الأخيرة، وطلع من الكيم.',
                          'من أحداث الكيم: {0} اختار ما يستخدم طلقته الأخيرة، وطلع من الكيم.',
                          'اللي صار بالمواجهة: {0} اختار ما يستخدم طلقته الأخيرة، وطلع من الكيم.',
                          'تفاصيل الحدث: {0} اختار ما يستخدم طلقته الأخيرة، وطلع من الكيم.'],
 'HunterKilledFinalShot': ['🏹 بآخر لحظة، {0} طخ {1} وقتله قبل لا يموت. {2}',
                           'نتيجة المواجهة: 🏹 بآخر لحظة، {0} طخ {1} وقتله قبل لا يموت. {2}',
                           'من أحداث الكيم: 🏹 بآخر لحظة، {0} طخ {1} وقتله قبل لا يموت. {2}',
                           'اللي صار بالمواجهة: 🏹 بآخر لحظة، {0} طخ {1} وقتله قبل لا يموت. {2}',
                           'تفاصيل الحدث: 🏹 بآخر لحظة، {0} طخ {1} وقتله قبل لا يموت. {2}'],
 'HunterShotWolfMulti': ['الذيابة هاجمت الصياد، بس خسرت واحد منها. الصياد قتل الذيب {0}.',
                         'الذيابة هاجمت الصياد، لكن خسرت واحد منها. الصياد قتل الذيب {0}.',
                         'نتيجة المواجهة: الذيابة هاجمت الصياد، بس خسرت واحد منها. الصياد قتل الذيب {0}.',
                         'من أحداث الكيم: الذيابة هاجمت الصياد، بس خسرت واحد منها. الصياد قتل الذيب {0}.',
                         'اللي صار بالمواجهة: الذيابة هاجمت الصياد، بس خسرت واحد منها. الصياد قتل الذيب {0}.'],
 'HunterShotWolf': ['الذيب هاجم الصياد، بس الصياد گدر يقتل {0} بالمواجهة الأخيرة.',
                    'الذيب هاجم الصياد، لكن الصياد گدر يقتل {0} بالمواجهة الأخيرة.',
                    'نتيجة المواجهة: الذيب هاجم الصياد، بس الصياد گدر يقتل {0} بالمواجهة الأخيرة.',
                    'من أحداث الكيم: الذيب هاجم الصياد، بس الصياد گدر يقتل {0} بالمواجهة الأخيرة.',
                    'اللي صار بالمواجهة: الذيب هاجم الصياد، بس الصياد گدر يقتل {0} بالمواجهة الأخيرة.'],
 'SerialKillerKilledWolf': ['🔪 الذيابة راحت للصيد، بس واجهت السفّاح وخسرت {0}.',
                            '🔪 الذيابة راحت للصيد، لكن واجهت السفّاح وخسرت {0}.',
                            'نتيجة المواجهة: 🔪 الذيابة راحت للصيد، بس واجهت السفّاح وخسرت {0}.',
                            'من أحداث الكيم: 🔪 الذيابة راحت للصيد، بس واجهت السفّاح وخسرت {0}.',
                            'اللي صار بالمواجهة: 🔪 الذيابة راحت للصيد، بس واجهت السفّاح وخسرت {0}.'],
 'DefaultKilled': ['🔪 السفّاح تحرّك بالليل، وراح ضحيته {0}. {1}',
                   '🔪 الخطر مو بس من الذيابة؛ السفّاح قتل {0}. {1}',
                   '🔪 صبحنا على خبر مقتل {0} على إيد السفّاح. {1}',
                   '🔪 ليلة ثانية انتهت بقتل لاعب. السفّاح اختار {0}. {1}',
                   '🔪 السفّاح نفذ هجومه، و{0} فارق القرية. {1}'],
 'GuardBlockedKiller': ['حاولت تقتل {0}، بس الحارس وقف بطريقك ومنع الهجوم.',
                        'حاولت تقتل {0}، لكن الحارس وقف بطريقك ومنع الهجوم.',
                        '🛡️ تقرير الحراسة: حاولت تقتل {0}، بس الحارس وقف بطريقك ومنع الهجوم.',
                        'نتيجة الحماية: حاولت تقتل {0}، بس الحارس وقف بطريقك ومنع الهجوم.',
                        'هذا اللي صار بالحراسة: حاولت تقتل {0}، بس الحارس وقف بطريقك ومنع الهجوم.'],
 'CultConvertHunter': ['{0} حاول يضم {1} للطايفة، بس طلع الصياد وقتله.',
                       '{0} حاول يضم {1} للطايفة، لكن طلع الصياد وقتله.',
                       'من أحداث الطايفة: {0} حاول يضم {1} للطايفة، بس طلع الصياد وقتله.',
                       'نتيجة المحاولة: {0} حاول يضم {1} للطايفة، بس طلع الصياد وقتله.',
                       'اللي صار ويا الطايفة: {0} حاول يضم {1} للطايفة، بس طلع الصياد وقتله.'],
 'CultConvertSerialKiller': ['الطايفة حاولت تضم {1}، بس طلع السفّاح وقتل العضو {0}.',
                             'الطايفة حاولت تضم {1}، لكن طلع السفّاح وقتل العضو {0}.',
                             'من أحداث الطايفة: الطايفة حاولت تضم {1}، بس طلع السفّاح وقتل العضو {0}.',
                             'نتيجة المحاولة: الطايفة حاولت تضم {1}، بس طلع السفّاح وقتل العضو {0}.',
                             'اللي صار ويا الطايفة: الطايفة حاولت تضم {1}، بس طلع السفّاح وقتل العضو {0}.'],
 'GuardKiller': ['حاولت تحرس السفّاح، لكنه هاجمك وقتلك.',
                 '🛡️ تقرير الحراسة: حاولت تحرس السفّاح، لكنه هاجمك وقتلك.',
                 'نتيجة الحماية: حاولت تحرس السفّاح، لكنه هاجمك وقتلك.',
                 'هذا اللي صار بالحراسة: حاولت تحرس السفّاح، لكنه هاجمك وقتلك.',
                 'من أحداث الحراسة: حاولت تحرس السفّاح، لكنه هاجمك وقتلك.'],
 'HarlotFuckKiller': ['زرت {0}، وطلع هو السفّاح. {0} قتلك قبل لا ترجع.',
                      'من أحداث الزيارة: زرت {0}، وطلع هو السفّاح. {0} قتلك قبل لا ترجع.',
                      'نتيجة الزيارة: زرت {0}، وطلع هو السفّاح. {0} قتلك قبل لا ترجع.',
                      'هذا اللي صار بالزيارة: زرت {0}، وطلع هو السفّاح. {0} قتلك قبل لا ترجع.',
                      'تفاصيل الزيارة: زرت {0}، وطلع هو السفّاح. {0} قتلك قبل لا ترجع.'],
 'HarlotFuckKillerPublic': ['أهل القرية لگوا {0} ميت من طعنات السفّاح.',
                            'من أحداث الزيارة: أهل القرية لگوا {0} ميت من طعنات السفّاح.',
                            'نتيجة الزيارة: أهل القرية لگوا {0} ميت من طعنات السفّاح.',
                            'هذا اللي صار بالزيارة: أهل القرية لگوا {0} ميت من طعنات السفّاح.',
                            'تفاصيل الزيارة: أهل القرية لگوا {0} ميت من طعنات السفّاح.'],
 'DGToMason': ['المتقمّص {0} صار بنّاء، مثلك.',
               'تغيّر بالدور: المتقمّص {0} صار بنّاء، مثلك.',
               'تحوّل جديد: المتقمّص {0} صار بنّاء، مثلك.',
               'الدور تبدّل: المتقمّص {0} صار بنّاء، مثلك.',
               'هسه تغير الوضع: المتقمّص {0} صار بنّاء، مثلك.'],
 'DGTransformToMason': ['مات {0}، وإنت صرت بنّاء. رفاقك إذا موجودين: {1}.',
                        'تغيّر بالدور: مات {0}، وإنت صرت بنّاء. رفاقك إذا موجودين: {1}.',
                        'تحوّل جديد: مات {0}، وإنت صرت بنّاء. رفاقك إذا موجودين: {1}.',
                        'الدور تبدّل: مات {0}، وإنت صرت بنّاء. رفاقك إذا موجودين: {1}.',
                        'هسه تغير الوضع: مات {0}، وإنت صرت بنّاء. رفاقك إذا موجودين: {1}.'],
 'DGToCult': ['المتقمّص {0} صار عضو بالطايفة، مثلك.',
              'تغيّر بالدور: المتقمّص {0} صار عضو بالطايفة، مثلك.',
              'تحوّل جديد: المتقمّص {0} صار عضو بالطايفة، مثلك.',
              'الدور تبدّل: المتقمّص {0} صار عضو بالطايفة، مثلك.',
              'هسه تغير الوضع: المتقمّص {0} صار عضو بالطايفة، مثلك.'],
 'DGTransformToCult': ['مات {0}، وإنت صرت عضو بالطايفة. رفاقك: {1}.',
                       'تغيّر بالدور: مات {0}، وإنت صرت عضو بالطايفة. رفاقك: {1}.',
                       'تحوّل جديد: مات {0}، وإنت صرت عضو بالطايفة. رفاقك: {1}.',
                       'الدور تبدّل: مات {0}، وإنت صرت عضو بالطايفة. رفاقك: {1}.',
                       'هسه تغير الوضع: مات {0}، وإنت صرت عضو بالطايفة. رفاقك: {1}.'],
 'DGToWolf': ['المتقمّص {0} صار ذيب، مثلك.',
              'تغيّر بالدور: المتقمّص {0} صار ذيب، مثلك.',
              'تحوّل جديد: المتقمّص {0} صار ذيب، مثلك.',
              'الدور تبدّل: المتقمّص {0} صار ذيب، مثلك.',
              'هسه تغير الوضع: المتقمّص {0} صار ذيب، مثلك.'],
 'DGTransformToWolf': ['مات {0}، وإنت صرت ذيب. رفاقك الجدد: {1}.',
                       'تغيّر بالدور: مات {0}، وإنت صرت ذيب. رفاقك الجدد: {1}.',
                       'تحوّل جديد: مات {0}، وإنت صرت ذيب. رفاقك الجدد: {1}.',
                       'الدور تبدّل: مات {0}، وإنت صرت ذيب. رفاقك الجدد: {1}.',
                       'هسه تغير الوضع: مات {0}، وإنت صرت ذيب. رفاقك الجدد: {1}.'],
 'SerialKillerWins': ['🏆 السفّاح فاز! لعب لحسابه لحد ما حسم المواجهة الأخيرة.',
                      '🏆 ختام الكيم: 🏆 السفّاح فاز! لعب لحسابه لحد ما حسم المواجهة الأخيرة.',
                      'المواجهة الأخيرة: 🏆 السفّاح فاز! لعب لحسابه لحد ما حسم المواجهة الأخيرة.',
                      'النتيجة النهائية: 🏆 السفّاح فاز! لعب لحسابه لحد ما حسم المواجهة الأخيرة.',
                      'هنا انتهت السالفة: 🏆 السفّاح فاز! لعب لحسابه لحد ما حسم المواجهة الأخيرة.'],
 'AskKill': ['🔪 منو تختار تقتل هالليلة؟',
             '🔪 حدّد ضحيتك قبل لا يخلص الليل.',
             '🔪 على بيت منو تريد تروح هالليلة؟ اختار هدفك.',
             '🔪 دز اختيارك للضحية اللي تريد تقتلها.',
             '🔪 وقت الحركة، منو هدفك هالليلة؟'],
 'LoverDied': ['💔 من مات {0}، انتهى مصير {1} وياه. {2}',
               '💔 {0} فارق الكيم، وبسبب ارتباطهم مات {1} وياه. {2}',
               '💔 موت {0} جرّ وياه موت {1}. {2}',
               '💔 القرية خسرت اثنين بسبب المصير المشترك: مات {0} ومات وراه {1}. {2}',
               '💔 ما گدر مصير {1} ينفصل عن {0}؛ من مات {0} انتهى دور {1}. {2}'],
 'AskDoppelganger': ['منو تختار حتى تستلم دوره إذا مات؟',
                     'اختيارك هسه: منو تختار حتى تستلم دوره إذا مات؟',
                     'القرار إلك: منو تختار حتى تستلم دوره إذا مات؟',
                     'دورك تختار: منو تختار حتى تستلم دوره إذا مات؟',
                     'حدّد اختيارك: منو تختار حتى تستلم دوره إذا مات؟'],
 'AskCupid1': ['❤️ اختار أول لاعب من العاشقين.',
               'اختيارك هسه: ❤️ اختار أول لاعب من العاشقين.',
               'القرار إلك: ❤️ اختار أول لاعب من العاشقين.',
               'دورك تختار: ❤️ اختار أول لاعب من العاشقين.',
               'حدّد اختيارك: ❤️ اختار أول لاعب من العاشقين.'],
 'AskCupid2': ['❤️ اختار ثاني لاعب حتى تربط مصيره بالأول.',
               'اختيارك هسه: ❤️ اختار ثاني لاعب حتى تربط مصيره بالأول.',
               'القرار إلك: ❤️ اختار ثاني لاعب حتى تربط مصيره بالأول.',
               'دورك تختار: ❤️ اختار ثاني لاعب حتى تربط مصيره بالأول.',
               'حدّد اختيارك: ❤️ اختار ثاني لاعب حتى تربط مصيره بالأول.'],
 'NewWCRoleModel': ['إنت هسه الولد المتوحّش، وقدوتك {0}.',
                    'تغيّر بالدور: إنت هسه الولد المتوحّش، وقدوتك {0}.',
                    'تحوّل جديد: إنت هسه الولد المتوحّش، وقدوتك {0}.',
                    'الدور تبدّل: إنت هسه الولد المتوحّش، وقدوتك {0}.',
                    'هسه تغير الوضع: إنت هسه الولد المتوحّش، وقدوتك {0}.'],
 'LoversWin': ['🏆 العاشقين فازوا! ظلوا سوا لحد ما حسموا الكيم رغم كل الخطر.',
               '🏆 ختام الكيم: 🏆 العاشقين فازوا! ظلوا سوا لحد ما حسموا الكيم رغم كل الخطر.',
               'المواجهة الأخيرة: 🏆 العاشقين فازوا! ظلوا سوا لحد ما حسموا الكيم رغم كل الخطر.',
               'النتيجة النهائية: 🏆 العاشقين فازوا! ظلوا سوا لحد ما حسموا الكيم رغم كل الخطر.',
               'هنا انتهت السالفة: 🏆 العاشقين فازوا! ظلوا سوا لحد ما حسموا الكيم رغم كل الخطر.'],
 'HunterKilledVisiter': ['{0} حاول يزور الصياد، بس الصياد طخه وقتله. {1}',
                         '{0} حاول يزور الصياد، لكن الصياد طخه وقتله. {1}',
                         'نتيجة المواجهة: {0} حاول يزور الصياد، بس الصياد طخه وقتله. {1}',
                         'من أحداث الكيم: {0} حاول يزور الصياد، بس الصياد طخه وقتله. {1}',
                         'اللي صار بالمواجهة: {0} حاول يزور الصياد، بس الصياد طخه وقتله. {1}'],
 'CultAttempt': ['أحد أعضاء الطايفة حاول يضمك، بس ما نجحت محاولته.',
                 'أحد أعضاء الطايفة حاول يضمك، لكن ما نجحت محاولته.',
                 'أحد أعضاء الطايفة حاول يضمك، بس فشلت محاولته.',
                 'من أحداث الطايفة: أحد أعضاء الطايفة حاول يضمك، بس ما نجحت محاولته.',
                 'نتيجة المحاولة: أحد أعضاء الطايفة حاول يضمك، بس ما نجحت محاولته.'],
 'NotifyNewGame': ['بدا كيم جديد بكروب {0}.',
                   'اللي صار: بدا كيم جديد بكروب {0}.',
                   'هسه الخبر: بدا كيم جديد بكروب {0}.',
                   'من أحداث الكيم: بدا كيم جديد بكروب {0}.',
                   'تفاصيل الحدث: بدا كيم جديد بكروب {0}.'],
 'SerialKillerWinsOverpower': ['بقي {0} و{1}، والسفّاح {0} قضى على آخر منافس إله.',
                               '🏆 ختام الكيم: بقي {0} و{1}، والسفّاح {0} قضى على آخر منافس إله.',
                               'المواجهة الأخيرة: بقي {0} و{1}، والسفّاح {0} قضى على آخر منافس إله.',
                               'النتيجة النهائية: بقي {0} و{1}، والسفّاح {0} قضى على آخر منافس إله.',
                               'هنا انتهت السالفة: بقي {0} و{1}، والسفّاح {0} قضى على آخر منافس إله.'],
 'NoWinner': ['انتهى الكيم وماكو فريق گدر يفوز هالمرة.',
              'اللي صار: انتهى الكيم وماكو فريق گدر يفوز هالمرة.',
              'هسه الخبر: انتهى الكيم وماكو فريق گدر يفوز هالمرة.',
              'من أحداث الكيم: انتهى الكيم وماكو فريق گدر يفوز هالمرة.',
              'تفاصيل الحدث: انتهى الكيم وماكو فريق گدر يفوز هالمرة.'],
 'SKHunterEnd': ['بالمواجهة الأخيرة بين {0} و{1}، واحد سفّاح والثاني صياد. الاثنين قتلوا بعض وما بقى فائز.',
                 '🏆 ختام الكيم: بالمواجهة الأخيرة بين {0} و{1}، واحد سفّاح والثاني صياد. الاثنين قتلوا بعض وما بقى '
                 'فائز.',
                 'المواجهة الأخيرة: بالمواجهة الأخيرة بين {0} و{1}، واحد سفّاح والثاني صياد. الاثنين قتلوا بعض وما بقى '
                 'فائز.',
                 'النتيجة النهائية: بالمواجهة الأخيرة بين {0} و{1}، واحد سفّاح والثاني صياد. الاثنين قتلوا بعض وما بقى '
                 'فائز.',
                 'هنا انتهت السالفة: بالمواجهة الأخيرة بين {0} و{1}، واحد سفّاح والثاني صياد. الاثنين قتلوا بعض وما '
                 'بقى فائز.'],
 'RoleModelChosen': ['ما اخترت بالوقت، فالبوت اختار {0} بدالك.',
                     'اللي صار: ما اخترت بالوقت، فالبوت اختار {0} بدالك.',
                     'هسه الخبر: ما اخترت بالوقت، فالبوت اختار {0} بدالك.',
                     'من أحداث الكيم: ما اخترت بالوقت، فالبوت اختار {0} بدالك.',
                     'تفاصيل الحدث: ما اخترت بالوقت، فالبوت اختار {0} بدالك.'],
 'IdleCount': ['{0} طلع من الكيم بسبب عدم التصويت {1} مرة خلال آخر 24 ساعة.',
               'اللي صار: {0} طلع من الكيم بسبب عدم التصويت {1} مرة خلال آخر 24 ساعة.',
               'هسه الخبر: {0} طلع من الكيم بسبب عدم التصويت {1} مرة خلال آخر 24 ساعة.',
               'من أحداث الكيم: {0} طلع من الكيم بسبب عدم التصويت {1} مرة خلال آخر 24 ساعة.',
               'تفاصيل الحدث: {0} طلع من الكيم بسبب عدم التصويت {1} مرة خلال آخر 24 ساعة.'],
 'PrinceLynched': ['👑 قبل الإعدام كشف {0} ختمه! طلع الأمير وانلغى إعدامه.',
                   '👑 بآخر لحظة، {0} أثبت إنه الأمير. القرية ما گدرت تعدمه.',
                   '👑 المشنقة كانت بانتظار {0}، بس انكشف دوره كأمير ونجا.',
                   '👑 تبدّل القرار بآخر لحظة. {0} طلع الأمير، وانلغى الإعدام.',
                   '👑 {0} كشف هويته الملكية قبل لا ينعدم. الأمير نجا هالمرة.'],
 'SorcererOther': ['كشفت {0}، وعرفت إنه مو العرّاف ولا ذيب.',
                   'نتيجة التحري: كشفت {0}، وعرفت إنه مو العرّاف ولا ذيب.',
                   'معلومة جديدة: كشفت {0}، وعرفت إنه مو العرّاف ولا ذيب.',
                   'هذا اللي انكشف: كشفت {0}، وعرفت إنه مو العرّاف ولا ذيب.',
                   'نتيجة قدرتك: كشفت {0}، وعرفت إنه مو العرّاف ولا ذيب.'],
 'MayorReveal': ['📜 {0} كشف هويته وطلع المختار! من هسه صوته بالإعدام بصوتين.',
                 '📜 أهل القرية عرفوا مختارهم: {0}. صوته ينحسب بصوتين بالإعدام.',
                 '📜 {0} أظهر ختم المختار، وصار صوته بالإعدام مضاعف.',
                 '📜 هسه انكشفت هوية المختار: {0}. بكل إعدام صوته يساوي صوتين.',
                 '📜 {0} أعلن دوره للكل: المختار. بالإعدام صوته ينحسب مرتين.'],
 'AskMayor': ['إذا تريد تكشف إنك المختار، دوس زر الكشف.',
              'اختيارك هسه: إذا تريد تكشف إنك المختار، دوس زر الكشف.',
              'القرار إلك: إذا تريد تكشف إنك المختار، دوس زر الكشف.',
              'دورك تختار: إذا تريد تكشف إنك المختار، دوس زر الكشف.',
              'حدّد اختيارك: إذا تريد تكشف إنك المختار، دوس زر الكشف.'],
 'SpreadDust': ['⚒️ تريد تنثر الفضة اليوم حتى تمنع هجوم الذيابة هالليلة؟',
                '⚒️ عدك فرصة توقف هجوم القطيع بالفضة. تستخدمها اليوم؟',
                '⚒️ إذا تريد تمنع الذيابة من الهجوم بالليل، انثر فضتك.',
                '⚒️ فكّر بالوقت المناسب: تنثر الفضة هسه لو تخليها؟',
                '⚒️ تگدر تمنع هجوم الذيابة لهالليلة. تريد تفعّل الفضة؟'],
 'BlacksmithSpreadSilver': ['⚒️ {0} نثر الفضة بالقرية! هالليلة الذيابة ما تگدر تهاجم.',
                            '⚒️ الحداد {0} استخدم فضته. القطيع راح يظل عاجز عن الهجوم هالليلة.',
                            '⚒️ {0} أخذ قراره ونثر الفضة. القرية مأمّنة من هجوم الذيابة هالليلة.',
                            '⚒️ الفضة انتشرت بكل مكان على إيد {0}. الذيابة فقدت قدرتها على الهجوم هالليلة.',
                            '⚒️ {0} وقف خطط الذيابة بفضته. ماكو هجوم من القطيع هالليلة.'],
 'PlayerBittenWolves': ['{1} زعيم الذيابة اختار يعض {0} بدل قتله. العدوى راح تحوّله لذيب الليلة الجاية.',
                        'اللي صار: {1} زعيم الذيابة اختار يعض {0} بدل قتله. العدوى راح تحوّله لذيب الليلة الجاية.',
                        'هسه الخبر: {1} زعيم الذيابة اختار يعض {0} بدل قتله. العدوى راح تحوّله لذيب الليلة الجاية.',
                        'من أحداث الكيم: {1} زعيم الذيابة اختار يعض {0} بدل قتله. العدوى راح تحوّله لذيب الليلة '
                        'الجاية.',
                        'تفاصيل الحدث: {1} زعيم الذيابة اختار يعض {0} بدل قتله. العدوى راح تحوّله لذيب الليلة الجاية.'],
 'PlayerBitten': ['🐺 زعيم الذيابة اختار يعديك بدل ما يقتلك. الليلة الجاية تتحول لذيب.',
                  'اللي صار: 🐺 زعيم الذيابة اختار يعديك بدل ما يقتلك. الليلة الجاية تتحول لذيب.',
                  'هسه الخبر: 🐺 زعيم الذيابة اختار يعديك بدل ما يقتلك. الليلة الجاية تتحول لذيب.',
                  'من أحداث الكيم: 🐺 زعيم الذيابة اختار يعديك بدل ما يقتلك. الليلة الجاية تتحول لذيب.',
                  'تفاصيل الحدث: 🐺 زعيم الذيابة اختار يعديك بدل ما يقتلك. الليلة الجاية تتحول لذيب.'],
 'BittenTurned': ['🐺 حلّ الليل واكتمل التحوّل. هسه إنت ذيب.',
                  'تغيّر بالدور: 🐺 حلّ الليل واكتمل التحوّل. هسه إنت ذيب.',
                  'تحوّل جديد: 🐺 حلّ الليل واكتمل التحوّل. هسه إنت ذيب.',
                  'الدور تبدّل: 🐺 حلّ الليل واكتمل التحوّل. هسه إنت ذيب.',
                  'هسه تغير الوضع: 🐺 حلّ الليل واكتمل التحوّل. هسه إنت ذيب.'],
 'DGTransformToAlpha': ['مات {0}، وإنت صرت زعيم الذيابة. رفاقك الجدد: {1}.',
                        'تغيّر بالدور: مات {0}، وإنت صرت زعيم الذيابة. رفاقك الجدد: {1}.',
                        'تحوّل جديد: مات {0}، وإنت صرت زعيم الذيابة. رفاقك الجدد: {1}.',
                        'الدور تبدّل: مات {0}، وإنت صرت زعيم الذيابة. رفاقك الجدد: {1}.',
                        'هسه تغير الوضع: مات {0}، وإنت صرت زعيم الذيابة. رفاقك الجدد: {1}.'],
 'DGTransformToWolfCub': ['مات {0}، وإنت صرت جرو الذيب. رفاقك: {1}.',
                          'تغيّر بالدور: مات {0}، وإنت صرت جرو الذيب. رفاقك: {1}.',
                          'تحوّل جديد: مات {0}، وإنت صرت جرو الذيب. رفاقك: {1}.',
                          'الدور تبدّل: مات {0}، وإنت صرت جرو الذيب. رفاقك: {1}.',
                          'هسه تغير الوضع: مات {0}، وإنت صرت جرو الذيب. رفاقك: {1}.'],
 'CultConvertWolf': ['{0} حاول يضم {1} للطايفة، بس طلع ذيب وقتله.',
                     '{0} حاول يضم {1} للطايفة، لكن طلع ذيب وقتله.',
                     'من أحداث الطايفة: {0} حاول يضم {1} للطايفة، بس طلع ذيب وقتله.',
                     'نتيجة المحاولة: {0} حاول يضم {1} للطايفة، بس طلع ذيب وقتله.',
                     'اللي صار ويا الطايفة: {0} حاول يضم {1} للطايفة، بس طلع ذيب وقتله.'],
 'HarlotFuckedKilledPublic': ['{0} زار بيت {1} بينما السفّاح يهاجمه، وانقتل بالزيارة.',
                              '{0} زار بيت {1} بينما السفّاح يهاجمه، ومات بالزيارة.',
                              'من أحداث الزيارة: {0} زار بيت {1} بينما السفّاح يهاجمه، وانقتل بالزيارة.',
                              'نتيجة الزيارة: {0} زار بيت {1} بينما السفّاح يهاجمه، وانقتل بالزيارة.',
                              'هذا اللي صار بالزيارة: {0} زار بيت {1} بينما السفّاح يهاجمه، وانقتل بالزيارة.'],
 'SerialKillerKilledCH': ['صيّاد الطايفة {0} راح يتحرى عن السفّاح، بس السفّاح قتله.',
                          'صيّاد الطايفة {0} راح يتحرى عن السفّاح، لكن السفّاح قتله.',
                          'نتيجة المواجهة: صيّاد الطايفة {0} راح يتحرى عن السفّاح، بس السفّاح قتله.',
                          'من أحداث الكيم: صيّاد الطايفة {0} راح يتحرى عن السفّاح، بس السفّاح قتله.',
                          'اللي صار بالمواجهة: صيّاد الطايفة {0} راح يتحرى عن السفّاح، بس السفّاح قتله.'],
 'CultConvertWolfPublic': ['الطايفة حاولت تضم ذيب، وأحدث عضو عندها {0} انقتل بالمحاولة.',
                           'الطايفة حاولت تضم ذيب، وأحدث عضو عندها {0} مات بالمحاولة.',
                           'من أحداث الطايفة: الطايفة حاولت تضم ذيب، وأحدث عضو عندها {0} انقتل بالمحاولة.',
                           'نتيجة المحاولة: الطايفة حاولت تضم ذيب، وأحدث عضو عندها {0} انقتل بالمحاولة.',
                           'اللي صار ويا الطايفة: الطايفة حاولت تضم ذيب، وأحدث عضو عندها {0} انقتل بالمحاولة.'],
 'CultConvertKillerPublic': ['الطايفة حاولت تضم السفّاح، لكنه قتل العضو {0}.',
                             'من أحداث الطايفة: الطايفة حاولت تضم السفّاح، لكنه قتل العضو {0}.',
                             'نتيجة المحاولة: الطايفة حاولت تضم السفّاح، لكنه قتل العضو {0}.',
                             'اللي صار ويا الطايفة: الطايفة حاولت تضم السفّاح، لكنه قتل العضو {0}.',
                             'تفاصيل الحدث: الطايفة حاولت تضم السفّاح، لكنه قتل العضو {0}.'],
 'GAGuardedKiller': ['الحارس {0} حاول يحمي السفّاح، بس السفّاح قتله.',
                     'الحارس {0} حاول يحمي السفّاح، لكن السفّاح قتله.',
                     '🛡️ تقرير الحراسة: الحارس {0} حاول يحمي السفّاح، بس السفّاح قتله.',
                     'نتيجة الحماية: الحارس {0} حاول يحمي السفّاح، بس السفّاح قتله.',
                     'هذا اللي صار بالحراسة: الحارس {0} حاول يحمي السفّاح، بس السفّاح قتله.'],
 'GAGuardedWolf': ['الحارس {0} اختار يحمي ذيب، وانقتل على إيده.',
                   'الحارس {0} اختار يحمي ذيب، ومات على إيده.',
                   '🛡️ تقرير الحراسة: الحارس {0} اختار يحمي ذيب، وانقتل على إيده.',
                   'نتيجة الحماية: الحارس {0} اختار يحمي ذيب، وانقتل على إيده.',
                   'هذا اللي صار بالحراسة: الحارس {0} اختار يحمي ذيب، وانقتل على إيده.'],
 'HunterKillsWolfEnd': ['بالمواجهة الأخيرة، الصياد {0} گدر يقتل الذيب {1} وحسم الكيم للقرية.',
                        '🏆 ختام الكيم: بالمواجهة الأخيرة، الصياد {0} گدر يقتل الذيب {1} وحسم الكيم للقرية.',
                        'المواجهة الأخيرة: بالمواجهة الأخيرة، الصياد {0} گدر يقتل الذيب {1} وحسم الكيم للقرية.',
                        'النتيجة النهائية: بالمواجهة الأخيرة، الصياد {0} گدر يقتل الذيب {1} وحسم الكيم للقرية.',
                        'هنا انتهت السالفة: بالمواجهة الأخيرة، الصياد {0} گدر يقتل الذيب {1} وحسم الكيم للقرية.'],
 'WolfKillsHunterEnd': ['آخر مواجهة صارت بين الصياد {0} والذيب {1}، والذيب قتل الصياد وحسمها.',
                        '🏆 ختام الكيم: آخر مواجهة صارت بين الصياد {0} والذيب {1}، والذيب قتل الصياد وحسمها.',
                        'المواجهة الأخيرة: آخر مواجهة صارت بين الصياد {0} والذيب {1}، والذيب قتل الصياد وحسمها.',
                        'النتيجة النهائية: آخر مواجهة صارت بين الصياد {0} والذيب {1}، والذيب قتل الصياد وحسمها.',
                        'هنا انتهت السالفة: آخر مواجهة صارت بين الصياد {0} والذيب {1}، والذيب قتل الصياد وحسمها.'],
 'CHKillsCultistEnd': ['آخر مواجهة جمعت {0} و{1}. صيّاد الطايفة {1} قتل عضو الطايفة {0}.',
                       '🏆 ختام الكيم: آخر مواجهة جمعت {0} و{1}. صيّاد الطايفة {1} قتل عضو الطايفة {0}.',
                       'المواجهة الأخيرة: آخر مواجهة جمعت {0} و{1}. صيّاد الطايفة {1} قتل عضو الطايفة {0}.',
                       'النتيجة النهائية: آخر مواجهة جمعت {0} و{1}. صيّاد الطايفة {1} قتل عضو الطايفة {0}.',
                       'هنا انتهت السالفة: آخر مواجهة جمعت {0} و{1}. صيّاد الطايفة {1} قتل عضو الطايفة {0}.'],
 'TannerEnd': ['{0} بقى وحده بالقرية، وما گدر يحقق هدفه بالإعدام. انتهى الكيم بدون انتصاره.',
               '{0} بقى وحده بالقرية، وما تمكّن يحقق هدفه بالإعدام. انتهى الكيم بدون انتصاره.',
               '🏆 ختام الكيم: {0} بقى وحده بالقرية، وما گدر يحقق هدفه بالإعدام. انتهى الكيم بدون انتصاره.',
               'المواجهة الأخيرة: {0} بقى وحده بالقرية، وما گدر يحقق هدفه بالإعدام. انتهى الكيم بدون انتصاره.',
               'النتيجة النهائية: {0} بقى وحده بالقرية، وما گدر يحقق هدفه بالإعدام. انتهى الكيم بدون انتصاره.'],
 'SorcererEnd': ['{0} بقى وحده بعد موت الذيابة، فغادر القرية بعدما ضاعت فرصته بالفوز.',
                 '🏆 ختام الكيم: {0} بقى وحده بعد موت الذيابة، فغادر القرية بعدما ضاعت فرصته بالفوز.',
                 'المواجهة الأخيرة: {0} بقى وحده بعد موت الذيابة، فغادر القرية بعدما ضاعت فرصته بالفوز.',
                 'النتيجة النهائية: {0} بقى وحده بعد موت الذيابة، فغادر القرية بعدما ضاعت فرصته بالفوز.',
                 'هنا انتهت السالفة: {0} بقى وحده بعد موت الذيابة، فغادر القرية بعدما ضاعت فرصته بالفوز.'],
 'DGTransformToLycan': ['مات {0}، وإنت صرت الذيب المتنكّر. رفاقك: {1}.',
                        'تغيّر بالدور: مات {0}، وإنت صرت الذيب المتنكّر. رفاقك: {1}.',
                        'تحوّل جديد: مات {0}، وإنت صرت الذيب المتنكّر. رفاقك: {1}.',
                        'الدور تبدّل: مات {0}، وإنت صرت الذيب المتنكّر. رفاقك: {1}.',
                        'هسه تغير الوضع: مات {0}، وإنت صرت الذيب المتنكّر. رفاقك: {1}.'],
 'NegSeerSees': ['🔮 نتيجة التخمين: {0} مو {1}. هذا استبعاد، مو كشف مباشر.',
                 '🔮 قدرتك استبعدت دور {1} عن {0}، بس بعدها ما تحدد دوره الحقيقي.',
                 '🔮 المعلومة اللي حصلت عليها: {0} ما عنده دور {1}.',
                 '🔮 عرفت شي عن {0}: دوره مو {1}. هسه استبعد هالاحتمال.',
                 '🔮 من الأدوار الحية، عرفت إن {1} مو دور {0}.'],
 'AskSandman': ['💤 تريد تستخدم قدرتك وتنوّم الكل هالليلة؟',
                '💤 تگدر توقف القدرات الليلية بالتنويم، تستخدمها اليوم؟',
                '💤 تريد تخلي هالليلة تمر بدون قدرات؟ استخدم زر التنويم.',
                '💤 إذا تريد تنوّم القرية هالليلة، فعّل قدرتك.',
                '💤 القرار إلك: تنوّم الكل الليلة لو تنتظر؟'],
 'SandmanSleepAll': ['💤 {0} استخدم قدرته ونوّم القرية. هالليلة ماكو قدرات ليلية.',
                     '💤 بقدرة {0}، الكل دخل بنوم عميق. القدرات الليلية متوقفة.',
                     '💤 {0} خلّى القرية تنام. الليلة تمر بدون استعمال القدرات الليلية.',
                     '💤 المنوّم {0} أخذ قراره، والكل راح ينام بدل ما يستخدم قدرته بالليل.',
                     '💤 {0} فعّل التنويم، فماكو أحد يگدر يستخدم قدرته هالليلة.'],
 'SandmanNight': ['الكل نام بسبب المنوّم، فهالليلة تمر بدون قدرات.',
                  'الكل نام بسبب المنوّم، فالليلة تمر بدون قدرات.',
                  'اللي صار: الكل نام بسبب المنوّم، فهالليلة تمر بدون قدرات.',
                  'هسه الخبر: الكل نام بسبب المنوّم، فهالليلة تمر بدون قدرات.',
                  'من أحداث الكيم: الكل نام بسبب المنوّم، فهالليلة تمر بدون قدرات.'],
 'AskPacifist': ['🕊️ تريد تستخدم قدرتك حتى تلغي إعدام اليوم؟',
                 '🕊️ تگدر تمنع الإعدام اليوم، تريد تتدخل؟',
                 '🕊️ إذا تريد المشنقة تبقى فارغة، استخدم قدرتك.',
                 '🕊️ تريد تلغي تصويت الإعدام اليوم بقدرتك؟',
                 '🕊️ القرار إلك، تستخدم فرصة إلغاء الإعدام لو لا؟'],
 'PacifistNoLynch': ['🕊️ {0}، المسالم، أقنع أهل القرية يوقفون الإعدام اليوم.',
                     '🕊️ إعدام اليوم انلغى بعد تدخل المسالم {0}.',
                     '🕊️ {0} استخدم قدرة المسالم. المشنقة تبقى فارغة اليوم.',
                     '🕊️ القرية ما راح تعدم أحد اليوم؛ {0} أقنعهم يتراجعون.',
                     '🕊️ بفضل تدخل {0} المسالم، اليوم يمر بدون إعدام.'],
 'PacifistNoLynchNow': ['بسبب قدرة المسالم، اليوم يمر بدون إعدام.',
                        'اللي صار: بسبب قدرة المسالم، اليوم يمر بدون إعدام.',
                        'هسه الخبر: بسبب قدرة المسالم، اليوم يمر بدون إعدام.',
                        'من أحداث الكيم: بسبب قدرة المسالم، اليوم يمر بدون إعدام.',
                        'تفاصيل الحدث: بسبب قدرة المسالم، اليوم يمر بدون إعدام.'],
 'WolvesTriedToEatWiseElder': ['حاولتوا تفترسون {0} بس طلع الشيخ الحكيم! صد هجومكم وما عرف هويتكم.',
                               'حاولتوا تفترسون {0} لكن طلع الشيخ الحكيم! صد هجومكم وما عرف هويتكم.',
                               'نتيجة المواجهة: حاولتوا تفترسون {0} بس طلع الشيخ الحكيم! صد هجومكم وما عرف هويتكم.',
                               'من أحداث الكيم: حاولتوا تفترسون {0} بس طلع الشيخ الحكيم! صد هجومكم وما عرف هويتكم.',
                               'اللي صار بالمواجهة: حاولتوا تفترسون {0} بس طلع الشيخ الحكيم! صد هجومكم وما عرف '
                               'هويتكم.'],
 'WolvesAteWiseElderPM': ['الذيابة هاجمتك، بس صدّيت الهجوم. ما عرفت هويتهم.',
                          'الذيابة هاجمتك، لكن صدّيت الهجوم. ما عرفت هويتهم.',
                          'نتيجة المواجهة: الذيابة هاجمتك، بس صدّيت الهجوم. ما عرفت هويتهم.',
                          'من أحداث الكيم: الذيابة هاجمتك، بس صدّيت الهجوم. ما عرفت هويتهم.',
                          'اللي صار بالمواجهة: الذيابة هاجمتك، بس صدّيت الهجوم. ما عرفت هويتهم.'],
 'HunterKilledWiseElder': ['الصياد {0} قتل الشيخ الحكيم {1} بقدرته؛ وهسه فقد قدرته وصار قروي.',
                           'نتيجة المواجهة: الصياد {0} قتل الشيخ الحكيم {1} بقدرته؛ وهسه فقد قدرته وصار قروي.',
                           'من أحداث الكيم: الصياد {0} قتل الشيخ الحكيم {1} بقدرته؛ وهسه فقد قدرته وصار قروي.',
                           'اللي صار بالمواجهة: الصياد {0} قتل الشيخ الحكيم {1} بقدرته؛ وهسه فقد قدرته وصار قروي.',
                           'تفاصيل الحدث: الصياد {0} قتل الشيخ الحكيم {1} بقدرته؛ وهسه فقد قدرته وصار قروي.'],
 'GunnerShotWiseElder': ['المسلّح {0} طخ الشيخ الحكيم {1}، ففقد سلاحه وصار قروي.',
                         'اللي صار: المسلّح {0} طخ الشيخ الحكيم {1}، ففقد سلاحه وصار قروي.',
                         'هسه الخبر: المسلّح {0} طخ الشيخ الحكيم {1}، ففقد سلاحه وصار قروي.',
                         'من أحداث الكيم: المسلّح {0} طخ الشيخ الحكيم {1}، ففقد سلاحه وصار قروي.',
                         'تفاصيل الحدث: المسلّح {0} طخ الشيخ الحكيم {1}، ففقد سلاحه وصار قروي.'],
 'ThiefStealFailed': ['حاولت تسرق دور {0}، بس المحاولة ما نجحت.',
                      'حاولت تسرق دور {0}، لكن المحاولة ما نجحت.',
                      'حاولت تسرق دور {0}، بس المحاولة فشلت.',
                      'اللي صار: حاولت تسرق دور {0}، بس المحاولة ما نجحت.',
                      'هسه الخبر: حاولت تسرق دور {0}، بس المحاولة ما نجحت.'],
 'ThiefStealDead': ['حاولت تسرق دور {0}، بس طلع ميت من قبل.',
                    'حاولت تسرق دور {0}، لكن طلع ميت من قبل.',
                    'اللي صار: حاولت تسرق دور {0}، بس طلع ميت من قبل.',
                    'هسه الخبر: حاولت تسرق دور {0}، بس طلع ميت من قبل.',
                    'من أحداث الكيم: حاولت تسرق دور {0}، بس طلع ميت من قبل.'],
 'ThiefStoleYourRole': ['🎭 دورك انسرق. دورك الجديد: {0}.',
                        '🎭 الحرامي غيّر دورك، وصرت هسه {0}.',
                        '🎭 ما بقى عندك دورك القديم، دورك هسه {0}.',
                        '🎭 تبدّل دورك بسبب السرقة. إنت هسه {0}.',
                        '🎭 السرقة نجحت عليك. دورك اتغيّر إلى {0}.'],
 'ThiefStoleRole': ['🎭 نجحت السرقة! استلمت دور {0}.',
                    '🎭 محاولتك ما راحت بلاش، أخذت دور {0}.',
                    '🎭 قدرتك اشتغلت واستحوذت على دور {0}.',
                    '🎭 هسه سرقت دور {0} بنجاح.',
                    '🎭 نجحت خطتك، ودور {0} صار إلك.'],
 'ThiefToMason': ['{0} ما عاد رفيقك، و{1} صار البنّاء الجديد وياكم.',
                  'تغيّر بالدور: {0} ما عاد رفيقك، و{1} صار البنّاء الجديد وياكم.',
                  'تحوّل جديد: {0} ما عاد رفيقك، و{1} صار البنّاء الجديد وياكم.',
                  'الدور تبدّل: {0} ما عاد رفيقك، و{1} صار البنّاء الجديد وياكم.',
                  'هسه تغير الوضع: {0} ما عاد رفيقك، و{1} صار البنّاء الجديد وياكم.'],
 'ThiefTransformToMason': ['رفاقك البنّائين إذا موجودين: {0}.',
                           'اللي صار: رفاقك البنّائين إذا موجودين: {0}.',
                           'هسه الخبر: رفاقك البنّائين إذا موجودين: {0}.',
                           'من أحداث الكيم: رفاقك البنّائين إذا موجودين: {0}.',
                           'تفاصيل الحدث: رفاقك البنّائين إذا موجودين: {0}.'],
 'ThiefToCult': ['{0} ما عاد رفيقك، و{1} صار عضو الطايفة الجديد.',
                 'تغيّر بالدور: {0} ما عاد رفيقك، و{1} صار عضو الطايفة الجديد.',
                 'تحوّل جديد: {0} ما عاد رفيقك، و{1} صار عضو الطايفة الجديد.',
                 'الدور تبدّل: {0} ما عاد رفيقك، و{1} صار عضو الطايفة الجديد.',
                 'هسه تغير الوضع: {0} ما عاد رفيقك، و{1} صار عضو الطايفة الجديد.'],
 'ThiefToWolf': ['{0} ما عاد رفيقك، و{1} صار ذيب وياكم.',
                 'تغيّر بالدور: {0} ما عاد رفيقك، و{1} صار ذيب وياكم.',
                 'تحوّل جديد: {0} ما عاد رفيقك، و{1} صار ذيب وياكم.',
                 'الدور تبدّل: {0} ما عاد رفيقك، و{1} صار ذيب وياكم.',
                 'هسه تغير الوضع: {0} ما عاد رفيقك، و{1} صار ذيب وياكم.'],
 'ThiefTransformNewTeammates': ['رفاقك الجدد إذا موجودين: {0}.',
                                'اللي صار: رفاقك الجدد إذا موجودين: {0}.',
                                'هسه الخبر: رفاقك الجدد إذا موجودين: {0}.',
                                'من أحداث الكيم: رفاقك الجدد إذا موجودين: {0}.',
                                'تفاصيل الحدث: رفاقك الجدد إذا موجودين: {0}.'],
 'ThiefEnd': ['{0} ما لگى أدوار يسرقها بعد، وغادر القرية.',
              '🏆 ختام الكيم: {0} ما لگى أدوار يسرقها بعد، وغادر القرية.',
              'المواجهة الأخيرة: {0} ما لگى أدوار يسرقها بعد، وغادر القرية.',
              'النتيجة النهائية: {0} ما لگى أدوار يسرقها بعد، وغادر القرية.',
              'هنا انتهت السالفة: {0} ما لگى أدوار يسرقها بعد، وغادر القرية.'],
 'ThiefStealChosen': ['ثبتنا هدف السرقة: {0}.',
                      'اللي صار: ثبتنا هدف السرقة: {0}.',
                      'هسه الخبر: ثبتنا هدف السرقة: {0}.',
                      'من أحداث الكيم: ثبتنا هدف السرقة: {0}.',
                      'تفاصيل الحدث: ثبتنا هدف السرقة: {0}.'],
 'AskThief': ['🎭 منو تختار تحاول تسرق دوره؟',
              '🎭 اختار اللاعب اللي تريد تستهدف دوره بالسرقة.',
              '🎭 دور منو تريد تحاول تاخذه؟',
              '🎭 هاي فرصتك للمحاولة، منو تختار للسرقة؟',
              '🎭 حدّد هدف السرقة من القائمة.'],
 'CultistBitten': ['من اجتمعت الطايفة، لاحظتوا إن {0} مو موجود وياكم.',
                   'من أحداث الطايفة: من اجتمعت الطايفة، لاحظتوا إن {0} مو موجود وياكم.',
                   'نتيجة المحاولة: من اجتمعت الطايفة، لاحظتوا إن {0} مو موجود وياكم.',
                   'اللي صار ويا الطايفة: من اجتمعت الطايفة، لاحظتوا إن {0} مو موجود وياكم.',
                   'تفاصيل الحدث: من اجتمعت الطايفة، لاحظتوا إن {0} مو موجود وياكم.'],
 'LynchPeaceTimeout': ['الإعدام اليوم انلغى بسبب المسالم.',
                       'الإعدام اليوم توقف بسبب المسالم.',
                       'اللي صار: الإعدام اليوم انلغى بسبب المسالم.',
                       'هسه الخبر: الإعدام اليوم انلغى بسبب المسالم.',
                       'من أحداث الكيم: الإعدام اليوم انلغى بسبب المسالم.'],
 'ThiefStoleYourRoleThief': ['دورك انسرق، وهسه إنت الحرامي الجديد. تگدر تحاول تسرق دور بالليلة الجاية.',
                             'دورك انسرق، وهسه إنت الحرامي الجديد. تگدر تحاول تسرق دور أثناء الليلة الجاية.',
                             'دورك انسرق، وهسه إنت الحرامي الجديد. تگدر هسه تحاول تسرق دور بالليلة الجاية.',
                             'اللي صار: دورك انسرق، وهسه إنت الحرامي الجديد. تگدر تحاول تسرق دور بالليلة الجاية.',
                             'هسه الخبر: دورك انسرق، وهسه إنت الحرامي الجديد. تگدر تحاول تسرق دور بالليلة الجاية.'],
 'ThiefStoleYourRoleVillager': ['دورك انسرق، وهسه صرت القروي.',
                                'اللي صار: دورك انسرق، وهسه صرت القروي.',
                                'هسه الخبر: دورك انسرق، وهسه صرت القروي.',
                                'من أحداث الكيم: دورك انسرق، وهسه صرت القروي.',
                                'تفاصيل الحدث: دورك انسرق، وهسه صرت القروي.'],
 'SerialKillerKilledYou': ['🔪 السفّاح زارك وقتلك. انتهى دورك بالكيم.',
                           '🔪 السفّاح زارك وقتلك. خلص دورك بالكيم.',
                           'نتيجة المواجهة: 🔪 السفّاح زارك وقتلك. انتهى دورك بالكيم.',
                           'من أحداث الكيم: 🔪 السفّاح زارك وقتلك. انتهى دورك بالكيم.',
                           'اللي صار بالمواجهة: 🔪 السفّاح زارك وقتلك. انتهى دورك بالكيم.'],
 'StealKiller': ['حاولت تسرق دور السفّاح، بس كشفك وقتلك.',
                 'حاولت تسرق دور السفّاح، لكن كشفك وقتلك.',
                 'اللي صار: حاولت تسرق دور السفّاح، بس كشفك وقتلك.',
                 'هسه الخبر: حاولت تسرق دور السفّاح، بس كشفك وقتلك.',
                 'من أحداث الكيم: حاولت تسرق دور السفّاح، بس كشفك وقتلك.'],
 'ThiefStoleKiller': ['الحرامي {0} حاول يسرق دور السفّاح، بس السفّاح قتله.',
                      'الحرامي {0} حاول يسرق دور السفّاح، لكن السفّاح قتله.',
                      'اللي صار: الحرامي {0} حاول يسرق دور السفّاح، بس السفّاح قتله.',
                      'هسه الخبر: الحرامي {0} حاول يسرق دور السفّاح، بس السفّاح قتله.',
                      'من أحداث الكيم: الحرامي {0} حاول يسرق دور السفّاح، بس السفّاح قتله.'],
 'BeholderSeerStolen': ['الحرامي سرق دور العرّاف. {0} صار العرّاف الجديد و{1} فقد قدرته.',
                        'اللي صار: الحرامي سرق دور العرّاف. {0} صار العرّاف الجديد و{1} فقد قدرته.',
                        'هسه الخبر: الحرامي سرق دور العرّاف. {0} صار العرّاف الجديد و{1} فقد قدرته.',
                        'من أحداث الكيم: الحرامي سرق دور العرّاف. {0} صار العرّاف الجديد و{1} فقد قدرته.',
                        'تفاصيل الحدث: الحرامي سرق دور العرّاف. {0} صار العرّاف الجديد و{1} فقد قدرته.'],
 'AskTroublemaker': ['تريد تفعّل قدرتك وتخلي اليوم بيه إعدامين؟',
                     'اختيارك هسه: تريد تفعّل قدرتك وتخلي اليوم بيه إعدامين؟',
                     'القرار إلك: تريد تفعّل قدرتك وتخلي اليوم بيه إعدامين؟',
                     'دورك تختار: تريد تفعّل قدرتك وتخلي اليوم بيه إعدامين؟',
                     'حدّد اختيارك: تريد تفعّل قدرتك وتخلي اليوم بيه إعدامين؟'],
 'TroublemakerDoubleLynch': ['⚖️ {0}، المشاكلچي، استخدم قدرته! اليوم يصير إعدامين بدل واحد.',
                             '⚖️ {0} قلب حسابات التصويت. قدرة المشاكلچي خلت اليوم بيه إعدامين.',
                             '⚖️ المشاكلچي {0} تدخّل، والقرية راح تعدم مرتين هاليوم.',
                             '⚖️ {0} فعّل الشغب. اليوم عدكم جولتين للإعدام.',
                             '⚖️ قرار {0} بدّل نظام هاليوم: إعدامين بدل إعدام واحد.'],
 'TroubleDoubleLynchNow': ['بسبب المشاكلچي، اليوم عدكم جولتين للإعدام.',
                           'اللي صار: بسبب المشاكلچي، اليوم عدكم جولتين للإعدام.',
                           'هسه الخبر: بسبب المشاكلچي، اليوم عدكم جولتين للإعدام.',
                           'من أحداث الكيم: بسبب المشاكلچي، اليوم عدكم جولتين للإعدام.',
                           'تفاصيل الحدث: بسبب المشاكلچي، اليوم عدكم جولتين للإعدام.'],
 'ChemistBrewing': ['هالليلة تحضّر الجرعات حتى تستخدمهن الليلة الجاية.',
                    'الليلة تحضّر الجرعات حتى تستخدمهن الليلة الجاية.',
                    '🧪 نتيجة الجرعات: هالليلة تحضّر الجرعات حتى تستخدمهن الليلة الجاية.',
                    'من أحداث الكيميائي: هالليلة تحضّر الجرعات حتى تستخدمهن الليلة الجاية.',
                    'سالفة الجرعتين: هالليلة تحضّر الجرعات حتى تستخدمهن الليلة الجاية.'],
 'AskChemist': ['🧪 منو تختار حتى يدخل وياك بتحدي الجرعتين؟',
                'اختيارك هسه: 🧪 منو تختار حتى يدخل وياك بتحدي الجرعتين؟',
                'القرار إلك: 🧪 منو تختار حتى يدخل وياك بتحدي الجرعتين؟',
                'دورك تختار: 🧪 منو تختار حتى يدخل وياك بتحدي الجرعتين؟',
                'حدّد اختيارك: 🧪 منو تختار حتى يدخل وياك بتحدي الجرعتين؟'],
 'ChemistTargetDead': ['رحت لبيت {0} بجرعاتك، بس لگيته ميت من قبل.',
                       'رحت لبيت {0} بجرعاتك، لكن لگيته ميت من قبل.',
                       '🧪 نتيجة الجرعات: رحت لبيت {0} بجرعاتك، بس لگيته ميت من قبل.',
                       'من أحداث الكيميائي: رحت لبيت {0} بجرعاتك، بس لگيته ميت من قبل.',
                       'سالفة الجرعتين: رحت لبيت {0} بجرعاتك، بس لگيته ميت من قبل.'],
 'ChemistVisitYouSK': ['الكيميائي {0} حاول يجبرك تشرب جرعة، بس إنت قتلته.',
                       'الكيميائي {0} حاول يجبرك تشرب جرعة، لكن إنت قتلته.',
                       '🧪 نتيجة الجرعات: الكيميائي {0} حاول يجبرك تشرب جرعة، بس إنت قتلته.',
                       'من أحداث الكيميائي: الكيميائي {0} حاول يجبرك تشرب جرعة، بس إنت قتلته.',
                       'سالفة الجرعتين: الكيميائي {0} حاول يجبرك تشرب جرعة، بس إنت قتلته.'],
 'ChemistSK': ['رحت تتحدى {0} بالجرعتين، بس طلع السفّاح وقتلك.',
               'رحت تتحدى {0} بالجرعتين، لكن طلع السفّاح وقتلك.',
               '🧪 نتيجة الجرعات: رحت تتحدى {0} بالجرعتين، بس طلع السفّاح وقتلك.',
               'من أحداث الكيميائي: رحت تتحدى {0} بالجرعتين، بس طلع السفّاح وقتلك.',
               'سالفة الجرعتين: رحت تتحدى {0} بالجرعتين، بس طلع السفّاح وقتلك.'],
 'ChemistSKPublic': ['الكيميائي {0} حاول يتحدى السفّاح، لكنه ما رجع حي.',
                     '🧪 نتيجة الجرعات: الكيميائي {0} حاول يتحدى السفّاح، لكنه ما رجع حي.',
                     'من أحداث الكيميائي: الكيميائي {0} حاول يتحدى السفّاح، لكنه ما رجع حي.',
                     'سالفة الجرعتين: الكيميائي {0} حاول يتحدى السفّاح، لكنه ما رجع حي.',
                     'هذا اللي صار بالزيارة: الكيميائي {0} حاول يتحدى السفّاح، لكنه ما رجع حي.'],
 'ChemistVisitYouSuccess': ['الكيميائي زارك، واخترت الجرعة المسممة. انتهى دورك.',
                            'الكيميائي زارك، واخترت الجرعة المسممة. خلص دورك.',
                            '🧪 نتيجة الجرعات: الكيميائي زارك، واخترت الجرعة المسممة. انتهى دورك.',
                            'من أحداث الكيميائي: الكيميائي زارك، واخترت الجرعة المسممة. انتهى دورك.',
                            'سالفة الجرعتين: الكيميائي زارك، واخترت الجرعة المسممة. انتهى دورك.'],
 'ChemistSuccess': ['زرت {0}، وأخذ الجرعة المسممة. إنت رجعت سالم.',
                    '🧪 نتيجة الجرعات: زرت {0}، وأخذ الجرعة المسممة. إنت رجعت سالم.',
                    'من أحداث الكيميائي: زرت {0}، وأخذ الجرعة المسممة. إنت رجعت سالم.',
                    'سالفة الجرعتين: زرت {0}، وأخذ الجرعة المسممة. إنت رجعت سالم.',
                    'هذا اللي صار بالزيارة: زرت {0}، وأخذ الجرعة المسممة. إنت رجعت سالم.'],
 'ChemistSuccessPublic': ['الكيميائي زار {0}، والضحية أخذت الجرعة المسممة وماتت. {1}',
                          '🧪 نتيجة الجرعات: الكيميائي زار {0}، والضحية أخذت الجرعة المسممة وماتت. {1}',
                          'من أحداث الكيميائي: الكيميائي زار {0}، والضحية أخذت الجرعة المسممة وماتت. {1}',
                          'سالفة الجرعتين: الكيميائي زار {0}، والضحية أخذت الجرعة المسممة وماتت. {1}',
                          'هذا اللي صار بالزيارة: الكيميائي زار {0}، والضحية أخذت الجرعة المسممة وماتت. {1}'],
 'ChemistVisitYouFail': ['الكيميائي {0} زارك، بس حظك خدمك واخترت الجرعة السليمة.',
                         'الكيميائي {0} زارك، لكن حظك خدمك واخترت الجرعة السليمة.',
                         '🧪 نتيجة الجرعات: الكيميائي {0} زارك، بس حظك خدمك واخترت الجرعة السليمة.',
                         'من أحداث الكيميائي: الكيميائي {0} زارك، بس حظك خدمك واخترت الجرعة السليمة.',
                         'سالفة الجرعتين: الكيميائي {0} زارك، بس حظك خدمك واخترت الجرعة السليمة.'],
 'ChemistFail': ['زرت {0}، واختار الجرعة السليمة. إنت شربت المسممة ومت.',
                 '🧪 نتيجة الجرعات: زرت {0}، واختار الجرعة السليمة. إنت شربت المسممة ومت.',
                 'من أحداث الكيميائي: زرت {0}، واختار الجرعة السليمة. إنت شربت المسممة ومت.',
                 'سالفة الجرعتين: زرت {0}، واختار الجرعة السليمة. إنت شربت المسممة ومت.',
                 'هذا اللي صار بالزيارة: زرت {0}، واختار الجرعة السليمة. إنت شربت المسممة ومت.'],
 'ChemistFailPublic': ['الكيميائي {0} لگوه ميت. أخذ الجرعة المسممة بزيارته.',
                       '🧪 نتيجة الجرعات: الكيميائي {0} لگوه ميت. أخذ الجرعة المسممة بزيارته.',
                       'من أحداث الكيميائي: الكيميائي {0} لگوه ميت. أخذ الجرعة المسممة بزيارته.',
                       'سالفة الجرعتين: الكيميائي {0} لگوه ميت. أخذ الجرعة المسممة بزيارته.',
                       'هذا اللي صار بالزيارة: الكيميائي {0} لگوه ميت. أخذ الجرعة المسممة بزيارته.'],
 'ChemistTargetEmpty': ['وصلت لبيت {0}، بس البيت جان فارغ، فرجعت بجرعاتك.',
                        'وصلت لبيت {0}، لكن البيت جان فارغ، فرجعت بجرعاتك.',
                        '🧪 نتيجة الجرعات: وصلت لبيت {0}، بس البيت جان فارغ، فرجعت بجرعاتك.',
                        'من أحداث الكيميائي: وصلت لبيت {0}، بس البيت جان فارغ، فرجعت بجرعاتك.',
                        'سالفة الجرعتين: وصلت لبيت {0}، بس البيت جان فارغ، فرجعت بجرعاتك.'],
 'CultistsList': ['أعضاء الطايفة هسه: {0}',
                  'من أحداث الطايفة: أعضاء الطايفة هسه: {0}',
                  'نتيجة المحاولة: أعضاء الطايفة هسه: {0}',
                  'اللي صار ويا الطايفة: أعضاء الطايفة هسه: {0}',
                  'تفاصيل الحدث: أعضاء الطايفة هسه: {0}'],
 'AskFreeze': ['❄️ منو تختار تجمّده هالليلة؟',
               '❄️ اختار اللاعب اللي تريد توقف قدرته بالتجميد.',
               '❄️ على منو تستخدم قدرتك هالليلة؟ اختار هدف التجميد.',
               '❄️ منو تريد تمنعه من حركات الليل؟',
               '❄️ حدّد هدفك، حتى تجمّده هالليلة.'],
 'WolfPackList': ['أعضاء قطيع الذيابة: {0}',
                  'اللي صار: أعضاء قطيع الذيابة: {0}',
                  'هسه الخبر: أعضاء قطيع الذيابة: {0}',
                  'من أحداث الكيم: أعضاء قطيع الذيابة: {0}',
                  'تفاصيل الحدث: أعضاء قطيع الذيابة: {0}'],
 'WolfPackSnowList': ['رفاقك الذيابة: {0}، والذيب الثلجي: {1}.',
                      'اللي صار: رفاقك الذيابة: {0}، والذيب الثلجي: {1}.',
                      'هسه الخبر: رفاقك الذيابة: {0}، والذيب الثلجي: {1}.',
                      'من أحداث الكيم: رفاقك الذيابة: {0}، والذيب الثلجي: {1}.',
                      'تفاصيل الحدث: رفاقك الذيابة: {0}، والذيب الثلجي: {1}.'],
 'DGTransformToAlphaWithSnow': ['مات {0} وصرت زعيم الذيابة. رفاقك: {1}، والذيب الثلجي: {2}.',
                                'تغيّر بالدور: مات {0} وصرت زعيم الذيابة. رفاقك: {1}، والذيب الثلجي: {2}.',
                                'تحوّل جديد: مات {0} وصرت زعيم الذيابة. رفاقك: {1}، والذيب الثلجي: {2}.',
                                'الدور تبدّل: مات {0} وصرت زعيم الذيابة. رفاقك: {1}، والذيب الثلجي: {2}.',
                                'هسه تغير الوضع: مات {0} وصرت زعيم الذيابة. رفاقك: {1}، والذيب الثلجي: {2}.'],
 'DGTransformToWolfCubWithSnow': ['مات {0} وصرت جرو الذيب. رفاقك: {1}، والذيب الثلجي: {2}.',
                                  'تغيّر بالدور: مات {0} وصرت جرو الذيب. رفاقك: {1}، والذيب الثلجي: {2}.',
                                  'تحوّل جديد: مات {0} وصرت جرو الذيب. رفاقك: {1}، والذيب الثلجي: {2}.',
                                  'الدور تبدّل: مات {0} وصرت جرو الذيب. رفاقك: {1}، والذيب الثلجي: {2}.',
                                  'هسه تغير الوضع: مات {0} وصرت جرو الذيب. رفاقك: {1}، والذيب الثلجي: {2}.'],
 'DGTransformToWolfWithSnow': ['مات {0} وصرت ذيب. رفاقك: {1}، والذيب الثلجي: {2}.',
                               'تغيّر بالدور: مات {0} وصرت ذيب. رفاقك: {1}، والذيب الثلجي: {2}.',
                               'تحوّل جديد: مات {0} وصرت ذيب. رفاقك: {1}، والذيب الثلجي: {2}.',
                               'الدور تبدّل: مات {0} وصرت ذيب. رفاقك: {1}، والذيب الثلجي: {2}.',
                               'هسه تغير الوضع: مات {0} وصرت ذيب. رفاقك: {1}، والذيب الثلجي: {2}.'],
 'DGTransformToLycanWithSnow': ['مات {0} وصرت الذيب المتنكّر. رفاقك: {1}، والذيب الثلجي: {2}.',
                                'تغيّر بالدور: مات {0} وصرت الذيب المتنكّر. رفاقك: {1}، والذيب الثلجي: {2}.',
                                'تحوّل جديد: مات {0} وصرت الذيب المتنكّر. رفاقك: {1}، والذيب الثلجي: {2}.',
                                'الدور تبدّل: مات {0} وصرت الذيب المتنكّر. رفاقك: {1}، والذيب الثلجي: {2}.',
                                'هسه تغير الوضع: مات {0} وصرت الذيب المتنكّر. رفاقك: {1}، والذيب الثلجي: {2}.'],
 'DGTransformToSnowWolf': ['مات {0} وصرت الذيب الثلجي. رفاقك: {1}.',
                           'تغيّر بالدور: مات {0} وصرت الذيب الثلجي. رفاقك: {1}.',
                           'تحوّل جديد: مات {0} وصرت الذيب الثلجي. رفاقك: {1}.',
                           'الدور تبدّل: مات {0} وصرت الذيب الثلجي. رفاقك: {1}.',
                           'هسه تغير الوضع: مات {0} وصرت الذيب الثلجي. رفاقك: {1}.'],
 'DGToSnowWolf': ['المتقمّص {0} صار الذيب الثلجي الجديد.',
                  'تغيّر بالدور: المتقمّص {0} صار الذيب الثلجي الجديد.',
                  'تحوّل جديد: المتقمّص {0} صار الذيب الثلجي الجديد.',
                  'الدور تبدّل: المتقمّص {0} صار الذيب الثلجي الجديد.',
                  'هسه تغير الوضع: المتقمّص {0} صار الذيب الثلجي الجديد.'],
 'WildChildSnowTransform': ['ماتت قدوتك {0} وتحولت لذيب. رفاقك: {1}، والذيب الثلجي: {2}.',
                            'تغيّر بالدور: ماتت قدوتك {0} وتحولت لذيب. رفاقك: {1}، والذيب الثلجي: {2}.',
                            'تحوّل جديد: ماتت قدوتك {0} وتحولت لذيب. رفاقك: {1}، والذيب الثلجي: {2}.',
                            'الدور تبدّل: ماتت قدوتك {0} وتحولت لذيب. رفاقك: {1}، والذيب الثلجي: {2}.',
                            'هسه تغير الوضع: ماتت قدوتك {0} وتحولت لذيب. رفاقك: {1}، والذيب الثلجي: {2}.'],
 'ThiefToSnowWolf': ['{0} ما عاد رفيقك، و{1} صار الذيب الثلجي الجديد.',
                     'تغيّر بالدور: {0} ما عاد رفيقك، و{1} صار الذيب الثلجي الجديد.',
                     'تحوّل جديد: {0} ما عاد رفيقك، و{1} صار الذيب الثلجي الجديد.',
                     'الدور تبدّل: {0} ما عاد رفيقك، و{1} صار الذيب الثلجي الجديد.',
                     'هسه تغير الوضع: {0} ما عاد رفيقك، و{1} صار الذيب الثلجي الجديد.'],
 'HarlotFrozen': ['❄️ الذيب الثلجي جمّدك قبل زيارتك. ما گدرت تطلع هالليلة.',
                  '❄️ الذيب الثلجي جمّدك قبل زيارتك. ما گدرت تطلع الليلة.',
                  '❄️ الذيب الثلجي جمّدك قبل زيارتك. ما لحگت تطلع هالليلة.',
                  '❄️ خبر التجميد: ❄️ الذيب الثلجي جمّدك قبل زيارتك. ما گدرت تطلع هالليلة.',
                  'من برد الليل: ❄️ الذيب الثلجي جمّدك قبل زيارتك. ما گدرت تطلع هالليلة.'],
 'ChemistFrozen': ['❄️ الذيب الثلجي جمّدك ويا جرعاتك. ما گدرت تنفذ قدرتك هالليلة.',
                   '❄️ الذيب الثلجي جمّدك ويا جرعاتك. ما گدرت تنفذ قدرتك الليلة.',
                   '❄️ الذيب الثلجي جمّدك ويا جرعاتك. ما لحگت تنفذ قدرتك هالليلة.',
                   '❄️ خبر التجميد: ❄️ الذيب الثلجي جمّدك ويا جرعاتك. ما گدرت تنفذ قدرتك هالليلة.',
                   'من برد الليل: ❄️ الذيب الثلجي جمّدك ويا جرعاتك. ما گدرت تنفذ قدرتك هالليلة.'],
 'CultistFrozen': ['❄️ تجمّدت قبل لا تلحق جماعتك. الطايفة كملت محاولتها بدونك.',
                   '❄️ خبر التجميد: ❄️ تجمّدت قبل لا تلحق جماعتك. الطايفة كملت محاولتها بدونك.',
                   'من برد الليل: ❄️ تجمّدت قبل لا تلحق جماعتك. الطايفة كملت محاولتها بدونك.',
                   'نتيجة التجميد: ❄️ تجمّدت قبل لا تلحق جماعتك. الطايفة كملت محاولتها بدونك.',
                   'أثر الجليد: ❄️ تجمّدت قبل لا تلحق جماعتك. الطايفة كملت محاولتها بدونك.'],
 'CHFrozen': ['❄️ الذيب الثلجي جمّدك قبل لا تطلع تصيد. ما گدرت تتحرك.',
              '❄️ الذيب الثلجي جمّدك قبل لا تطلع تصيد. ما لحگت تتحرك.',
              '❄️ خبر التجميد: ❄️ الذيب الثلجي جمّدك قبل لا تطلع تصيد. ما گدرت تتحرك.',
              'من برد الليل: ❄️ الذيب الثلجي جمّدك قبل لا تطلع تصيد. ما گدرت تتحرك.',
              'نتيجة التجميد: ❄️ الذيب الثلجي جمّدك قبل لا تطلع تصيد. ما گدرت تتحرك.'],
 'SeeingFrozen': ['❄️ الذيب الثلجي جمّدك، فما گدرت تستخدم قدرتك على الكشف.',
                  '❄️ الذيب الثلجي جمّدك، فما لحگت تستخدم قدرتك على الكشف.',
                  '❄️ خبر التجميد: ❄️ الذيب الثلجي جمّدك، فما گدرت تستخدم قدرتك على الكشف.',
                  'من برد الليل: ❄️ الذيب الثلجي جمّدك، فما گدرت تستخدم قدرتك على الكشف.',
                  'نتيجة التجميد: ❄️ الذيب الثلجي جمّدك، فما گدرت تستخدم قدرتك على الكشف.'],
 'GAFrozen': ['❄️ الذيب الثلجي جمّدك قبل لا تطلع تحرس. ما گدرت تستخدم قدرتك.',
              '❄️ الذيب الثلجي جمّدك قبل لا تطلع تحرس. ما لحگت تستخدم قدرتك.',
              '❄️ خبر التجميد: ❄️ الذيب الثلجي جمّدك قبل لا تطلع تحرس. ما گدرت تستخدم قدرتك.',
              'من برد الليل: ❄️ الذيب الثلجي جمّدك قبل لا تطلع تحرس. ما گدرت تستخدم قدرتك.',
              'نتيجة التجميد: ❄️ الذيب الثلجي جمّدك قبل لا تطلع تحرس. ما گدرت تستخدم قدرتك.'],
 'SKFrozen': ['❄️ الذيب الثلجي جمّدك قبل ما تنفذ هجومك. راحت عليك هالليلة.',
              '❄️ الذيب الثلجي جمّدك قبل ما تنفذ هجومك. راحت عليك الليلة.',
              '❄️ خبر التجميد: ❄️ الذيب الثلجي جمّدك قبل ما تنفذ هجومك. راحت عليك هالليلة.',
              'من برد الليل: ❄️ الذيب الثلجي جمّدك قبل ما تنفذ هجومك. راحت عليك هالليلة.',
              'نتيجة التجميد: ❄️ الذيب الثلجي جمّدك قبل ما تنفذ هجومك. راحت عليك هالليلة.'],
 'ThiefFrozen': ['❄️ تجمّدت قبل لا تنفذ السرقة. ذاب الجليد بالصبح.',
                 '❄️ خبر التجميد: ❄️ تجمّدت قبل لا تنفذ السرقة. ذاب الجليد بالصبح.',
                 'من برد الليل: ❄️ تجمّدت قبل لا تنفذ السرقة. ذاب الجليد بالصبح.',
                 'نتيجة التجميد: ❄️ تجمّدت قبل لا تنفذ السرقة. ذاب الجليد بالصبح.',
                 'أثر الجليد: ❄️ تجمّدت قبل لا تنفذ السرقة. ذاب الجليد بالصبح.'],
 'DefaultFrozen': ['❄️ الذيب الثلجي جمّدك طول الليل، بس ما أثر على أي قدرة عندك.',
                   '❄️ الذيب الثلجي جمّدك طول الليل، لكن ما أثر على أي قدرة عندك.',
                   '❄️ الذيب الثلجي جمّدك طول الليل، بس ما أثر على أي قدرة عدك.',
                   '❄️ خبر التجميد: ❄️ الذيب الثلجي جمّدك طول الليل، بس ما أثر على أي قدرة عندك.',
                   'من برد الليل: ❄️ الذيب الثلجي جمّدك طول الليل، بس ما أثر على أي قدرة عندك.'],
 'GuardBlockedSnowWolf': ['الحارس صد محاولتك لتجميد {0}.',
                          '🛡️ تقرير الحراسة: الحارس صد محاولتك لتجميد {0}.',
                          'نتيجة الحماية: الحارس صد محاولتك لتجميد {0}.',
                          'هذا اللي صار بالحراسة: الحارس صد محاولتك لتجميد {0}.',
                          'من أحداث الحراسة: الحارس صد محاولتك لتجميد {0}.'],
 'SuccessfulFreeze': ['❄️ جمّدت {0} بنجاح. ما يگدر يستخدم قدرته الليلية هالليلة إذا عنده قدرة.',
                      '❄️ خطتك نجحت، {0} تجمّد، وقدرته الليلية إذا موجودة توقفت.',
                      '❄️ {0} بقى متجمّد هالليلة. إذا عنده قدرة ليلية ما راح يستخدمها.',
                      '❄️ قدرتك اشتغلت على {0}. ماكو حركة ليلية إله إذا عنده قدرة.',
                      '❄️ نجح التجميد على {0}، وقدرته الليلية إذا موجودة معطلة لهالليلة.'],
 'SnowFrozeKiller': ['الذيب الثلجي {0} حاول يجمّد السفّاح، بس السفّاح قتله.',
                     'الذيب الثلجي {0} حاول يجمّد السفّاح، لكن السفّاح قتله.',
                     '❄️ خبر التجميد: الذيب الثلجي {0} حاول يجمّد السفّاح، بس السفّاح قتله.',
                     'من برد الليل: الذيب الثلجي {0} حاول يجمّد السفّاح، بس السفّاح قتله.',
                     'نتيجة التجميد: الذيب الثلجي {0} حاول يجمّد السفّاح، بس السفّاح قتله.'],
 'SnowWolfTurnWolf': ['الذيابة الباقين ماتوا. إنت هسه ذيب عادي وتصير تصيد بدل التجميد.',
                      'اللي صار: الذيابة الباقين ماتوا. إنت هسه ذيب عادي وتصير تصيد بدل التجميد.',
                      'هسه الخبر: الذيابة الباقين ماتوا. إنت هسه ذيب عادي وتصير تصيد بدل التجميد.',
                      'من أحداث الكيم: الذيابة الباقين ماتوا. إنت هسه ذيب عادي وتصير تصيد بدل التجميد.',
                      'تفاصيل الحدث: الذيابة الباقين ماتوا. إنت هسه ذيب عادي وتصير تصيد بدل التجميد.'],
 'SnowFrozeHunter': ['الذيب الثلجي {0} حاول يجمّد الصياد، بس الصياد قتله.',
                     'الذيب الثلجي {0} حاول يجمّد الصياد، لكن الصياد قتله.',
                     '❄️ خبر التجميد: الذيب الثلجي {0} حاول يجمّد الصياد، بس الصياد قتله.',
                     'من برد الليل: الذيب الثلجي {0} حاول يجمّد الصياد، بس الصياد قتله.',
                     'نتيجة التجميد: الذيب الثلجي {0} حاول يجمّد الصياد، بس الصياد قتله.'],
 'DigNoGraves': ['🪦 ماكو قبور جديدة تحتاج حفر هالليلة.',
                 '🪦 ماكو قبور جديدة تحتاج حفر الليلة.',
                 '🪦 من أخبار المقبرة: 🪦 ماكو قبور جديدة تحتاج حفر هالليلة.',
                 'بالقرب من القبور: 🪦 ماكو قبور جديدة تحتاج حفر هالليلة.',
                 'سالفة المقبرة: 🪦 ماكو قبور جديدة تحتاج حفر هالليلة.'],
 'DigGraves': ['🪦 قضيت الليل تحفر قبور لـ {0}.',
               '🪦 من أخبار المقبرة: 🪦 قضيت الليل تحفر قبور لـ {0}.',
               'بالقرب من القبور: 🪦 قضيت الليل تحفر قبور لـ {0}.',
               'سالفة المقبرة: 🪦 قضيت الليل تحفر قبور لـ {0}.',
               'من أحداث المقبرة: 🪦 قضيت الليل تحفر قبور لـ {0}.'],
 'GraveDiggerFrozen': ['❄️ الذيب الثلجي جمّدك قبل الحفر. القبور تبقى لليلة الجاية.',
                       '❄️ خبر التجميد: ❄️ الذيب الثلجي جمّدك قبل الحفر. القبور تبقى لليلة الجاية.',
                       'من برد الليل: ❄️ الذيب الثلجي جمّدك قبل الحفر. القبور تبقى لليلة الجاية.',
                       'نتيجة التجميد: ❄️ الذيب الثلجي جمّدك قبل الحفر. القبور تبقى لليلة الجاية.',
                       'أثر الجليد: ❄️ الذيب الثلجي جمّدك قبل الحفر. القبور تبقى لليلة الجاية.'],
 'GraveDiggerNotHome': ['رحتوا لبيت {0}، بس ما جان موجود، كان يحفر القبور.',
                        'رحتوا لبيت {0}، لكن ما جان موجود، كان يحفر القبور.',
                        'رحتوا لبيت {0}، بس ما كان موجود، كان يحفر القبور.',
                        '🪦 من أخبار المقبرة: رحتوا لبيت {0}، بس ما جان موجود، كان يحفر القبور.',
                        'بالقرب من القبور: رحتوا لبيت {0}، بس ما جان موجود، كان يحفر القبور.'],
 'WolfFellWolves': ['بطريقكم لبيت {0}، {1} وقع بقبر مفتوح ومات.',
                    'بطريقكم لبيت {0}، {1} طاح بقبر مفتوح ومات.',
                    '🪦 من أخبار المقبرة: بطريقكم لبيت {0}، {1} وقع بقبر مفتوح ومات.',
                    'بالقرب من القبور: بطريقكم لبيت {0}، {1} وقع بقبر مفتوح ومات.',
                    'سالفة المقبرة: بطريقكم لبيت {0}، {1} وقع بقبر مفتوح ومات.'],
 'WolfFell': ['لگيت الذيب {0} ميت بواحد من القبور المفتوحة.',
              '🪦 من أخبار المقبرة: لگيت الذيب {0} ميت بواحد من القبور المفتوحة.',
              'بالقرب من القبور: لگيت الذيب {0} ميت بواحد من القبور المفتوحة.',
              'سالفة المقبرة: لگيت الذيب {0} ميت بواحد من القبور المفتوحة.',
              'من أحداث المقبرة: لگيت الذيب {0} ميت بواحد من القبور المفتوحة.'],
 'KillerStumbled': ['بعد ما قتلت {0}، تعثرت بقبر مفتوح وأصبت رجلك.',
                    'اللي صار: بعد ما قتلت {0}، تعثرت بقبر مفتوح وأصبت رجلك.',
                    'هسه الخبر: بعد ما قتلت {0}، تعثرت بقبر مفتوح وأصبت رجلك.',
                    'من أحداث الكيم: بعد ما قتلت {0}، تعثرت بقبر مفتوح وأصبت رجلك.',
                    'تفاصيل الحدث: بعد ما قتلت {0}، تعثرت بقبر مفتوح وأصبت رجلك.'],
 'KillerRandomKill': ['وانت بطريقك لبيت {0}، رجلك وجعتك. بدّلت الهدف وقتلت {1}.',
                      'اللي صار: وانت بطريقك لبيت {0}، رجلك وجعتك. بدّلت الهدف وقتلت {1}.',
                      'هسه الخبر: وانت بطريقك لبيت {0}، رجلك وجعتك. بدّلت الهدف وقتلت {1}.',
                      'من أحداث الكيم: وانت بطريقك لبيت {0}، رجلك وجعتك. بدّلت الهدف وقتلت {1}.',
                      'تفاصيل الحدث: وانت بطريقك لبيت {0}، رجلك وجعتك. بدّلت الهدف وقتلت {1}.'],
 'GuardBlockedRandomKiller': ['رحت لبيت {0} بس الحارس وقف بوجهك وصد هجومك.',
                              'رحت لبيت {0} لكن الحارس وقف بوجهك وصد هجومك.',
                              '🛡️ تقرير الحراسة: رحت لبيت {0} بس الحارس وقف بوجهك وصد هجومك.',
                              'نتيجة الحماية: رحت لبيت {0} بس الحارس وقف بوجهك وصد هجومك.',
                              'هذا اللي صار بالحراسة: رحت لبيت {0} بس الحارس وقف بوجهك وصد هجومك.'],
 'HunterFell': ['وقعت بقبر مفتوح حفره {0} ومت قبل لا تكمل مهمتك.',
                '🪦 من أخبار المقبرة: وقعت بقبر مفتوح حفره {0} ومت قبل لا تكمل مهمتك.',
                'بالقرب من القبور: وقعت بقبر مفتوح حفره {0} ومت قبل لا تكمل مهمتك.',
                'سالفة المقبرة: وقعت بقبر مفتوح حفره {0} ومت قبل لا تكمل مهمتك.',
                'من أحداث المقبرة: وقعت بقبر مفتوح حفره {0} ومت قبل لا تكمل مهمتك.'],
 'HunterFellDigger': ['لگيت صيّاد الطايفة {0} ميت بواحد من قبورك المفتوحة.',
                      '🪦 من أخبار المقبرة: لگيت صيّاد الطايفة {0} ميت بواحد من قبورك المفتوحة.',
                      'بالقرب من القبور: لگيت صيّاد الطايفة {0} ميت بواحد من قبورك المفتوحة.',
                      'سالفة المقبرة: لگيت صيّاد الطايفة {0} ميت بواحد من قبورك المفتوحة.',
                      'من أحداث المقبرة: لگيت صيّاد الطايفة {0} ميت بواحد من قبورك المفتوحة.'],
 'CultFell': ['سمعت صوت بالمقبرة ولگيت {0} من الطايفة ميت بقبر مفتوح.',
              '🪦 من أخبار المقبرة: سمعت صوت بالمقبرة ولگيت {0} من الطايفة ميت بقبر مفتوح.',
              'بالقرب من القبور: سمعت صوت بالمقبرة ولگيت {0} من الطايفة ميت بقبر مفتوح.',
              'سالفة المقبرة: سمعت صوت بالمقبرة ولگيت {0} من الطايفة ميت بقبر مفتوح.',
              'من أحداث المقبرة: سمعت صوت بالمقبرة ولگيت {0} من الطايفة ميت بقبر مفتوح.'],
 'CultConvertGraveDigger': ['بطريقكم لبيت {1}، {0} وقع بقبر مفتوح ومات.',
                            'بطريقكم لبيت {1}، {0} طاح بقبر مفتوح ومات.',
                            '🪦 من أخبار المقبرة: بطريقكم لبيت {1}، {0} وقع بقبر مفتوح ومات.',
                            'بالقرب من القبور: بطريقكم لبيت {1}، {0} وقع بقبر مفتوح ومات.',
                            'سالفة المقبرة: بطريقكم لبيت {1}، {0} وقع بقبر مفتوح ومات.'],
 'ChemistFell': ['وأنت رايح لبيت {0} بجرعاتك، وقعت بقبر مفتوح ومت.',
                 '🪦 من أخبار المقبرة: وأنت رايح لبيت {0} بجرعاتك، وقعت بقبر مفتوح ومت.',
                 'بالقرب من القبور: وأنت رايح لبيت {0} بجرعاتك، وقعت بقبر مفتوح ومت.',
                 'سالفة المقبرة: وأنت رايح لبيت {0} بجرعاتك، وقعت بقبر مفتوح ومت.',
                 'من أحداث المقبرة: وأنت رايح لبيت {0} بجرعاتك، وقعت بقبر مفتوح ومت.'],
 'ChemistFellDigger': ['لگيت الكيميائي {0} ميت بقبر مفتوح ويا جرعاته.',
                       '🪦 من أخبار المقبرة: لگيت الكيميائي {0} ميت بقبر مفتوح ويا جرعاته.',
                       'بالقرب من القبور: لگيت الكيميائي {0} ميت بقبر مفتوح ويا جرعاته.',
                       'سالفة المقبرة: لگيت الكيميائي {0} ميت بقبر مفتوح ويا جرعاته.',
                       'من أحداث المقبرة: لگيت الكيميائي {0} ميت بقبر مفتوح ويا جرعاته.'],
 'HarlotFell': ['بطريق الزيارة لبيت {0}، وقعت بقبر مفتوح وانتهى دورك.',
                'بطريق الزيارة لبيت {0}، وقعت بقبر مفتوح وخلص دورك.',
                '🪦 من أخبار المقبرة: بطريق الزيارة لبيت {0}، وقعت بقبر مفتوح وانتهى دورك.',
                'بالقرب من القبور: بطريق الزيارة لبيت {0}، وقعت بقبر مفتوح وانتهى دورك.',
                'سالفة المقبرة: بطريق الزيارة لبيت {0}، وقعت بقبر مفتوح وانتهى دورك.'],
 'HarlotFellDigger': ['لگيت الزوارة {0} ميتة بواحد من قبورك المفتوحة.',
                      '🪦 من أخبار المقبرة: لگيت الزوارة {0} ميتة بواحد من قبورك المفتوحة.',
                      'بالقرب من القبور: لگيت الزوارة {0} ميتة بواحد من قبورك المفتوحة.',
                      'سالفة المقبرة: لگيت الزوارة {0} ميتة بواحد من قبورك المفتوحة.',
                      'من أحداث المقبرة: لگيت الزوارة {0} ميتة بواحد من قبورك المفتوحة.'],
 'HarlotVisitDigger': ['رحت لبيت {0} ولگيته فارغ. {0} جان يحفر القبور بالليل.',
                       'رحت لبيت {0} ولگيته فارغ. {0} جان يحفر القبور أثناء الليل.',
                       '🪦 من أخبار المقبرة: رحت لبيت {0} ولگيته فارغ. {0} جان يحفر القبور بالليل.',
                       'بالقرب من القبور: رحت لبيت {0} ولگيته فارغ. {0} جان يحفر القبور بالليل.',
                       'سالفة المقبرة: رحت لبيت {0} ولگيته فارغ. {0} جان يحفر القبور بالليل.'],
 'GAFell': ['وأنت رايح تحرس {0}، وقعت بقبر مفتوح ومت.',
            '🛡️ تقرير الحراسة: وأنت رايح تحرس {0}، وقعت بقبر مفتوح ومت.',
            'نتيجة الحماية: وأنت رايح تحرس {0}، وقعت بقبر مفتوح ومت.',
            'هذا اللي صار بالحراسة: وأنت رايح تحرس {0}، وقعت بقبر مفتوح ومت.',
            'من أحداث الحراسة: وأنت رايح تحرس {0}، وقعت بقبر مفتوح ومت.'],
 'GAFellDigger': ['لگيت الحارس {0} ميت بقبر مفتوح.',
                  '🛡️ تقرير الحراسة: لگيت الحارس {0} ميت بقبر مفتوح.',
                  'نتيجة الحماية: لگيت الحارس {0} ميت بقبر مفتوح.',
                  'هذا اللي صار بالحراسة: لگيت الحارس {0} ميت بقبر مفتوح.',
                  'من أحداث الحراسة: لگيت الحارس {0} ميت بقبر مفتوح.'],
 'ThiefFell': ['بطريقك لسرقة دور {0}، وقعت بقبر مفتوح ومت.',
               '🪦 من أخبار المقبرة: بطريقك لسرقة دور {0}، وقعت بقبر مفتوح ومت.',
               'بالقرب من القبور: بطريقك لسرقة دور {0}، وقعت بقبر مفتوح ومت.',
               'سالفة المقبرة: بطريقك لسرقة دور {0}، وقعت بقبر مفتوح ومت.',
               'من أحداث المقبرة: بطريقك لسرقة دور {0}، وقعت بقبر مفتوح ومت.'],
 'ThiefFellDigger': ['{0} حاول يسرق دورك، بس وقع بقبر مفتوح ومات.',
                     '{0} حاول يسرق دورك، لكن وقع بقبر مفتوح ومات.',
                     '{0} حاول يسرق دورك، بس طاح بقبر مفتوح ومات.',
                     '🪦 من أخبار المقبرة: {0} حاول يسرق دورك، بس وقع بقبر مفتوح ومات.',
                     'بالقرب من القبور: {0} حاول يسرق دورك، بس وقع بقبر مفتوح ومات.'],
 'ArsonistFell': ['وأنت طالع ترش الوقود، وقعت بقبر مفتوح ومت.',
                  '🪦 من أخبار المقبرة: وأنت طالع ترش الوقود، وقعت بقبر مفتوح ومت.',
                  'بالقرب من القبور: وأنت طالع ترش الوقود، وقعت بقبر مفتوح ومت.',
                  'سالفة المقبرة: وأنت طالع ترش الوقود، وقعت بقبر مفتوح ومت.',
                  'من أحداث المقبرة: وأنت طالع ترش الوقود، وقعت بقبر مفتوح ومت.'],
 'ArsonistFellDigger': ['لگيت الحرّاق {0} ميت بواحد من قبورك المفتوحة.',
                        '🪦 من أخبار المقبرة: لگيت الحرّاق {0} ميت بواحد من قبورك المفتوحة.',
                        'بالقرب من القبور: لگيت الحرّاق {0} ميت بواحد من قبورك المفتوحة.',
                        'سالفة المقبرة: لگيت الحرّاق {0} ميت بواحد من قبورك المفتوحة.',
                        'من أحداث المقبرة: لگيت الحرّاق {0} ميت بواحد من قبورك المفتوحة.'],
 'DefaultFellPublic': ['🪦 {0} حاول يزور حفّار الگبور، ووقع بقبر مفتوح ومات. {1}',
                       '🪦 {0} حاول يزور حفّار الگبور، وطاح بقبر مفتوح ومات. {1}',
                       '🪦 من أخبار المقبرة: 🪦 {0} حاول يزور حفّار الگبور، ووقع بقبر مفتوح ومات. {1}',
                       'بالقرب من القبور: 🪦 {0} حاول يزور حفّار الگبور، ووقع بقبر مفتوح ومات. {1}',
                       'سالفة المقبرة: 🪦 {0} حاول يزور حفّار الگبور، ووقع بقبر مفتوح ومات. {1}'],
 'HarlotFellPublic': ['🪦 الزوارة {0} وقعت بقبر مفتوح خلال زيارتها الليلية وماتت.',
                      '🪦 من أخبار المقبرة: 🪦 الزوارة {0} وقعت بقبر مفتوح خلال زيارتها الليلية وماتت.',
                      'بالقرب من القبور: 🪦 الزوارة {0} وقعت بقبر مفتوح خلال زيارتها الليلية وماتت.',
                      'سالفة المقبرة: 🪦 الزوارة {0} وقعت بقبر مفتوح خلال زيارتها الليلية وماتت.',
                      'من أحداث المقبرة: 🪦 الزوارة {0} وقعت بقبر مفتوح خلال زيارتها الليلية وماتت.'],
 'CultistFellPublic': ['🪦 الطايفة طلعت بالليل، بس {0} وقع بقبر مفتوح ومات.',
                       '🪦 الطايفة طلعت أثناء الليل، بس {0} وقع بقبر مفتوح ومات.',
                       '🪦 الطايفة طلعت بالليل، لكن {0} وقع بقبر مفتوح ومات.',
                       '🪦 الطايفة طلعت بالليل، بس {0} طاح بقبر مفتوح ومات.',
                       '🪦 من أخبار المقبرة: 🪦 الطايفة طلعت بالليل، بس {0} وقع بقبر مفتوح ومات.'],
 'ThiefFellPublic': ['🪦 الحرامي {0} وقع بقبر مفتوح أثناء محاولته للسرقة ومات.',
                     '🪦 الحرامي {0} طاح بقبر مفتوح أثناء محاولته للسرقة ومات.',
                     '🪦 من أخبار المقبرة: 🪦 الحرامي {0} وقع بقبر مفتوح أثناء محاولته للسرقة ومات.',
                     'بالقرب من القبور: 🪦 الحرامي {0} وقع بقبر مفتوح أثناء محاولته للسرقة ومات.',
                     'سالفة المقبرة: 🪦 الحرامي {0} وقع بقبر مفتوح أثناء محاولته للسرقة ومات.'],
 'WolfFellPublic': ['🪦 {0} وقع بقبر مفتوح خلال الليل ومات. {1}',
                    '🪦 {0} طاح بقبر مفتوح خلال الليل ومات. {1}',
                    '🪦 من أخبار المقبرة: 🪦 {0} وقع بقبر مفتوح خلال الليل ومات. {1}',
                    'بالقرب من القبور: 🪦 {0} وقع بقبر مفتوح خلال الليل ومات. {1}',
                    'سالفة المقبرة: 🪦 {0} وقع بقبر مفتوح خلال الليل ومات. {1}'],
 'SerialKillerSpottedYou': ['السفّاح صادفك بالمقبرة وقتلك وأنت تحفر.',
                            'نتيجة المواجهة: السفّاح صادفك بالمقبرة وقتلك وأنت تحفر.',
                            'من أحداث الكيم: السفّاح صادفك بالمقبرة وقتلك وأنت تحفر.',
                            'اللي صار بالمواجهة: السفّاح صادفك بالمقبرة وقتلك وأنت تحفر.',
                            'تفاصيل الحدث: السفّاح صادفك بالمقبرة وقتلك وأنت تحفر.'],
 'SerialKillerSpotted': ['لمحت حفّار الگبور {0} بالمقبرة وقتلته كضحية ثانية.',
                         'نتيجة المواجهة: لمحت حفّار الگبور {0} بالمقبرة وقتلته كضحية ثانية.',
                         'من أحداث الكيم: لمحت حفّار الگبور {0} بالمقبرة وقتلته كضحية ثانية.',
                         'اللي صار بالمواجهة: لمحت حفّار الگبور {0} بالمقبرة وقتلته كضحية ثانية.',
                         'تفاصيل الحدث: لمحت حفّار الگبور {0} بالمقبرة وقتلته كضحية ثانية.'],
 'WolvesSpottedYou': ['الذيابة صادفتك بالمقبرة وقتلتك وأنت تحفر.',
                      'نتيجة المواجهة: الذيابة صادفتك بالمقبرة وقتلتك وأنت تحفر.',
                      'من أحداث الكيم: الذيابة صادفتك بالمقبرة وقتلتك وأنت تحفر.',
                      'اللي صار بالمواجهة: الذيابة صادفتك بالمقبرة وقتلتك وأنت تحفر.',
                      'تفاصيل الحدث: الذيابة صادفتك بالمقبرة وقتلتك وأنت تحفر.'],
 'WolvesSpotted': ['صادفتوا حفّار الگبور {0} بالمقبرة وقتلتوه.',
                   'نتيجة المواجهة: صادفتوا حفّار الگبور {0} بالمقبرة وقتلتوه.',
                   'من أحداث الكيم: صادفتوا حفّار الگبور {0} بالمقبرة وقتلتوه.',
                   'اللي صار بالمواجهة: صادفتوا حفّار الگبور {0} بالمقبرة وقتلتوه.',
                   'تفاصيل الحدث: صادفتوا حفّار الگبور {0} بالمقبرة وقتلتوه.'],
 'WolvesSpottedDiggerPublic': ['صبحنا ولگينا حفّار الگبور {0} ميت بالمقبرة بعد هجوم الذيابة.',
                               '🪦 من أخبار المقبرة: صبحنا ولگينا حفّار الگبور {0} ميت بالمقبرة بعد هجوم الذيابة.',
                               'بالقرب من القبور: صبحنا ولگينا حفّار الگبور {0} ميت بالمقبرة بعد هجوم الذيابة.',
                               'سالفة المقبرة: صبحنا ولگينا حفّار الگبور {0} ميت بالمقبرة بعد هجوم الذيابة.',
                               'من أحداث المقبرة: صبحنا ولگينا حفّار الگبور {0} ميت بالمقبرة بعد هجوم الذيابة.'],
 'KillerSpottedDiggerPublic': ['صبحنا ولگينا حفّار الگبور {0} ميت بالمقبرة بعد هجوم السفّاح.',
                               '🪦 من أخبار المقبرة: صبحنا ولگينا حفّار الگبور {0} ميت بالمقبرة بعد هجوم السفّاح.',
                               'بالقرب من القبور: صبحنا ولگينا حفّار الگبور {0} ميت بالمقبرة بعد هجوم السفّاح.',
                               'سالفة المقبرة: صبحنا ولگينا حفّار الگبور {0} ميت بالمقبرة بعد هجوم السفّاح.',
                               'من أحداث المقبرة: صبحنا ولگينا حفّار الگبور {0} ميت بالمقبرة بعد هجوم السفّاح.'],
 'AskArsonist': ['🔥 تريد ترش بيت جديد بالوقود لو تشعل البيوت اللي رشّيتها؟',
                 '🔥 صار عندك خيارين: ترش بيت إضافي أو تشعل البيوت المرشوشة.',
                 '🔥 هالليلة تكمل الرش لو حان وقت الإشعال؟',
                 '🔥 قرر شتسوي: تختار بيت جديد أو تشعل البيوت المجهزة.',
                 '🔥 تگدر تضيف بيت لقائمة الوقود، أو تشعل اللي رشّيتهم من قبل.'],
 'ArsonistVisitKiller': ['الحرّاق {0} حاول يرش بيت السفّاح بالوقود، بس السفّاح قتله.',
                         'الحرّاق {0} حاول يرش بيت السفّاح بالوقود، لكن السفّاح قتله.',
                         '🔥 من أخبار الحريق: الحرّاق {0} حاول يرش بيت السفّاح بالوقود، بس السفّاح قتله.',
                         'نتيجة الحدث: الحرّاق {0} حاول يرش بيت السفّاح بالوقود، بس السفّاح قتله.',
                         'من أحداث الحرّاق: الحرّاق {0} حاول يرش بيت السفّاح بالوقود، بس السفّاح قتله.'],
 'Doused': ['🔥 رشّيت بيت {0} بالوقود بنجاح.',
            '🔥 من أخبار الحريق: 🔥 رشّيت بيت {0} بالوقود بنجاح.',
            'نتيجة الحدث: 🔥 رشّيت بيت {0} بالوقود بنجاح.',
            'من أحداث الحرّاق: 🔥 رشّيت بيت {0} بالوقود بنجاح.',
            'هذا اللي صار: 🔥 رشّيت بيت {0} بالوقود بنجاح.'],
 'GuardSavedYouFromFire': ['🔥 النار وصلت لبيتك، بس الحارس أخمدها وأنقذك.',
                           '🔥 النار وصلت لبيتك، لكن الحارس أخمدها وأنقذك.',
                           '🛡️ تقرير الحراسة: 🔥 النار وصلت لبيتك، بس الحارس أخمدها وأنقذك.',
                           'نتيجة الحماية: 🔥 النار وصلت لبيتك، بس الحارس أخمدها وأنقذك.',
                           'هذا اللي صار بالحراسة: 🔥 النار وصلت لبيتك، بس الحارس أخمدها وأنقذك.'],
 'GuardSavedFromFire': ['النار اشتعلت ببيت {0}، بس گدرت تخمدها وتنقذه.',
                        'النار اشتعلت ببيت {0}، لكن گدرت تخمدها وتنقذه.',
                        'النار اشتعلت بمنزل {0}، بس گدرت تخمدها وتنقذه.',
                        '🛡️ تقرير الحراسة: النار اشتعلت ببيت {0}، بس گدرت تخمدها وتنقذه.',
                        'نتيجة الحماية: النار اشتعلت ببيت {0}، بس گدرت تخمدها وتنقذه.'],
 'CleanDoused': ['لاحظت الوقود ببيت {0} ونظفته قبل لا يصير حريق.',
                 'لاحظت الوقود بمنزل {0} ونظفته قبل لا يصير حريق.',
                 'اللي صار: لاحظت الوقود ببيت {0} ونظفته قبل لا يصير حريق.',
                 'هسه الخبر: لاحظت الوقود ببيت {0} ونظفته قبل لا يصير حريق.',
                 'من أحداث الكيم: لاحظت الوقود ببيت {0} ونظفته قبل لا يصير حريق.'],
 'Burning': ['🔥 صبحنا على ريحة الدخان، ومحاولات الإنقاذ ما كفت. ضحايا الحريق:\\n{0}',
             '🔥 النار انتشرت بالقرية، وهذوله اللي ما نجوا من الحريق:\\n{0}',
             '🔥 ليلة صعبة على القرية. اشتعلت البيوت، والضحايا هم:\\n{0}',
             '🔥 الحريق ما انلحق عليه، والقرية خسرت هاللاعبين:\\n{0}',
             '🔥 من طلع الصبح، عرفنا شكد كانت ليلة الحرّاق قاسية. الضحايا:\\n{0}'],
 'ArsonistWins': ['🏆 الحرّاق فاز! خطته خلّته الناجي الوحيد.',
                  '🏆 ما بقى أحد ينافس الحرّاق. فاز بالكيم.',
                  '🏆 الحرّاق حسم آخر مواجهة، وطلع وحده منتصر.',
                  '🏆 الكيم انتهى والنصر من نصيب الحرّاق.',
                  '🏆 بعد كل اللي صار، الحرّاق هو الناجي الأخير والفائز.'],
 'Burn': ['النار وصلت لبيتك، وما لحگت تطلع. انتهى دورك.',
          'النار وصلت لبيتك، وما لحگت تطلع. خلص دورك.',
          '🔥 من أخبار الحريق: النار وصلت لبيتك، وما لحگت تطلع. انتهى دورك.',
          'نتيجة الحدث: النار وصلت لبيتك، وما لحگت تطلع. انتهى دورك.',
          'من أحداث الحرّاق: النار وصلت لبيتك، وما لحگت تطلع. انتهى دورك.'],
 'AugurSees': ['🦅 راقبت حركة الطيور وعرفت إن دور {0} مو موجود بالقرية.',
               'نتيجة التحري: 🦅 راقبت حركة الطيور وعرفت إن دور {0} مو موجود بالقرية.',
               'معلومة جديدة: 🦅 راقبت حركة الطيور وعرفت إن دور {0} مو موجود بالقرية.',
               'هذا اللي انكشف: 🦅 راقبت حركة الطيور وعرفت إن دور {0} مو موجود بالقرية.',
               'نتيجة قدرتك: 🦅 راقبت حركة الطيور وعرفت إن دور {0} مو موجود بالقرية.'],
 'AugurSeesNothing': ['ماكو دور جديد تكشف غيابه اليوم. الظاهر عرفت كل الأدوار الغايبة.',
                      'نتيجة التحري: ماكو دور جديد تكشف غيابه اليوم. الظاهر عرفت كل الأدوار الغايبة.',
                      'معلومة جديدة: ماكو دور جديد تكشف غيابه اليوم. الظاهر عرفت كل الأدوار الغايبة.',
                      'هذا اللي انكشف: ماكو دور جديد تكشف غيابه اليوم. الظاهر عرفت كل الأدوار الغايبة.',
                      'نتيجة قدرتك: ماكو دور جديد تكشف غيابه اليوم. الظاهر عرفت كل الأدوار الغايبة.'],
 'WolvesVisitBurn': ['رحتوا لبيت {0} ولگيتوه يحترق. {1} ما لحق يطلع ومات.',
                     '🔥 من أخبار الحريق: رحتوا لبيت {0} ولگيتوه يحترق. {1} ما لحق يطلع ومات.',
                     'نتيجة الحدث: رحتوا لبيت {0} ولگيتوه يحترق. {1} ما لحق يطلع ومات.',
                     'من أحداث الحرّاق: رحتوا لبيت {0} ولگيتوه يحترق. {1} ما لحق يطلع ومات.',
                     'هذا اللي صار: رحتوا لبيت {0} ولگيتوه يحترق. {1} ما لحق يطلع ومات.'],
 'DefaultVisitBurn': ['{0} زار بيت مشتعل، وما گدر يطلع حي. {1}',
                      '{0} زار بيت مشتعل، وما تمكّن يطلع حي. {1}',
                      '🔥 من أخبار الحريق: {0} زار بيت مشتعل، وما گدر يطلع حي. {1}',
                      'نتيجة الحدث: {0} زار بيت مشتعل، وما گدر يطلع حي. {1}',
                      'من أحداث الحرّاق: {0} زار بيت مشتعل، وما گدر يطلع حي. {1}'],
 'WolfVisitBurn': ['الذيابة راحت للصيد، بس النار سبقتها. {0} مات بالبيت المحترق. {1}',
                   'الذيابة راحت للصيد، لكن النار سبقتها. {0} مات بالبيت المحترق. {1}',
                   '🔥 من أخبار الحريق: الذيابة راحت للصيد، بس النار سبقتها. {0} مات بالبيت المحترق. {1}',
                   'نتيجة الحدث: الذيابة راحت للصيد، بس النار سبقتها. {0} مات بالبيت المحترق. {1}',
                   'من أحداث الحرّاق: الذيابة راحت للصيد، بس النار سبقتها. {0} مات بالبيت المحترق. {1}'],
 'ChemistKillWiseElder': ['الكيميائي قتل الشيخ الحكيم، وفقد قدرته وصار قروي. ما عرفت هويته.',
                          '🧪 نتيجة الجرعات: الكيميائي قتل الشيخ الحكيم، وفقد قدرته وصار قروي. ما عرفت هويته.',
                          'من أحداث الكيميائي: الكيميائي قتل الشيخ الحكيم، وفقد قدرته وصار قروي. ما عرفت هويته.',
                          'سالفة الجرعتين: الكيميائي قتل الشيخ الحكيم، وفقد قدرته وصار قروي. ما عرفت هويته.',
                          'هذا اللي صار بالزيارة: الكيميائي قتل الشيخ الحكيم، وفقد قدرته وصار قروي. ما عرفت هويته.'],
 'ArsonistWinsOverpower': ['بقي {0} و{1}، والحرّاق {0} قتل آخر منافس إله بالنار.',
                           '🔥 من أخبار الحريق: بقي {0} و{1}، والحرّاق {0} قتل آخر منافس إله بالنار.',
                           'نتيجة الحدث: بقي {0} و{1}، والحرّاق {0} قتل آخر منافس إله بالنار.',
                           'من أحداث الحرّاق: بقي {0} و{1}، والحرّاق {0} قتل آخر منافس إله بالنار.',
                           'هذا اللي صار: بقي {0} و{1}، والحرّاق {0} قتل آخر منافس إله بالنار.'],
 'HarlotVisitNotHome': ['وصلت لبيت {0}، بس ما لگيت أحد.',
                        'وصلت لبيت {0}، لكن ما لگيت أحد.',
                        'وصلت لبيت {0}، بس ما شفت أحد.',
                        'من أحداث الزيارة: وصلت لبيت {0}، بس ما لگيت أحد.',
                        'نتيجة الزيارة: وصلت لبيت {0}، بس ما لگيت أحد.'],
 'NewDGRoleModel': ['صرت المتقمّص، وراح تستلم دور {0} إذا مات.',
                    'تغيّر بالدور: صرت المتقمّص، وراح تستلم دور {0} إذا مات.',
                    'تحوّل جديد: صرت المتقمّص، وراح تستلم دور {0} إذا مات.',
                    'الدور تبدّل: صرت المتقمّص، وراح تستلم دور {0} إذا مات.',
                    'هسه تغير الوضع: صرت المتقمّص، وراح تستلم دور {0} إذا مات.'],
 'CHHuntedYou': ['صيّاد الطايفة زارك وكشف دورك وقتلك.',
                 'من أحداث الطايفة: صيّاد الطايفة زارك وكشف دورك وقتلك.',
                 'نتيجة المحاولة: صيّاد الطايفة زارك وكشف دورك وقتلك.',
                 'اللي صار ويا الطايفة: صيّاد الطايفة زارك وكشف دورك وقتلك.',
                 'تفاصيل الحدث: صيّاد الطايفة زارك وكشف دورك وقتلك.'],
 'AskArsonistNoDoused': ['🔥 بيت منو تختار ترشّه بالوقود؟',
                         'اختيارك هسه: 🔥 بيت منو تختار ترشّه بالوقود؟',
                         'القرار إلك: 🔥 بيت منو تختار ترشّه بالوقود؟',
                         'دورك تختار: 🔥 بيت منو تختار ترشّه بالوقود؟',
                         'حدّد اختيارك: 🔥 بيت منو تختار ترشّه بالوقود؟'],
 'AlreadyDousedList': ['\\nالبيوت اللي رشّيتها بالوقود: {0}',
                       'اللي صار: \\nالبيوت اللي رشّيتها بالوقود: {0}',
                       'هسه الخبر: \\nالبيوت اللي رشّيتها بالوقود: {0}',
                       'من أحداث الكيم: \\nالبيوت اللي رشّيتها بالوقود: {0}',
                       'تفاصيل الحدث: \\nالبيوت اللي رشّيتها بالوقود: {0}'],
 'DoppelgangerEnd': ['المتقمّص {0} بقى وحده، وما بقى أحد يستلم دوره.',
                     '🏆 ختام الكيم: المتقمّص {0} بقى وحده، وما بقى أحد يستلم دوره.',
                     'المواجهة الأخيرة: المتقمّص {0} بقى وحده، وما بقى أحد يستلم دوره.',
                     'النتيجة النهائية: المتقمّص {0} بقى وحده، وما بقى أحد يستلم دوره.',
                     'هنا انتهت السالفة: المتقمّص {0} بقى وحده، وما بقى أحد يستلم دوره.'],
 'ArsonistNotFrozen': ['الذيب الثلجي حاول يجمّدك، بس ذاب الجليد وبقيت تگدر تتحرك.',
                       'الذيب الثلجي حاول يجمّدك، لكن ذاب الجليد وبقيت تگدر تتحرك.',
                       'الذيب الثلجي حاول يجمّدك، بس ذاب الجليد وبقيت تگدر هسه تتحرك.',
                       '❄️ خبر التجميد: الذيب الثلجي حاول يجمّدك، بس ذاب الجليد وبقيت تگدر تتحرك.',
                       'من برد الليل: الذيب الثلجي حاول يجمّدك، بس ذاب الجليد وبقيت تگدر تتحرك.'],
 'AskChef': ['🍚 بباب بيت منو تريد تنثر التمن؟',
             '🍚 اختار البيت اللي تريد تراقبه بالتمن.',
             '🍚 آثار التمن تساعدك تراقب الحركة، بيت منو تختار؟',
             '🍚 وين تريد تنثر التمن اليوم؟ اختار صاحب البيت.',
             '🍚 حدّد اللاعب اللي تريد تراقب باب بيته اليوم.'],
 'ChefFrozen': ['الذيب الثلجي جمّدك، فما گدرت تطلع تستخدم قدرتك.',
                'الذيب الثلجي جمّدك، فما لحگت تطلع تستخدم قدرتك.',
                '❄️ خبر التجميد: الذيب الثلجي جمّدك، فما گدرت تطلع تستخدم قدرتك.',
                'من برد الليل: الذيب الثلجي جمّدك، فما گدرت تطلع تستخدم قدرتك.',
                'نتيجة التجميد: الذيب الثلجي جمّدك، فما گدرت تطلع تستخدم قدرتك.'],
 'ActionTrackNotHomeVisitedByMul': ['🍚 آثار التمن تكشف إن {0} طلع من بيته بالليل وزاره {1} أشخاص.',
                                    '🍚 آثار التمن تكشف إن {0} طلع من بيته أثناء الليل وزاره {1} أشخاص.',
                                    'نتيجة التحري: 🍚 آثار التمن تكشف إن {0} طلع من بيته بالليل وزاره {1} أشخاص.',
                                    'معلومة جديدة: 🍚 آثار التمن تكشف إن {0} طلع من بيته بالليل وزاره {1} أشخاص.',
                                    'هذا اللي انكشف: 🍚 آثار التمن تكشف إن {0} طلع من بيته بالليل وزاره {1} أشخاص.'],
 'ActionTrackNotHomeVisitedByOne': ['🍚 آثار التمن تكشف إن {0} طلع من بيته وزاره شخص واحد.',
                                    'نتيجة التحري: 🍚 آثار التمن تكشف إن {0} طلع من بيته وزاره شخص واحد.',
                                    'معلومة جديدة: 🍚 آثار التمن تكشف إن {0} طلع من بيته وزاره شخص واحد.',
                                    'هذا اللي انكشف: 🍚 آثار التمن تكشف إن {0} طلع من بيته وزاره شخص واحد.',
                                    'نتيجة قدرتك: 🍚 آثار التمن تكشف إن {0} طلع من بيته وزاره شخص واحد.'],
 'ActionTrackHomeVisitedByMul': ['🍚 {0} بقى ببيته بالليل، والآثار تبين زاره {1} أشخاص.',
                                 '🍚 {0} بقى ببيته أثناء الليل، والآثار تبين زاره {1} أشخاص.',
                                 '🍚 {0} بقى بمنزله بالليل، والآثار تبين زاره {1} أشخاص.',
                                 'نتيجة التحري: 🍚 {0} بقى ببيته بالليل، والآثار تبين زاره {1} أشخاص.',
                                 'معلومة جديدة: 🍚 {0} بقى ببيته بالليل، والآثار تبين زاره {1} أشخاص.'],
 'ActionTrackHomeVisitedByOne': ['🍚 {0} بقى ببيته وزاره شخص واحد حسب الآثار.',
                                 '🍚 {0} بقى بمنزله وزاره شخص واحد حسب الآثار.',
                                 'نتيجة التحري: 🍚 {0} بقى ببيته وزاره شخص واحد حسب الآثار.',
                                 'معلومة جديدة: 🍚 {0} بقى ببيته وزاره شخص واحد حسب الآثار.',
                                 'هذا اللي انكشف: 🍚 {0} بقى ببيته وزاره شخص واحد حسب الآثار.'],
 'ActionTrackNotHomeNotVisited': ['🍚 {0} طلع من بيته بالليل، وما زاره أحد.',
                                  '🍚 {0} طلع من بيته أثناء الليل، وما زاره أحد.',
                                  'نتيجة التحري: 🍚 {0} طلع من بيته بالليل، وما زاره أحد.',
                                  'معلومة جديدة: 🍚 {0} طلع من بيته بالليل، وما زاره أحد.',
                                  'هذا اللي انكشف: 🍚 {0} طلع من بيته بالليل، وما زاره أحد.'],
 'ActionTrackHomeNotVisited': ['🍚 {0} بقى ببيته بالليل وما زاره أحد.',
                               '🍚 {0} بقى ببيته أثناء الليل وما زاره أحد.',
                               '🍚 {0} بقى بمنزله بالليل وما زاره أحد.',
                               'نتيجة التحري: 🍚 {0} بقى ببيته بالليل وما زاره أحد.',
                               'معلومة جديدة: 🍚 {0} بقى ببيته بالليل وما زاره أحد.'],
 'BarkeepFrozen': ['الذيب الثلجي جمّدك، والبار بقى مسدود هالليلة.',
                   'الذيب الثلجي جمّدك، والبار بقى مسدود الليلة.',
                   '❄️ خبر التجميد: الذيب الثلجي جمّدك، والبار بقى مسدود هالليلة.',
                   'من برد الليل: الذيب الثلجي جمّدك، والبار بقى مسدود هالليلة.',
                   'نتيجة التجميد: الذيب الثلجي جمّدك، والبار بقى مسدود هالليلة.'],
 'VillagerVisitBar': ['مريت عالبار وشربت ورجعت للبيت. مجموع زياراتك: {0}.',
                      'اللي صار: مريت عالبار وشربت ورجعت للبيت. مجموع زياراتك: {0}.',
                      'هسه الخبر: مريت عالبار وشربت ورجعت للبيت. مجموع زياراتك: {0}.',
                      'من أحداث الكيم: مريت عالبار وشربت ورجعت للبيت. مجموع زياراتك: {0}.',
                      'تفاصيل الحدث: مريت عالبار وشربت ورجعت للبيت. مجموع زياراتك: {0}.'],
 'VillagerVisitBarTurns': ['زرت البار مرة ثالثة ويا صاحبه {0}، وهسه صرت السكران.',
                           'اللي صار: زرت البار مرة ثالثة ويا صاحبه {0}، وهسه صرت السكران.',
                           'هسه الخبر: زرت البار مرة ثالثة ويا صاحبه {0}، وهسه صرت السكران.',
                           'من أحداث الكيم: زرت البار مرة ثالثة ويا صاحبه {0}، وهسه صرت السكران.',
                           'تفاصيل الحدث: زرت البار مرة ثالثة ويا صاحبه {0}، وهسه صرت السكران.'],
 'VillagerVisitBurningBar': ['دخلت البار بالليل، بس احترق قبل لا تگدر تطلع. انتهى دورك.',
                             'دخلت البار أثناء الليل، بس احترق قبل لا تگدر تطلع. انتهى دورك.',
                             'دخلت البار بالليل، لكن احترق قبل لا تگدر تطلع. انتهى دورك.',
                             'دخلت البار بالليل، بس احترق قبل لا تگدر تطلع. خلص دورك.',
                             'دخلت البار بالليل، بس احترق قبل لا تگدر هسه تطلع. انتهى دورك.'],
 'BarOpenEmpty': ['فتحت البار هالليلة، بس محد إجاك.',
                  'فتحت البار الليلة، بس محد إجاك.',
                  'فتحت البار هالليلة، لكن محد إجاك.',
                  'اللي صار: فتحت البار هالليلة، بس محد إجاك.',
                  'هسه الخبر: فتحت البار هالليلة، بس محد إجاك.'],
 'BarOpenFull': ['فتحت البار واجوك زباين. عددهم هالليلة: {0}.',
                 'فتحت البار واجوك زباين. عددهم الليلة: {0}.',
                 'اللي صار: فتحت البار واجوك زباين. عددهم هالليلة: {0}.',
                 'هسه الخبر: فتحت البار واجوك زباين. عددهم هالليلة: {0}.',
                 'من أحداث الكيم: فتحت البار واجوك زباين. عددهم هالليلة: {0}.'],
 'BarNewDrunks': ['🍻 هذوله صاروا سكارى هالليلة: {0}.',
                  '🍻 هذوله صاروا سكارى الليلة: {0}.',
                  'اللي صار: 🍻 هذوله صاروا سكارى هالليلة: {0}.',
                  'هسه الخبر: 🍻 هذوله صاروا سكارى هالليلة: {0}.',
                  'من أحداث الكيم: 🍻 هذوله صاروا سكارى هالليلة: {0}.'],
 'BarVisitorBurn': ['{0} زار البار وهو يحترق، ومات بالحريق. {1}',
                    '🔥 من أخبار الحريق: {0} زار البار وهو يحترق، ومات بالحريق. {1}',
                    'نتيجة الحدث: {0} زار البار وهو يحترق، ومات بالحريق. {1}',
                    'من أحداث الحرّاق: {0} زار البار وهو يحترق، ومات بالحريق. {1}',
                    'هذا اللي صار: {0} زار البار وهو يحترق، ومات بالحريق. {1}'],
 'AskConvert': ['👤 منو تختار تحاول تضمه للطايفة؟',
                '👤 الطايفة تنتظر اختيارك. منو الهدف هالليلة؟',
                '👤 اختار لاعب تحاولون تحولونه للطايفة.',
                '👤 منو تحاولون تكسبونه لصفوفكم؟',
                '👤 حدد الشخص اللي تريد تضمه للطايفة هالليلة.'],
 'SecondsAdded': ['زادت مدة الانضمام {0} ثانية، وباقي {1} للانضمام.',
                  'اللي صار: زادت مدة الانضمام {0} ثانية، وباقي {1} للانضمام.',
                  'هسه الخبر: زادت مدة الانضمام {0} ثانية، وباقي {1} للانضمام.',
                  'من أحداث الكيم: زادت مدة الانضمام {0} ثانية، وباقي {1} للانضمام.',
                  'تفاصيل الحدث: زادت مدة الانضمام {0} ثانية، وباقي {1} للانضمام.'],
 'SecondsRemoved': ['نقصت مدة الانضمام {0} ثانية، وباقي {1} للانضمام.',
                    'اللي صار: نقصت مدة الانضمام {0} ثانية، وباقي {1} للانضمام.',
                    'هسه الخبر: نقصت مدة الانضمام {0} ثانية، وباقي {1} للانضمام.',
                    'من أحداث الكيم: نقصت مدة الانضمام {0} ثانية، وباقي {1} للانضمام.',
                    'تفاصيل الحدث: نقصت مدة الانضمام {0} ثانية، وباقي {1} للانضمام.'],
 'CantExtend': ['بس الأدمنية يگدرون يمددون الوقت أكثر من مرة.',
                'لكن الأدمنية يگدرون يمددون الوقت أكثر من مرة.',
                'اللي صار: بس الأدمنية يگدرون يمددون الوقت أكثر من مرة.',
                'هسه الخبر: بس الأدمنية يگدرون يمددون الوقت أكثر من مرة.',
                'من أحداث الكيم: بس الأدمنية يگدرون يمددون الوقت أكثر من مرة.'],
 'WolvesEatDrunkBlockSecondKill': ['{0} طلع السكران! سكرتوا من وراه وما تگدرون تهاجمون {1}.',
                                   '{0} طلع السكران! سكرتوا من وراه وما تگدر هسهون تهاجمون {1}.',
                                   'نتيجة المواجهة: {0} طلع السكران! سكرتوا من وراه وما تگدرون تهاجمون {1}.',
                                   'من أحداث الكيم: {0} طلع السكران! سكرتوا من وراه وما تگدرون تهاجمون {1}.',
                                   'اللي صار بالمواجهة: {0} طلع السكران! سكرتوا من وراه وما تگدرون تهاجمون {1}.'],
 'NotMember': ['ما تگدر تدخل، لأنك مو عضو بـ {0}.',
               'ما تگدر هسه تدخل، لأنك مو عضو بـ {0}.',
               'اللي صار: ما تگدر تدخل، لأنك مو عضو بـ {0}.',
               'هسه الخبر: ما تگدر تدخل، لأنك مو عضو بـ {0}.',
               'من أحداث الكيم: ما تگدر تدخل، لأنك مو عضو بـ {0}.'],
 'JoinByButton': ['اللي يريد يلعب، يدوس زر الانضمام.',
                  'اللي صار: اللي يريد يلعب، يدوس زر الانضمام.',
                  'هسه الخبر: اللي يريد يلعب، يدوس زر الانضمام.',
                  'من أحداث الكيم: اللي يريد يلعب، يدوس زر الانضمام.',
                  'تفاصيل الحدث: اللي يريد يلعب، يدوس زر الانضمام.'],
 'PlayerVoteCounts': ['عدد اللي صوّتوا: {0} من أصل {1}.',
                      'اللي صار: عدد اللي صوّتوا: {0} من أصل {1}.',
                      'هسه الخبر: عدد اللي صوّتوا: {0} من أصل {1}.',
                      'من أحداث الكيم: عدد اللي صوّتوا: {0} من أصل {1}.',
                      'تفاصيل الحدث: عدد اللي صوّتوا: {0} من أصل {1}.'],
 'NoAutoJoin': ['{0}، دوس زر الانضمام حتى تدخل ويانا.',
                'اللي صار: {0}، دوس زر الانضمام حتى تدخل ويانا.',
                'هسه الخبر: {0}، دوس زر الانضمام حتى تدخل ويانا.',
                'من أحداث الكيم: {0}، دوس زر الانضمام حتى تدخل ويانا.',
                'تفاصيل الحدث: {0}، دوس زر الانضمام حتى تدخل ويانا.'],
 'HaveJoined': ['انضموا للقرية: {0}.',
                'اللي صار: انضموا للقرية: {0}.',
                'هسه الخبر: انضموا للقرية: {0}.',
                'من أحداث الكيم: انضموا للقرية: {0}.',
                'تفاصيل الحدث: انضموا للقرية: {0}.'],
 'YouJoined': ['ثبتنا انضمامك بكيم {0}. دورك يوصلك بالخاص من يبدي.',
               'اللي صار: ثبتنا انضمامك بكيم {0}. دورك يوصلك بالخاص من يبدي.',
               'هسه الخبر: ثبتنا انضمامك بكيم {0}. دورك يوصلك بالخاص من يبدي.',
               'من أحداث الكيم: ثبتنا انضمامك بكيم {0}. دورك يوصلك بالخاص من يبدي.',
               'تفاصيل الحدث: ثبتنا انضمامك بكيم {0}. دورك يوصلك بالخاص من يبدي.'],
 'AlreadyOnWaitList': ['إنت موجود بقائمة الانتظار لـ {0} من قبل.',
                       'اللي صار: إنت موجود بقائمة الانتظار لـ {0} من قبل.',
                       'هسه الخبر: إنت موجود بقائمة الانتظار لـ {0} من قبل.',
                       'من أحداث الكيم: إنت موجود بقائمة الانتظار لـ {0} من قبل.',
                       'تفاصيل الحدث: إنت موجود بقائمة الانتظار لـ {0} من قبل.'],
 'AddedToWaitList': ['ضفناك لقائمة الانتظار لـ {0}. من يبدي كيم جديد راح أدزلك إشعار.',
                     'اللي صار: ضفناك لقائمة الانتظار لـ {0}. من يبدي كيم جديد راح أدزلك إشعار.',
                     'هسه الخبر: ضفناك لقائمة الانتظار لـ {0}. من يبدي كيم جديد راح أدزلك إشعار.',
                     'من أحداث الكيم: ضفناك لقائمة الانتظار لـ {0}. من يبدي كيم جديد راح أدزلك إشعار.',
                     'تفاصيل الحدث: ضفناك لقائمة الانتظار لـ {0}. من يبدي كيم جديد راح أدزلك إشعار.'],
 'DeletedFromWaitList': ['طلعناك من قائمة الانتظار لـ {0}.',
                         'اللي صار: طلعناك من قائمة الانتظار لـ {0}.',
                         'هسه الخبر: طلعناك من قائمة الانتظار لـ {0}.',
                         'من أحداث الكيم: طلعناك من قائمة الانتظار لـ {0}.',
                         'تفاصيل الحدث: طلعناك من قائمة الانتظار لـ {0}.'],
 'GroupNotFound': ['ما لگيت الكروب. دز الأمر بالكروب أو اكتب الرابط أو المعرّف وياه.',
                   'ما شفت الكروب. دز الأمر بالكروب أو اكتب الرابط أو المعرّف وياه.',
                   'اللي صار: ما لگيت الكروب. دز الأمر بالكروب أو اكتب الرابط أو المعرّف وياه.',
                   'هسه الخبر: ما لگيت الكروب. دز الأمر بالكروب أو اكتب الرابط أو المعرّف وياه.',
                   'من أحداث الكيم: ما لگيت الكروب. دز الأمر بالكروب أو اكتب الرابط أو المعرّف وياه.'],
 'GroupIdleCount': ['{0} من هالمرات صارت بهالكروب.',
                    'اللي صار: {0} من هالمرات صارت بهالكروب.',
                    'هسه الخبر: {0} من هالمرات صارت بهالكروب.',
                    'من أحداث الكيم: {0} من هالمرات صارت بهالكروب.',
                    'تفاصيل الحدث: {0} من هالمرات صارت بهالكروب.'],
 'NodeShutsDown': ['صار خلل بالسيرفر وانتهى الكيم. جرّبوا مرة ثانية بعدين.',
                   'اللي صار: صار خلل بالسيرفر وانتهى الكيم. جرّبوا مرة ثانية بعدين.',
                   'هسه الخبر: صار خلل بالسيرفر وانتهى الكيم. جرّبوا مرة ثانية بعدين.',
                   'من أحداث الكيم: صار خلل بالسيرفر وانتهى الكيم. جرّبوا مرة ثانية بعدين.',
                   'تفاصيل الحدث: صار خلل بالسيرفر وانتهى الكيم. جرّبوا مرة ثانية بعدين.'],
 'SentPrivate': ['دزّيتلك رسالة بالخاص.',
                 'اللي صار: دزّيتلك رسالة بالخاص.',
                 'هسه الخبر: دزّيتلك رسالة بالخاص.',
                 'من أحداث الكيم: دزّيتلك رسالة بالخاص.',
                 'تفاصيل الحدث: دزّيتلك رسالة بالخاص.'],
 'StartPM': ['افتح الخاص وياي واضغط بدء حتى أگدر أدزلك دورك.',
             'اللي صار: افتح الخاص وياي واضغط بدء حتى أگدر أدزلك دورك.',
             'هسه الخبر: افتح الخاص وياي واضغط بدء حتى أگدر أدزلك دورك.',
             'من أحداث الكيم: افتح الخاص وياي واضغط بدء حتى أگدر أدزلك دورك.',
             'تفاصيل الحدث: افتح الخاص وياي واضغط بدء حتى أگدر أدزلك دورك.'],
 'PMTrue': ['تمام، هسه أگدر أراسلك بالخاص.',
            'اللي صار: تمام، هسه أگدر أراسلك بالخاص.',
            'هسه الخبر: تمام، هسه أگدر أراسلك بالخاص.',
            'من أحداث الكيم: تمام، هسه أگدر أراسلك بالخاص.',
            'تفاصيل الحدث: تمام، هسه أگدر أراسلك بالخاص.'],
 'JoinFromGroup': ['الانضمام للكيم يكون من الكروب.',
                   'اللي صار: الانضمام للكيم يكون من الكروب.',
                   'هسه الخبر: الانضمام للكيم يكون من الكروب.',
                   'من أحداث الكيم: الانضمام للكيم يكون من الكروب.',
                   'تفاصيل الحدث: الانضمام للكيم يكون من الكروب.'],
 'StartFromGroup': ['افتح الكيم بالكروب، مو بالخاص.',
                    'اللي صار: افتح الكيم بالكروب، مو بالخاص.',
                    'هسه الخبر: افتح الكيم بالكروب، مو بالخاص.',
                    'من أحداث الكيم: افتح الكيم بالكروب، مو بالخاص.',
                    'تفاصيل الحدث: افتح الكيم بالكروب، مو بالخاص.'],
 'PlayerNoPM': ['{0} ما فتح الخاص ويا البوت، فطلع من الكيم.',
                'اللي صار: {0} ما فتح الخاص ويا البوت، فطلع من الكيم.',
                'هسه الخبر: {0} ما فتح الخاص ويا البوت، فطلع من الكيم.',
                'من أحداث الكيم: {0} ما فتح الخاص ويا البوت، فطلع من الكيم.',
                'تفاصيل الحدث: {0} ما فتح الخاص ويا البوت، فطلع من الكيم.'],
 'NoNodes': ['سيرفرات الكيم مو متوفرة هسه. جرّبوا بعدين.',
             'اللي صار: سيرفرات الكيم مو متوفرة هسه. جرّبوا بعدين.',
             'هسه الخبر: سيرفرات الكيم مو متوفرة هسه. جرّبوا بعدين.',
             'من أحداث الكيم: سيرفرات الكيم مو متوفرة هسه. جرّبوا بعدين.',
             'تفاصيل الحدث: سيرفرات الكيم مو متوفرة هسه. جرّبوا بعدين.'],
 'GroupCommandOnly': ['هالأمر لازم تنفذه بالكروب.',
                      'اللي صار: هالأمر لازم تنفذه بالكروب.',
                      'هسه الخبر: هالأمر لازم تنفذه بالكروب.',
                      'من أحداث الكيم: هالأمر لازم تنفذه بالكروب.',
                      'تفاصيل الحدث: هالأمر لازم تنفذه بالكروب.'],
 'DetectiveEaten': ['🐺 صبحنا والمحقّق {0} ما رجع. الذيابة افترسته هالليلة.',
                    '🐺 الذيابة نفّذت هجومها على {0}. الضحية جان دورها المحقّق.',
                    '🐺 من طلع الصبح عرفنا إن {0} انقتل بهجوم الذيابة. دوره: المحقّق.',
                    '🐺 القرية خسرت المحقّق. {0} ما نجا من هجوم الذيابة.',
                    '🐺 انتهت ليلة الصيد بموت {0}، وطلع دوره المحقّق.'],
 'GuardianEaten': ['🐺 صبحنا والحارس {0} ما رجع. الذيابة افترسته هالليلة.',
                   '🐺 الذيابة نفّذت هجومها على {0}. الضحية جان دورها الحارس.',
                   '🐺 من طلع الصبح عرفنا إن {0} انقتل بهجوم الذيابة. دوره: الحارس.',
                   '🐺 القرية خسرت الحارس. {0} ما نجا من هجوم الذيابة.',
                   '🐺 انتهت ليلة الصيد بموت {0}، وطلع دوره الحارس.'],
 'GunnerEaten': ['🐺 صبحنا والمسلّح {0} ما رجع. الذيابة افترسته هالليلة.',
                 '🐺 الذيابة نفّذت هجومها على {0}. الضحية جان دورها المسلّح.',
                 '🐺 من طلع الصبح عرفنا إن {0} انقتل بهجوم الذيابة. دوره: المسلّح.',
                 '🐺 القرية خسرت المسلّح. {0} ما نجا من هجوم الذيابة.',
                 '🐺 انتهت ليلة الصيد بموت {0}، وطلع دوره المسلّح.'],
 'SeerEaten': ['🐺 صبحنا والعرّاف {0} ما رجع. الذيابة افترسته هالليلة.',
               '🐺 الذيابة نفّذت هجومها على {0}. الضحية جان دورها العرّاف.',
               '🐺 من طلع الصبح عرفنا إن {0} انقتل بهجوم الذيابة. دوره: العرّاف.',
               '🐺 القرية خسرت العرّاف. {0} ما نجا من هجوم الذيابة.',
               '🐺 انتهت ليلة الصيد بموت {0}، وطلع دوره العرّاف.'],
 'DrunkEaten': ['🐺 صبحنا والسكران {0} ما رجع. الذيابة افترسته هالليلة.',
                '🐺 الذيابة نفّذت هجومها على {0}. الضحية جان دورها السكران.',
                '🐺 من طلع الصبح عرفنا إن {0} انقتل بهجوم الذيابة. دوره: السكران.',
                '🐺 القرية خسرت السكران. {0} ما نجا من هجوم الذيابة.',
                '🐺 انتهت ليلة الصيد بموت {0}، وطلع دوره السكران.'],
 'FoolEaten': ['🐺 صبحنا والخبل {0} ما رجع. الذيابة افترسته هالليلة.',
               '🐺 الذيابة نفّذت هجومها على {0}. الضحية جان دورها الخبل.',
               '🐺 من طلع الصبح عرفنا إن {0} انقتل بهجوم الذيابة. دوره: الخبل.',
               '🐺 القرية خسرت الخبل. {0} ما نجا من هجوم الذيابة.',
               '🐺 انتهت ليلة الصيد بموت {0}، وطلع دوره الخبل.'],
 'HarlotEaten': ['🐺 صبحنا والزوارة {0} ما رجع. الذيابة افترسته هالليلة.',
                 '🐺 الذيابة نفّذت هجومها على {0}. الضحية جان دورها الزوارة.',
                 '🐺 من طلع الصبح عرفنا إن {0} انقتل بهجوم الذيابة. دوره: الزوارة.',
                 '🐺 القرية خسرت الزوارة. {0} ما نجا من هجوم الذيابة.',
                 '🐺 انتهت ليلة الصيد بموت {0}، وطلع دوره الزوارة.'],
 'MasonEaten': ['🐺 صبحنا والبنّاء {0} ما رجع. الذيابة افترسته هالليلة.',
                '🐺 الذيابة نفّذت هجومها على {0}. الضحية جان دورها البنّاء.',
                '🐺 من طلع الصبح عرفنا إن {0} انقتل بهجوم الذيابة. دوره: البنّاء.',
                '🐺 القرية خسرت البنّاء. {0} ما نجا من هجوم الذيابة.',
                '🐺 انتهت ليلة الصيد بموت {0}، وطلع دوره البنّاء.'],
 'ApprenticeSeerEaten': ['🐺 صبحنا وتلميذ العرّاف {0} ما رجع. الذيابة افترسته هالليلة.',
                         '🐺 الذيابة نفّذت هجومها على {0}. الضحية جان دورها تلميذ العرّاف.',
                         '🐺 من طلع الصبح عرفنا إن {0} انقتل بهجوم الذيابة. دوره: تلميذ العرّاف.',
                         '🐺 القرية خسرت تلميذ العرّاف. {0} ما نجا من هجوم الذيابة.',
                         '🐺 انتهت ليلة الصيد بموت {0}، وطلع دوره تلميذ العرّاف.'],
 'SorcererEaten': ['🐺 صبحنا والساحر {0} ما رجع. الذيابة افترسته هالليلة.',
                   '🐺 الذيابة نفّذت هجومها على {0}. الضحية جان دورها الساحر.',
                   '🐺 من طلع الصبح عرفنا إن {0} انقتل بهجوم الذيابة. دوره: الساحر.',
                   '🐺 القرية خسرت الساحر. {0} ما نجا من هجوم الذيابة.',
                   '🐺 انتهت ليلة الصيد بموت {0}، وطلع دوره الساحر.'],
 'WildChildEaten': ['🐺 صبحنا والولد المتوحّش {0} ما رجع. الذيابة افترسته هالليلة.',
                    '🐺 الذيابة نفّذت هجومها على {0}. الضحية جان دورها الولد المتوحّش.',
                    '🐺 من طلع الصبح عرفنا إن {0} انقتل بهجوم الذيابة. دوره: الولد المتوحّش.',
                    '🐺 القرية خسرت الولد المتوحّش. {0} ما نجا من هجوم الذيابة.',
                    '🐺 انتهت ليلة الصيد بموت {0}، وطلع دوره الولد المتوحّش.'],
 'BlacksmithKilled': ['🔪 السفّاح ضرب هالليلة، وقتل {0}. دوره: الحدّاد.',
                      '🔪 صبحنا على خبر مقتل {0} على إيد السفّاح. طلع الحدّاد.',
                      '🔪 ما مر الليل بسلام. السفّاح قتل الحدّاد {0}.',
                      '🔪 القرية خسرت {0} بعد هجوم السفّاح. دور الضحية: الحدّاد.',
                      '🔪 السفّاح اختار ضحيته: {0}. كان الحدّاد.'],
 'CultistKilled': ['🔪 السفّاح ضرب هالليلة، وقتل {0}. دوره: عضو الطايفة.',
                   '🔪 صبحنا على خبر مقتل {0} على إيد السفّاح. طلع عضو الطايفة.',
                   '🔪 ما مر الليل بسلام. السفّاح قتل عضو الطايفة {0}.',
                   '🔪 القرية خسرت {0} بعد هجوم السفّاح. دور الضحية: عضو الطايفة.',
                   '🔪 السفّاح اختار ضحيته: {0}. كان عضو الطايفة.'],
 'CupidKilled': ['🔪 السفّاح ضرب هالليلة، وقتل {0}. دوره: الخطّابة.',
                 '🔪 صبحنا على خبر مقتل {0} على إيد السفّاح. طلع الخطّابة.',
                 '🔪 ما مر الليل بسلام. السفّاح قتل الخطّابة {0}.',
                 '🔪 القرية خسرت {0} بعد هجوم السفّاح. دور الضحية: الخطّابة.',
                 '🔪 السفّاح اختار ضحيته: {0}. كان الخطّابة.'],
 'DrunkKilled': ['🔪 السفّاح ضرب هالليلة، وقتل {0}. دوره: السكران.',
                 '🔪 صبحنا على خبر مقتل {0} على إيد السفّاح. طلع السكران.',
                 '🔪 ما مر الليل بسلام. السفّاح قتل السكران {0}.',
                 '🔪 القرية خسرت {0} بعد هجوم السفّاح. دور الضحية: السكران.',
                 '🔪 السفّاح اختار ضحيته: {0}. كان السكران.'],
 'GuardianAngelKilled': ['🔪 السفّاح ضرب هالليلة، وقتل {0}. دوره: الحارس.',
                         '🔪 صبحنا على خبر مقتل {0} على إيد السفّاح. طلع الحارس.',
                         '🔪 ما مر الليل بسلام. السفّاح قتل الحارس {0}.',
                         '🔪 القرية خسرت {0} بعد هجوم السفّاح. دور الضحية: الحارس.',
                         '🔪 السفّاح اختار ضحيته: {0}. كان الحارس.'],
 'GunnerKilled': ['🔪 السفّاح ضرب هالليلة، وقتل {0}. دوره: المسلّح.',
                  '🔪 صبحنا على خبر مقتل {0} على إيد السفّاح. طلع المسلّح.',
                  '🔪 ما مر الليل بسلام. السفّاح قتل المسلّح {0}.',
                  '🔪 القرية خسرت {0} بعد هجوم السفّاح. دور الضحية: المسلّح.',
                  '🔪 السفّاح اختار ضحيته: {0}. كان المسلّح.'],
 'MayorKilled': ['🔪 السفّاح ضرب هالليلة، وقتل {0}. دوره: المختار.',
                 '🔪 صبحنا على خبر مقتل {0} على إيد السفّاح. طلع المختار.',
                 '🔪 ما مر الليل بسلام. السفّاح قتل المختار {0}.',
                 '🔪 القرية خسرت {0} بعد هجوم السفّاح. دور الضحية: المختار.',
                 '🔪 السفّاح اختار ضحيته: {0}. كان المختار.'],
 'PrinceKilled': ['🔪 السفّاح ضرب هالليلة، وقتل {0}. دوره: الأمير.',
                  '🔪 صبحنا على خبر مقتل {0} على إيد السفّاح. طلع الأمير.',
                  '🔪 ما مر الليل بسلام. السفّاح قتل الأمير {0}.',
                  '🔪 القرية خسرت {0} بعد هجوم السفّاح. دور الضحية: الأمير.',
                  '🔪 السفّاح اختار ضحيته: {0}. كان الأمير.'],
 'SeerKilled': ['🔪 السفّاح ضرب هالليلة، وقتل {0}. دوره: العرّاف.',
                '🔪 صبحنا على خبر مقتل {0} على إيد السفّاح. طلع العرّاف.',
                '🔪 ما مر الليل بسلام. السفّاح قتل العرّاف {0}.',
                '🔪 القرية خسرت {0} بعد هجوم السفّاح. دور الضحية: العرّاف.',
                '🔪 السفّاح اختار ضحيته: {0}. كان العرّاف.'],
 'RoleInfoCursed': ['دورك هالكيم: الملعون.\\n\\nتلعب ويا القرية مثل القروي. إذا الذيابة هاجمتك بدل ما تموت تتحول لذيب '
                    'وتبدّل فريقك.',
                    'إنت الملعون بهالجولة.\\n\\nتلعب ويا القرية مثل القروي. إذا الذيابة هاجمتك بدل ما تموت تتحول لذيب '
                    'وتبدّل فريقك.',
                    'الحظ اختار إلك دور الملعون.\\n\\nتلعب ويا القرية مثل القروي. إذا الذيابة هاجمتك بدل ما تموت تتحول '
                    'لذيب وتبدّل فريقك.',
                    'هالمرة راح تلعب بدور الملعون.\\n\\nتلعب ويا القرية مثل القروي. إذا الذيابة هاجمتك بدل ما تموت '
                    'تتحول لذيب وتبدّل فريقك.',
                    'وصل دورك: الملعون.\\n\\nتلعب ويا القرية مثل القروي. إذا الذيابة هاجمتك بدل ما تموت تتحول لذيب '
                    'وتبدّل فريقك.'],
 'RoleInfoDetective': ['دورك هالكيم: المحقّق.\\n\\nكل نهار تگدر تختار لاعب تحقق وياه وتكشف دوره. انتبه، احتمال 40% '
                       'الذيابة تعرف هويتك من التحقيق.',
                       'إنت المحقّق بهالجولة.\\n\\nكل نهار تگدر تختار لاعب تحقق وياه وتكشف دوره. انتبه، احتمال 40% '
                       'الذيابة تعرف هويتك من التحقيق.',
                       'الحظ اختار إلك دور المحقّق.\\n\\nكل نهار تگدر تختار لاعب تحقق وياه وتكشف دوره. انتبه، احتمال '
                       '40% الذيابة تعرف هويتك من التحقيق.',
                       'هالمرة راح تلعب بدور المحقّق.\\n\\nكل نهار تگدر تختار لاعب تحقق وياه وتكشف دوره. انتبه، احتمال '
                       '40% الذيابة تعرف هويتك من التحقيق.',
                       'وصل دورك: المحقّق.\\n\\nكل نهار تگدر تختار لاعب تحقق وياه وتكشف دوره. انتبه، احتمال 40% '
                       'الذيابة تعرف هويتك من التحقيق.'],
 'RoleInfoDrunk': ['دورك هالكيم: السكران.\\n\\nإنت ويا القرية وما عندك حركة خاصة. إذا الذيابة افترستك، تسكر من وراك '
                   'وما تگدر تنفذ هجومها الجاي.',
                   'إنت السكران بهالجولة.\\n\\nإنت ويا القرية وما عندك حركة خاصة. إذا الذيابة افترستك، تسكر من وراك '
                   'وما تگدر تنفذ هجومها الجاي.',
                   'الحظ اختار إلك دور السكران.\\n\\nإنت ويا القرية وما عندك حركة خاصة. إذا الذيابة افترستك، تسكر من '
                   'وراك وما تگدر تنفذ هجومها الجاي.',
                   'هالمرة راح تلعب بدور السكران.\\n\\nإنت ويا القرية وما عندك حركة خاصة. إذا الذيابة افترستك، تسكر من '
                   'وراك وما تگدر تنفذ هجومها الجاي.',
                   'وصل دورك: السكران.\\n\\nإنت ويا القرية وما عندك حركة خاصة. إذا الذيابة افترستك، تسكر من وراك وما '
                   'تگدر تنفذ هجومها الجاي.'],
 'RoleInfoGuardianAngel': ['دورك هالكيم: الحارس.\\n\\nكل ليلة تختار لاعب تحميه من الهجوم. إذا اخترت تحرس ذيب، احتمال '
                           '50% يقتلك.',
                           'إنت الحارس بهالجولة.\\n\\nكل ليلة تختار لاعب تحميه من الهجوم. إذا اخترت تحرس ذيب، احتمال '
                           '50% يقتلك.',
                           'الحظ اختار إلك دور الحارس.\\n\\nكل ليلة تختار لاعب تحميه من الهجوم. إذا اخترت تحرس ذيب، '
                           'احتمال 50% يقتلك.',
                           'هالمرة راح تلعب بدور الحارس.\\n\\nكل ليلة تختار لاعب تحميه من الهجوم. إذا اخترت تحرس ذيب، '
                           'احتمال 50% يقتلك.',
                           'وصل دورك: الحارس.\\n\\nكل ليلة تختار لاعب تحميه من الهجوم. إذا اخترت تحرس ذيب، احتمال 50% '
                           'يقتلك.'],
 'RoleInfoGunner': ['دورك هالكيم: المسلّح.\\n\\nعندك طلقتين بالكيم تستخدمهن بالنهار. من تطخ، القرية تعرف إنك المسلّح '
                    'ومو ذيب. اختار أهدافك بحذر.',
                    'إنت المسلّح بهالجولة.\\n\\nعندك طلقتين بالكيم تستخدمهن بالنهار. من تطخ، القرية تعرف إنك المسلّح '
                    'ومو ذيب. اختار أهدافك بحذر.',
                    'الحظ اختار إلك دور المسلّح.\\n\\nعندك طلقتين بالكيم تستخدمهن بالنهار. من تطخ، القرية تعرف إنك '
                    'المسلّح ومو ذيب. اختار أهدافك بحذر.',
                    'هالمرة راح تلعب بدور المسلّح.\\n\\nعندك طلقتين بالكيم تستخدمهن بالنهار. من تطخ، القرية تعرف إنك '
                    'المسلّح ومو ذيب. اختار أهدافك بحذر.',
                    'وصل دورك: المسلّح.\\n\\nعندك طلقتين بالكيم تستخدمهن بالنهار. من تطخ، القرية تعرف إنك المسلّح ومو '
                    'ذيب. اختار أهدافك بحذر.'],
 'RoleInfoHarlot': ['دورك هالكيم: الزوارة.\\n\\nكل ليلة تختار لاعب تزوره. إذا رجعت سالم تعرف إنه مو ذيب. إذا زرت ذيب '
                    'أو ضحية الذيابة، تموت. إذا هاجموا بيتك وإنت بالزيارة، تنجو من هجوم بيتك.',
                    'إنت الزوارة بهالجولة.\\n\\nكل ليلة تختار لاعب تزوره. إذا رجعت سالم تعرف إنه مو ذيب. إذا زرت ذيب '
                    'أو ضحية الذيابة، تموت. إذا هاجموا بيتك وإنت بالزيارة، تنجو من هجوم بيتك.',
                    'الحظ اختار إلك دور الزوارة.\\n\\nكل ليلة تختار لاعب تزوره. إذا رجعت سالم تعرف إنه مو ذيب. إذا زرت '
                    'ذيب أو ضحية الذيابة، تموت. إذا هاجموا بيتك وإنت بالزيارة، تنجو من هجوم بيتك.',
                    'هالمرة راح تلعب بدور الزوارة.\\n\\nكل ليلة تختار لاعب تزوره. إذا رجعت سالم تعرف إنه مو ذيب. إذا '
                    'زرت ذيب أو ضحية الذيابة، تموت. إذا هاجموا بيتك وإنت بالزيارة، تنجو من هجوم بيتك.',
                    'وصل دورك: الزوارة.\\n\\nكل ليلة تختار لاعب تزوره. إذا رجعت سالم تعرف إنه مو ذيب. إذا زرت ذيب أو '
                    'ضحية الذيابة، تموت. إذا هاجموا بيتك وإنت بالزيارة، تنجو من هجوم بيتك.'],
 'RoleInfoTraitor': ['دورك هالكيم: الخاين.\\n\\nتلعب ويا القرية بالبداية. إذا ماتت كل الذيابة وإنت بعدك عايش، تتحول '
                     'لذيب. العرّاف ممكن يشوفك ذيب وممكن لا.',
                     'إنت الخاين بهالجولة.\\n\\nتلعب ويا القرية بالبداية. إذا ماتت كل الذيابة وإنت بعدك عايش، تتحول '
                     'لذيب. العرّاف ممكن يشوفك ذيب وممكن لا.',
                     'الحظ اختار إلك دور الخاين.\\n\\nتلعب ويا القرية بالبداية. إذا ماتت كل الذيابة وإنت بعدك عايش، '
                     'تتحول لذيب. العرّاف ممكن يشوفك ذيب وممكن لا.',
                     'هالمرة راح تلعب بدور الخاين.\\n\\nتلعب ويا القرية بالبداية. إذا ماتت كل الذيابة وإنت بعدك عايش، '
                     'تتحول لذيب. العرّاف ممكن يشوفك ذيب وممكن لا.',
                     'وصل دورك: الخاين.\\n\\nتلعب ويا القرية بالبداية. إذا ماتت كل الذيابة وإنت بعدك عايش، تتحول لذيب. '
                     'العرّاف ممكن يشوفك ذيب وممكن لا.'],
 'RoleInfoWolf': ['دورك هالكيم: الذيب.\\n\\nبالنهار حاول تبعد الشبهات عنك، وبالليل تختار ضحية ويا فريقك. هدفك تفوز ويا '
                  'الذيابة.',
                  'إنت الذيب بهالجولة.\\n\\nبالنهار حاول تبعد الشبهات عنك، وبالليل تختار ضحية ويا فريقك. هدفك تفوز ويا '
                  'الذيابة.',
                  'الحظ اختار إلك دور الذيب.\\n\\nبالنهار حاول تبعد الشبهات عنك، وبالليل تختار ضحية ويا فريقك. هدفك '
                  'تفوز ويا الذيابة.',
                  'هالمرة راح تلعب بدور الذيب.\\n\\nبالنهار حاول تبعد الشبهات عنك، وبالليل تختار ضحية ويا فريقك. هدفك '
                  'تفوز ويا الذيابة.',
                  'وصل دورك: الذيب.\\n\\nبالنهار حاول تبعد الشبهات عنك، وبالليل تختار ضحية ويا فريقك. هدفك تفوز ويا '
                  'الذيابة.'],
 'RoleInfoSeer': ['دورك هالكيم: العرّاف.\\n\\nكل ليلة تختار لاعب وتعرف دوره الظاهر إلك. انتبه لمن تكشف هويتك، الذيابة '
                  'ممكن تستهدفك.',
                  'إنت العرّاف بهالجولة.\\n\\nكل ليلة تختار لاعب وتعرف دوره الظاهر إلك. انتبه لمن تكشف هويتك، الذيابة '
                  'ممكن تستهدفك.',
                  'الحظ اختار إلك دور العرّاف.\\n\\nكل ليلة تختار لاعب وتعرف دوره الظاهر إلك. انتبه لمن تكشف هويتك، '
                  'الذيابة ممكن تستهدفك.',
                  'هالمرة راح تلعب بدور العرّاف.\\n\\nكل ليلة تختار لاعب وتعرف دوره الظاهر إلك. انتبه لمن تكشف هويتك، '
                  'الذيابة ممكن تستهدفك.',
                  'وصل دورك: العرّاف.\\n\\nكل ليلة تختار لاعب وتعرف دوره الظاهر إلك. انتبه لمن تكشف هويتك، الذيابة '
                  'ممكن تستهدفك.'],
 'RoleInfoVillager': ['دورك هالكيم: القروي.\\n\\nما عندك قدرة خاصة. بالنهار تناقش وتصوّت حتى تكشف الذيابة وتحمي '
                      'القرية.',
                      'إنت القروي بهالجولة.\\n\\nما عندك قدرة خاصة. بالنهار تناقش وتصوّت حتى تكشف الذيابة وتحمي '
                      'القرية.',
                      'الحظ اختار إلك دور القروي.\\n\\nما عندك قدرة خاصة. بالنهار تناقش وتصوّت حتى تكشف الذيابة وتحمي '
                      'القرية.',
                      'هالمرة راح تلعب بدور القروي.\\n\\nما عندك قدرة خاصة. بالنهار تناقش وتصوّت حتى تكشف الذيابة '
                      'وتحمي القرية.',
                      'وصل دورك: القروي.\\n\\nما عندك قدرة خاصة. بالنهار تناقش وتصوّت حتى تكشف الذيابة وتحمي القرية.'],
 'RoleInfoTanner': ['دورك هالكيم: الدبّاغ.\\n\\nهدفك تخلي القرية تصوّت عليك وتعدمك. إذا انعدمت، تفوز والبقية يخسرون.',
                    'إنت الدبّاغ بهالجولة.\\n\\nهدفك تخلي القرية تصوّت عليك وتعدمك. إذا انعدمت، تفوز والبقية يخسرون.',
                    'الحظ اختار إلك دور الدبّاغ.\\n\\nهدفك تخلي القرية تصوّت عليك وتعدمك. إذا انعدمت، تفوز والبقية '
                    'يخسرون.',
                    'هالمرة راح تلعب بدور الدبّاغ.\\n\\nهدفك تخلي القرية تصوّت عليك وتعدمك. إذا انعدمت، تفوز والبقية '
                    'يخسرون.',
                    'وصل دورك: الدبّاغ.\\n\\nهدفك تخلي القرية تصوّت عليك وتعدمك. إذا انعدمت، تفوز والبقية يخسرون.'],
 'RoleInfoWildChild': ['دورك هالكيم: الولد المتوحّش.\\n\\nببداية الكيم تختار لاعب يكون قدوتك. إذا مات وإنت عايش، تتحول '
                       'لذيب.',
                       'إنت الولد المتوحّش بهالجولة.\\n\\nببداية الكيم تختار لاعب يكون قدوتك. إذا مات وإنت عايش، تتحول '
                       'لذيب.',
                       'الحظ اختار إلك دور الولد المتوحّش.\\n\\nببداية الكيم تختار لاعب يكون قدوتك. إذا مات وإنت عايش، '
                       'تتحول لذيب.',
                       'هالمرة راح تلعب بدور الولد المتوحّش.\\n\\nببداية الكيم تختار لاعب يكون قدوتك. إذا مات وإنت '
                       'عايش، تتحول لذيب.',
                       'وصل دورك: الولد المتوحّش.\\n\\nببداية الكيم تختار لاعب يكون قدوتك. إذا مات وإنت عايش، تتحول '
                       'لذيب.'],
 'RoleInfoBeholder': ['دورك هالكيم: مراقب العرّاف.\\n\\nالبوت يعرفك على العرّاف الحقيقي، مو الخبل. غير هذا تلعب ويا '
                      'القرية.',
                      'إنت مراقب العرّاف بهالجولة.\\n\\nالبوت يعرفك على العرّاف الحقيقي، مو الخبل. غير هذا تلعب ويا '
                      'القرية.',
                      'الحظ اختار إلك دور مراقب العرّاف.\\n\\nالبوت يعرفك على العرّاف الحقيقي، مو الخبل. غير هذا تلعب '
                      'ويا القرية.',
                      'هالمرة راح تلعب بدور مراقب العرّاف.\\n\\nالبوت يعرفك على العرّاف الحقيقي، مو الخبل. غير هذا '
                      'تلعب ويا القرية.',
                      'وصل دورك: مراقب العرّاف.\\n\\nالبوت يعرفك على العرّاف الحقيقي، مو الخبل. غير هذا تلعب ويا '
                      'القرية.'],
 'RoleInfoApprenticeSeer': ['دورك هالكيم: تلميذ العرّاف.\\n\\nبالبداية تلعب مثل القروي. إذا مات العرّاف الحقيقي وإنت '
                            'عايش، تستلم قدرته وتصير العرّاف الجديد.',
                            'إنت تلميذ العرّاف بهالجولة.\\n\\nبالبداية تلعب مثل القروي. إذا مات العرّاف الحقيقي وإنت '
                            'عايش، تستلم قدرته وتصير العرّاف الجديد.',
                            'الحظ اختار إلك دور تلميذ العرّاف.\\n\\nبالبداية تلعب مثل القروي. إذا مات العرّاف الحقيقي '
                            'وإنت عايش، تستلم قدرته وتصير العرّاف الجديد.',
                            'هالمرة راح تلعب بدور تلميذ العرّاف.\\n\\nبالبداية تلعب مثل القروي. إذا مات العرّاف '
                            'الحقيقي وإنت عايش، تستلم قدرته وتصير العرّاف الجديد.',
                            'وصل دورك: تلميذ العرّاف.\\n\\nبالبداية تلعب مثل القروي. إذا مات العرّاف الحقيقي وإنت '
                            'عايش، تستلم قدرته وتصير العرّاف الجديد.'],
 'RoleInfoCultist': ['دورك هالكيم: عضو الطايفة.\\n\\nكل ليلة تختار لاعب تحاول تضمه للطايفة ويا جماعتك. هدفكم يصير كل '
                     'اللاعبين الباقين من الطايفة.',
                     'إنت عضو الطايفة بهالجولة.\\n\\nكل ليلة تختار لاعب تحاول تضمه للطايفة ويا جماعتك. هدفكم يصير كل '
                     'اللاعبين الباقين من الطايفة.',
                     'الحظ اختار إلك دور عضو الطايفة.\\n\\nكل ليلة تختار لاعب تحاول تضمه للطايفة ويا جماعتك. هدفكم '
                     'يصير كل اللاعبين الباقين من الطايفة.',
                     'هالمرة راح تلعب بدور عضو الطايفة.\\n\\nكل ليلة تختار لاعب تحاول تضمه للطايفة ويا جماعتك. هدفكم '
                     'يصير كل اللاعبين الباقين من الطايفة.',
                     'وصل دورك: عضو الطايفة.\\n\\nكل ليلة تختار لاعب تحاول تضمه للطايفة ويا جماعتك. هدفكم يصير كل '
                     'اللاعبين الباقين من الطايفة.'],
 'RoleInfoCultistHunter': ['دورك هالكيم: صيّاد الطايفة.\\n\\nكل ليلة تختار لاعب تتحرى عنه. إذا طلع عضو بالطايفة، '
                           'تقتله. إذا الطايفة حاولت تحولك، أحدث عضو عندهم يموت.',
                           'إنت صيّاد الطايفة بهالجولة.\\n\\nكل ليلة تختار لاعب تتحرى عنه. إذا طلع عضو بالطايفة، '
                           'تقتله. إذا الطايفة حاولت تحولك، أحدث عضو عندهم يموت.',
                           'الحظ اختار إلك دور صيّاد الطايفة.\\n\\nكل ليلة تختار لاعب تتحرى عنه. إذا طلع عضو بالطايفة، '
                           'تقتله. إذا الطايفة حاولت تحولك، أحدث عضو عندهم يموت.',
                           'هالمرة راح تلعب بدور صيّاد الطايفة.\\n\\nكل ليلة تختار لاعب تتحرى عنه. إذا طلع عضو '
                           'بالطايفة، تقتله. إذا الطايفة حاولت تحولك، أحدث عضو عندهم يموت.',
                           'وصل دورك: صيّاد الطايفة.\\n\\nكل ليلة تختار لاعب تتحرى عنه. إذا طلع عضو بالطايفة، تقتله. '
                           'إذا الطايفة حاولت تحولك، أحدث عضو عندهم يموت.'],
 'RoleInfoMason': ['دورك هالكيم: البنّاء.\\n\\nتعرف بقية البنّائين إذا موجودين، وهم يعرفوك. غير هذا تلعب مثل القروي.',
                   'إنت البنّاء بهالجولة.\\n\\nتعرف بقية البنّائين إذا موجودين، وهم يعرفوك. غير هذا تلعب مثل القروي.',
                   'الحظ اختار إلك دور البنّاء.\\n\\nتعرف بقية البنّائين إذا موجودين، وهم يعرفوك. غير هذا تلعب مثل '
                   'القروي.',
                   'هالمرة راح تلعب بدور البنّاء.\\n\\nتعرف بقية البنّائين إذا موجودين، وهم يعرفوك. غير هذا تلعب مثل '
                   'القروي.',
                   'وصل دورك: البنّاء.\\n\\nتعرف بقية البنّائين إذا موجودين، وهم يعرفوك. غير هذا تلعب مثل القروي.'],
 'RoleInfoCupid': ['دورك هالكيم: الخطّابة.\\n\\nببداية الكيم تختار لاعبين وتربط مصيرهم سوا. يعرفون بعض، بس ما يعرفون '
                   'أدوار بعض. إذا واحد مات يموت الثاني، وإذا فاز واحد يفوز الثاني وياه.',
                   'إنت الخطّابة بهالجولة.\\n\\nببداية الكيم تختار لاعبين وتربط مصيرهم سوا. يعرفون بعض، بس ما يعرفون '
                   'أدوار بعض. إذا واحد مات يموت الثاني، وإذا فاز واحد يفوز الثاني وياه.',
                   'الحظ اختار إلك دور الخطّابة.\\n\\nببداية الكيم تختار لاعبين وتربط مصيرهم سوا. يعرفون بعض، بس ما '
                   'يعرفون أدوار بعض. إذا واحد مات يموت الثاني، وإذا فاز واحد يفوز الثاني وياه.',
                   'هالمرة راح تلعب بدور الخطّابة.\\n\\nببداية الكيم تختار لاعبين وتربط مصيرهم سوا. يعرفون بعض، بس ما '
                   'يعرفون أدوار بعض. إذا واحد مات يموت الثاني، وإذا فاز واحد يفوز الثاني وياه.',
                   'وصل دورك: الخطّابة.\\n\\nببداية الكيم تختار لاعبين وتربط مصيرهم سوا. يعرفون بعض، بس ما يعرفون '
                   'أدوار بعض. إذا واحد مات يموت الثاني، وإذا فاز واحد يفوز الثاني وياه.'],
 'RoleInfoDoppelganger': ['دورك هالكيم: المتقمّص.\\n\\nببداية الكيم تختار لاعب حتى تستلم دوره من يموت. إذا تحوّل '
                          'للطايفة، تاخذ دوره الأصلي. ما تفوز وإنت بعدك المتقمّص إلا بحالة العاشقين.',
                          'إنت المتقمّص بهالجولة.\\n\\nببداية الكيم تختار لاعب حتى تستلم دوره من يموت. إذا تحوّل '
                          'للطايفة، تاخذ دوره الأصلي. ما تفوز وإنت بعدك المتقمّص إلا بحالة العاشقين.',
                          'الحظ اختار إلك دور المتقمّص.\\n\\nببداية الكيم تختار لاعب حتى تستلم دوره من يموت. إذا تحوّل '
                          'للطايفة، تاخذ دوره الأصلي. ما تفوز وإنت بعدك المتقمّص إلا بحالة العاشقين.',
                          'هالمرة راح تلعب بدور المتقمّص.\\n\\nببداية الكيم تختار لاعب حتى تستلم دوره من يموت. إذا '
                          'تحوّل للطايفة، تاخذ دوره الأصلي. ما تفوز وإنت بعدك المتقمّص إلا بحالة العاشقين.',
                          'وصل دورك: المتقمّص.\\n\\nببداية الكيم تختار لاعب حتى تستلم دوره من يموت. إذا تحوّل للطايفة، '
                          'تاخذ دوره الأصلي. ما تفوز وإنت بعدك المتقمّص إلا بحالة العاشقين.'],
 'RoleInfoHunter': ['دورك هالكيم: الصيّاد.\\n\\nإذا مت، عندك فرصة تستخدم طلقة أخيرة على لاعب تختاره. وإذا الذيابة '
                    'هاجمتك، عدك احتمال تقتل واحد منهم. إذا زارك أحد، ممكن تقتله حسب الحالة.',
                    'إنت الصيّاد بهالجولة.\\n\\nإذا مت، عندك فرصة تستخدم طلقة أخيرة على لاعب تختاره. وإذا الذيابة '
                    'هاجمتك، عدك احتمال تقتل واحد منهم. إذا زارك أحد، ممكن تقتله حسب الحالة.',
                    'الحظ اختار إلك دور الصيّاد.\\n\\nإذا مت، عندك فرصة تستخدم طلقة أخيرة على لاعب تختاره. وإذا '
                    'الذيابة هاجمتك، عدك احتمال تقتل واحد منهم. إذا زارك أحد، ممكن تقتله حسب الحالة.',
                    'هالمرة راح تلعب بدور الصيّاد.\\n\\nإذا مت، عندك فرصة تستخدم طلقة أخيرة على لاعب تختاره. وإذا '
                    'الذيابة هاجمتك، عدك احتمال تقتل واحد منهم. إذا زارك أحد، ممكن تقتله حسب الحالة.',
                    'وصل دورك: الصيّاد.\\n\\nإذا مت، عندك فرصة تستخدم طلقة أخيرة على لاعب تختاره. وإذا الذيابة هاجمتك، '
                    'عدك احتمال تقتل واحد منهم. إذا زارك أحد، ممكن تقتله حسب الحالة.'],
 'RoleInfoSerialKiller': ['دورك هالكيم: السفّاح.\\n\\nإنت بفريق وحدك. كل ليلة تختار لاعب تقتله، وإذا هاجمتك الذيابة '
                          'تقتل واحد منهم وتنجو. هدفك تبقى الناجي الأخير، إلا بحالة العاشقين.',
                          'إنت السفّاح بهالجولة.\\n\\nإنت بفريق وحدك. كل ليلة تختار لاعب تقتله، وإذا هاجمتك الذيابة '
                          'تقتل واحد منهم وتنجو. هدفك تبقى الناجي الأخير، إلا بحالة العاشقين.',
                          'الحظ اختار إلك دور السفّاح.\\n\\nإنت بفريق وحدك. كل ليلة تختار لاعب تقتله، وإذا هاجمتك '
                          'الذيابة تقتل واحد منهم وتنجو. هدفك تبقى الناجي الأخير، إلا بحالة العاشقين.',
                          'هالمرة راح تلعب بدور السفّاح.\\n\\nإنت بفريق وحدك. كل ليلة تختار لاعب تقتله، وإذا هاجمتك '
                          'الذيابة تقتل واحد منهم وتنجو. هدفك تبقى الناجي الأخير، إلا بحالة العاشقين.',
                          'وصل دورك: السفّاح.\\n\\nإنت بفريق وحدك. كل ليلة تختار لاعب تقتله، وإذا هاجمتك الذيابة تقتل '
                          'واحد منهم وتنجو. هدفك تبقى الناجي الأخير، إلا بحالة العاشقين.'],
 'RoleInfoMayor': ['دورك هالكيم: المختار.\\n\\nتلعب ويا القرية. من تختار تكشف هويتك للكل، يصير صوتك بالإعدام ينحسب '
                   'بصوتين.',
                   'إنت المختار بهالجولة.\\n\\nتلعب ويا القرية. من تختار تكشف هويتك للكل، يصير صوتك بالإعدام ينحسب '
                   'بصوتين.',
                   'الحظ اختار إلك دور المختار.\\n\\nتلعب ويا القرية. من تختار تكشف هويتك للكل، يصير صوتك بالإعدام '
                   'ينحسب بصوتين.',
                   'هالمرة راح تلعب بدور المختار.\\n\\nتلعب ويا القرية. من تختار تكشف هويتك للكل، يصير صوتك بالإعدام '
                   'ينحسب بصوتين.',
                   'وصل دورك: المختار.\\n\\nتلعب ويا القرية. من تختار تكشف هويتك للكل، يصير صوتك بالإعدام ينحسب '
                   'بصوتين.'],
 'RoleInfoPrince': ['دورك هالكيم: الأمير.\\n\\nإذا حاولت القرية تعدمك أول مرة، تكشف هويتك وتنجو. قدرتك تشتغل مرة وحدة، '
                    'وإذا أعدموك مرة ثانية تموت.',
                    'إنت الأمير بهالجولة.\\n\\nإذا حاولت القرية تعدمك أول مرة، تكشف هويتك وتنجو. قدرتك تشتغل مرة وحدة، '
                    'وإذا أعدموك مرة ثانية تموت.',
                    'الحظ اختار إلك دور الأمير.\\n\\nإذا حاولت القرية تعدمك أول مرة، تكشف هويتك وتنجو. قدرتك تشتغل مرة '
                    'وحدة، وإذا أعدموك مرة ثانية تموت.',
                    'هالمرة راح تلعب بدور الأمير.\\n\\nإذا حاولت القرية تعدمك أول مرة، تكشف هويتك وتنجو. قدرتك تشتغل '
                    'مرة وحدة، وإذا أعدموك مرة ثانية تموت.',
                    'وصل دورك: الأمير.\\n\\nإذا حاولت القرية تعدمك أول مرة، تكشف هويتك وتنجو. قدرتك تشتغل مرة وحدة، '
                    'وإذا أعدموك مرة ثانية تموت.'],
 'RoleInfoClumsyGuy': ['دورك هالكيم: العفلگ.\\n\\nتلعب ويا القرية. من تصوّت، احتمال 50% صوتك يروح للاعب عشوائي بدل '
                       'اللي اخترته.',
                       'إنت العفلگ بهالجولة.\\n\\nتلعب ويا القرية. من تصوّت، احتمال 50% صوتك يروح للاعب عشوائي بدل '
                       'اللي اخترته.',
                       'الحظ اختار إلك دور العفلگ.\\n\\nتلعب ويا القرية. من تصوّت، احتمال 50% صوتك يروح للاعب عشوائي '
                       'بدل اللي اخترته.',
                       'هالمرة راح تلعب بدور العفلگ.\\n\\nتلعب ويا القرية. من تصوّت، احتمال 50% صوتك يروح للاعب عشوائي '
                       'بدل اللي اخترته.',
                       'وصل دورك: العفلگ.\\n\\nتلعب ويا القرية. من تصوّت، احتمال 50% صوتك يروح للاعب عشوائي بدل اللي '
                       'اخترته.'],
 'RoleInfoSorcerer': ['دورك هالكيم: الساحر.\\n\\nتفوز ويا الذيابة. كل ليلة تختار لاعب وتعرف إذا هو ذيب أو عرّاف، بس ما '
                      'تكشف بقية الأدوار بالتحديد.',
                      'إنت الساحر بهالجولة.\\n\\nتفوز ويا الذيابة. كل ليلة تختار لاعب وتعرف إذا هو ذيب أو عرّاف، بس ما '
                      'تكشف بقية الأدوار بالتحديد.',
                      'الحظ اختار إلك دور الساحر.\\n\\nتفوز ويا الذيابة. كل ليلة تختار لاعب وتعرف إذا هو ذيب أو عرّاف، '
                      'بس ما تكشف بقية الأدوار بالتحديد.',
                      'هالمرة راح تلعب بدور الساحر.\\n\\nتفوز ويا الذيابة. كل ليلة تختار لاعب وتعرف إذا هو ذيب أو '
                      'عرّاف، بس ما تكشف بقية الأدوار بالتحديد.',
                      'وصل دورك: الساحر.\\n\\nتفوز ويا الذيابة. كل ليلة تختار لاعب وتعرف إذا هو ذيب أو عرّاف، بس ما '
                      'تكشف بقية الأدوار بالتحديد.'],
 'RoleInfoBlacksmith': ['دورك هالكيم: الحدّاد.\\n\\nعندك فضة تكفي ليلة وحدة بالكيم. بالنهار تختار تنثرها، وإذا '
                        'استخدمتها تمنع هجوم الذيابة بالليل. باقي الوقت تلعب مثل القروي.',
                        'إنت الحدّاد بهالجولة.\\n\\nعندك فضة تكفي ليلة وحدة بالكيم. بالنهار تختار تنثرها، وإذا '
                        'استخدمتها تمنع هجوم الذيابة بالليل. باقي الوقت تلعب مثل القروي.',
                        'الحظ اختار إلك دور الحدّاد.\\n\\nعندك فضة تكفي ليلة وحدة بالكيم. بالنهار تختار تنثرها، وإذا '
                        'استخدمتها تمنع هجوم الذيابة بالليل. باقي الوقت تلعب مثل القروي.',
                        'هالمرة راح تلعب بدور الحدّاد.\\n\\nعندك فضة تكفي ليلة وحدة بالكيم. بالنهار تختار تنثرها، وإذا '
                        'استخدمتها تمنع هجوم الذيابة بالليل. باقي الوقت تلعب مثل القروي.',
                        'وصل دورك: الحدّاد.\\n\\nعندك فضة تكفي ليلة وحدة بالكيم. بالنهار تختار تنثرها، وإذا استخدمتها '
                        'تمنع هجوم الذيابة بالليل. باقي الوقت تلعب مثل القروي.'],
 'RoleInfoAlphaWolf': ['دورك هالكيم: زعيم الذيابة.\\n\\nتصيد ويا فريقك بالليل. احتمال 20% إنك تعدي ضحية القطيع وتتحول '
                       'لذيب بدل الموت، وهي تتحول الليلة التالية.',
                       'إنت زعيم الذيابة بهالجولة.\\n\\nتصيد ويا فريقك بالليل. احتمال 20% إنك تعدي ضحية القطيع وتتحول '
                       'لذيب بدل الموت، وهي تتحول الليلة التالية.',
                       'الحظ اختار إلك دور زعيم الذيابة.\\n\\nتصيد ويا فريقك بالليل. احتمال 20% إنك تعدي ضحية القطيع '
                       'وتتحول لذيب بدل الموت، وهي تتحول الليلة التالية.',
                       'هالمرة راح تلعب بدور زعيم الذيابة.\\n\\nتصيد ويا فريقك بالليل. احتمال 20% إنك تعدي ضحية القطيع '
                       'وتتحول لذيب بدل الموت، وهي تتحول الليلة التالية.',
                       'وصل دورك: زعيم الذيابة.\\n\\nتصيد ويا فريقك بالليل. احتمال 20% إنك تعدي ضحية القطيع وتتحول '
                       'لذيب بدل الموت، وهي تتحول الليلة التالية.'],
 'RoleInfoWolfCub': ['دورك هالكيم: جرو الذيب.\\n\\nتصيد ويا فريقك مثل الذيب. إذا مت، الذيابة تگدر تهاجم ضحيتين بالليلة '
                     'التالية.',
                     'إنت جرو الذيب بهالجولة.\\n\\nتصيد ويا فريقك مثل الذيب. إذا مت، الذيابة تگدر تهاجم ضحيتين بالليلة '
                     'التالية.',
                     'الحظ اختار إلك دور جرو الذيب.\\n\\nتصيد ويا فريقك مثل الذيب. إذا مت، الذيابة تگدر تهاجم ضحيتين '
                     'بالليلة التالية.',
                     'هالمرة راح تلعب بدور جرو الذيب.\\n\\nتصيد ويا فريقك مثل الذيب. إذا مت، الذيابة تگدر تهاجم ضحيتين '
                     'بالليلة التالية.',
                     'وصل دورك: جرو الذيب.\\n\\nتصيد ويا فريقك مثل الذيب. إذا مت، الذيابة تگدر تهاجم ضحيتين بالليلة '
                     'التالية.'],
 'RoleInfoWolfMan': ['دورك هالكيم: رجل الغاب.\\n\\nتلعب ويا القرية مثل القروي، بس العرّاف يشوفك ذيب رغم إنك مو من فريق '
                     'الذيابة.',
                     'إنت رجل الغاب بهالجولة.\\n\\nتلعب ويا القرية مثل القروي، بس العرّاف يشوفك ذيب رغم إنك مو من فريق '
                     'الذيابة.',
                     'الحظ اختار إلك دور رجل الغاب.\\n\\nتلعب ويا القرية مثل القروي، بس العرّاف يشوفك ذيب رغم إنك مو '
                     'من فريق الذيابة.',
                     'هالمرة راح تلعب بدور رجل الغاب.\\n\\nتلعب ويا القرية مثل القروي، بس العرّاف يشوفك ذيب رغم إنك مو '
                     'من فريق الذيابة.',
                     'وصل دورك: رجل الغاب.\\n\\nتلعب ويا القرية مثل القروي، بس العرّاف يشوفك ذيب رغم إنك مو من فريق '
                     'الذيابة.'],
 'RoleInfoLycan': ['دورك هالكيم: الذيب المتنكّر.\\n\\nتلعب ويا الذيابة، بس العرّاف يشوفك قروي. بالليل تصيد ويا فريقك.',
                   'إنت الذيب المتنكّر بهالجولة.\\n\\nتلعب ويا الذيابة، بس العرّاف يشوفك قروي. بالليل تصيد ويا فريقك.',
                   'الحظ اختار إلك دور الذيب المتنكّر.\\n\\nتلعب ويا الذيابة، بس العرّاف يشوفك قروي. بالليل تصيد ويا '
                   'فريقك.',
                   'هالمرة راح تلعب بدور الذيب المتنكّر.\\n\\nتلعب ويا الذيابة، بس العرّاف يشوفك قروي. بالليل تصيد ويا '
                   'فريقك.',
                   'وصل دورك: الذيب المتنكّر.\\n\\nتلعب ويا الذيابة، بس العرّاف يشوفك قروي. بالليل تصيد ويا فريقك.'],
 'RoleInfoOracle': ['دورك هالكيم: المخمّن.\\n\\nكل ليلة تختار لاعب. البوت يخبرك بدور مو دوره، من الأدوار اللي أصحابها '
                    'بعدهم عايشين. هاي معلومة استبعاد، مو كشف مباشر.',
                    'إنت المخمّن بهالجولة.\\n\\nكل ليلة تختار لاعب. البوت يخبرك بدور مو دوره، من الأدوار اللي أصحابها '
                    'بعدهم عايشين. هاي معلومة استبعاد، مو كشف مباشر.',
                    'الحظ اختار إلك دور المخمّن.\\n\\nكل ليلة تختار لاعب. البوت يخبرك بدور مو دوره، من الأدوار اللي '
                    'أصحابها بعدهم عايشين. هاي معلومة استبعاد، مو كشف مباشر.',
                    'هالمرة راح تلعب بدور المخمّن.\\n\\nكل ليلة تختار لاعب. البوت يخبرك بدور مو دوره، من الأدوار اللي '
                    'أصحابها بعدهم عايشين. هاي معلومة استبعاد، مو كشف مباشر.',
                    'وصل دورك: المخمّن.\\n\\nكل ليلة تختار لاعب. البوت يخبرك بدور مو دوره، من الأدوار اللي أصحابها '
                    'بعدهم عايشين. هاي معلومة استبعاد، مو كشف مباشر.'],
 'RoleInfoSandman': ['دورك هالكيم: المنوّم.\\n\\nمرة وحدة بالكيم تگدر تنوّم الكل وتوقف استعمال القدرات الليلية.',
                     'إنت المنوّم بهالجولة.\\n\\nمرة وحدة بالكيم تگدر تنوّم الكل وتوقف استعمال القدرات الليلية.',
                     'الحظ اختار إلك دور المنوّم.\\n\\nمرة وحدة بالكيم تگدر تنوّم الكل وتوقف استعمال القدرات الليلية.',
                     'هالمرة راح تلعب بدور المنوّم.\\n\\nمرة وحدة بالكيم تگدر تنوّم الكل وتوقف استعمال القدرات '
                     'الليلية.',
                     'وصل دورك: المنوّم.\\n\\nمرة وحدة بالكيم تگدر تنوّم الكل وتوقف استعمال القدرات الليلية.'],
 'RoleInfoPacifist': ['دورك هالكيم: المسالم.\\n\\nمرة وحدة بالكيم تگدر تستخدم قدرتك حتى تلغي الإعدام بهاليوم.',
                      'إنت المسالم بهالجولة.\\n\\nمرة وحدة بالكيم تگدر تستخدم قدرتك حتى تلغي الإعدام بهاليوم.',
                      'الحظ اختار إلك دور المسالم.\\n\\nمرة وحدة بالكيم تگدر تستخدم قدرتك حتى تلغي الإعدام بهاليوم.',
                      'هالمرة راح تلعب بدور المسالم.\\n\\nمرة وحدة بالكيم تگدر تستخدم قدرتك حتى تلغي الإعدام بهاليوم.',
                      'وصل دورك: المسالم.\\n\\nمرة وحدة بالكيم تگدر تستخدم قدرتك حتى تلغي الإعدام بهاليوم.'],
 'RoleInfoWiseElder': ['دورك هالكيم: الشيخ الحكيم.\\n\\nتنجو من أول هجوم للذيابة، بس الهجوم الثاني يقتلك. إذا الصياد '
                       'أو المسلّح قتلك بقدرته، يفقد قدرته ويصير قروي.',
                       'إنت الشيخ الحكيم بهالجولة.\\n\\nتنجو من أول هجوم للذيابة، بس الهجوم الثاني يقتلك. إذا الصياد '
                       'أو المسلّح قتلك بقدرته، يفقد قدرته ويصير قروي.',
                       'الحظ اختار إلك دور الشيخ الحكيم.\\n\\nتنجو من أول هجوم للذيابة، بس الهجوم الثاني يقتلك. إذا '
                       'الصياد أو المسلّح قتلك بقدرته، يفقد قدرته ويصير قروي.',
                       'هالمرة راح تلعب بدور الشيخ الحكيم.\\n\\nتنجو من أول هجوم للذيابة، بس الهجوم الثاني يقتلك. إذا '
                       'الصياد أو المسلّح قتلك بقدرته، يفقد قدرته ويصير قروي.',
                       'وصل دورك: الشيخ الحكيم.\\n\\nتنجو من أول هجوم للذيابة، بس الهجوم الثاني يقتلك. إذا الصياد أو '
                       'المسلّح قتلك بقدرته، يفقد قدرته ويصير قروي.'],
 'RoleInfoThief': ['دورك هالكيم: الحرامي.\\n\\nبالليلة الأولى تگدر تختار لاعب وتسرق دوره. إنت تاخذ دوره وهو يصير قروي.',
                   'إنت الحرامي بهالجولة.\\n\\nبالليلة الأولى تگدر تختار لاعب وتسرق دوره. إنت تاخذ دوره وهو يصير قروي.',
                   'الحظ اختار إلك دور الحرامي.\\n\\nبالليلة الأولى تگدر تختار لاعب وتسرق دوره. إنت تاخذ دوره وهو يصير '
                   'قروي.',
                   'هالمرة راح تلعب بدور الحرامي.\\n\\nبالليلة الأولى تگدر تختار لاعب وتسرق دوره. إنت تاخذ دوره وهو '
                   'يصير قروي.',
                   'وصل دورك: الحرامي.\\n\\nبالليلة الأولى تگدر تختار لاعب وتسرق دوره. إنت تاخذ دوره وهو يصير قروي.'],
 'RoleInfoThiefFull': ['دورك هالكيم: الحرامي.\\n\\nكل ليلة تختار لاعب تحاول تسرق دوره. عندك احتمال 50% تنجح. إذا نجحت، '
                       'هو يصير الحرامي الجديد وإنت تستلم دوره.',
                       'إنت الحرامي بهالجولة.\\n\\nكل ليلة تختار لاعب تحاول تسرق دوره. عندك احتمال 50% تنجح. إذا نجحت، '
                       'هو يصير الحرامي الجديد وإنت تستلم دوره.',
                       'الحظ اختار إلك دور الحرامي.\\n\\nكل ليلة تختار لاعب تحاول تسرق دوره. عندك احتمال 50% تنجح. إذا '
                       'نجحت، هو يصير الحرامي الجديد وإنت تستلم دوره.',
                       'هالمرة راح تلعب بدور الحرامي.\\n\\nكل ليلة تختار لاعب تحاول تسرق دوره. عندك احتمال 50% تنجح. '
                       'إذا نجحت، هو يصير الحرامي الجديد وإنت تستلم دوره.',
                       'وصل دورك: الحرامي.\\n\\nكل ليلة تختار لاعب تحاول تسرق دوره. عندك احتمال 50% تنجح. إذا نجحت، هو '
                       'يصير الحرامي الجديد وإنت تستلم دوره.'],
 'RoleInfoTroublemaker': ['دورك هالكيم: المشاكلچي.\\n\\nتگدر تستخدم قدرتك حتى تخلي القرية تعدم مرتين بنفس اليوم.',
                          'إنت المشاكلچي بهالجولة.\\n\\nتگدر تستخدم قدرتك حتى تخلي القرية تعدم مرتين بنفس اليوم.',
                          'الحظ اختار إلك دور المشاكلچي.\\n\\nتگدر تستخدم قدرتك حتى تخلي القرية تعدم مرتين بنفس اليوم.',
                          'هالمرة راح تلعب بدور المشاكلچي.\\n\\nتگدر تستخدم قدرتك حتى تخلي القرية تعدم مرتين بنفس '
                          'اليوم.',
                          'وصل دورك: المشاكلچي.\\n\\nتگدر تستخدم قدرتك حتى تخلي القرية تعدم مرتين بنفس اليوم.'],
 'RoleInfoChemist': ['دورك هالكيم: الكيميائي.\\n\\nكل ثاني ليلة تختار لاعب يتحدى وياك بجرعتين، وحدة مسممة والثانية '
                     'سليمة. هو ياخذ وحدة وإنت الثانية، واللي يشرب المسممة يموت.',
                     'إنت الكيميائي بهالجولة.\\n\\nكل ثاني ليلة تختار لاعب يتحدى وياك بجرعتين، وحدة مسممة والثانية '
                     'سليمة. هو ياخذ وحدة وإنت الثانية، واللي يشرب المسممة يموت.',
                     'الحظ اختار إلك دور الكيميائي.\\n\\nكل ثاني ليلة تختار لاعب يتحدى وياك بجرعتين، وحدة مسممة '
                     'والثانية سليمة. هو ياخذ وحدة وإنت الثانية، واللي يشرب المسممة يموت.',
                     'هالمرة راح تلعب بدور الكيميائي.\\n\\nكل ثاني ليلة تختار لاعب يتحدى وياك بجرعتين، وحدة مسممة '
                     'والثانية سليمة. هو ياخذ وحدة وإنت الثانية، واللي يشرب المسممة يموت.',
                     'وصل دورك: الكيميائي.\\n\\nكل ثاني ليلة تختار لاعب يتحدى وياك بجرعتين، وحدة مسممة والثانية سليمة. '
                     'هو ياخذ وحدة وإنت الثانية، واللي يشرب المسممة يموت.'],
 'RoleInfoSnowWolf': ['دورك هالكيم: الذيب الثلجي.\\n\\nبدل الصيد تختار لاعب غير الذيابة وتجمّده حتى تمنعه من قدرته '
                      'الليلية. ما تگدر تجمّد نفس اللاعب ليلتين ورا بعض.',
                      'إنت الذيب الثلجي بهالجولة.\\n\\nبدل الصيد تختار لاعب غير الذيابة وتجمّده حتى تمنعه من قدرته '
                      'الليلية. ما تگدر تجمّد نفس اللاعب ليلتين ورا بعض.',
                      'الحظ اختار إلك دور الذيب الثلجي.\\n\\nبدل الصيد تختار لاعب غير الذيابة وتجمّده حتى تمنعه من '
                      'قدرته الليلية. ما تگدر تجمّد نفس اللاعب ليلتين ورا بعض.',
                      'هالمرة راح تلعب بدور الذيب الثلجي.\\n\\nبدل الصيد تختار لاعب غير الذيابة وتجمّده حتى تمنعه من '
                      'قدرته الليلية. ما تگدر تجمّد نفس اللاعب ليلتين ورا بعض.',
                      'وصل دورك: الذيب الثلجي.\\n\\nبدل الصيد تختار لاعب غير الذيابة وتجمّده حتى تمنعه من قدرته '
                      'الليلية. ما تگدر تجمّد نفس اللاعب ليلتين ورا بعض.'],
 'RoleInfoGraveDigger': ['دورك هالكيم: حفّار الگبور.\\n\\nبالليل تحفر قبور للي ماتوا من آخر مرة حفرت. ممكن الزوار '
                         'يطيحون بالقبور المفتوحة. إذا ماكو قبور تحفرها تبقى بالبيت. وأنت بالخارج، السفّاح أو الذيابة '
                         'ممكن يصادفوك ويقتلوك.',
                         'إنت حفّار الگبور بهالجولة.\\n\\nبالليل تحفر قبور للي ماتوا من آخر مرة حفرت. ممكن الزوار '
                         'يطيحون بالقبور المفتوحة. إذا ماكو قبور تحفرها تبقى بالبيت. وأنت بالخارج، السفّاح أو الذيابة '
                         'ممكن يصادفوك ويقتلوك.',
                         'الحظ اختار إلك دور حفّار الگبور.\\n\\nبالليل تحفر قبور للي ماتوا من آخر مرة حفرت. ممكن '
                         'الزوار يطيحون بالقبور المفتوحة. إذا ماكو قبور تحفرها تبقى بالبيت. وأنت بالخارج، السفّاح أو '
                         'الذيابة ممكن يصادفوك ويقتلوك.',
                         'هالمرة راح تلعب بدور حفّار الگبور.\\n\\nبالليل تحفر قبور للي ماتوا من آخر مرة حفرت. ممكن '
                         'الزوار يطيحون بالقبور المفتوحة. إذا ماكو قبور تحفرها تبقى بالبيت. وأنت بالخارج، السفّاح أو '
                         'الذيابة ممكن يصادفوك ويقتلوك.',
                         'وصل دورك: حفّار الگبور.\\n\\nبالليل تحفر قبور للي ماتوا من آخر مرة حفرت. ممكن الزوار يطيحون '
                         'بالقبور المفتوحة. إذا ماكو قبور تحفرها تبقى بالبيت. وأنت بالخارج، السفّاح أو الذيابة ممكن '
                         'يصادفوك ويقتلوك.'],
 'RoleInfoArsonist': ['دورك هالكيم: الحرّاق.\\n\\nتلعب لحسابك. كل ليلة ترش بيت بالوقود، أو إذا رشّيت من قبل تگدر تشعل '
                      'كل البيوت المرشوشة وتقتل اللي داخلها حتى الزوار. هدفك تبقى الناجي الوحيد.',
                      'إنت الحرّاق بهالجولة.\\n\\nتلعب لحسابك. كل ليلة ترش بيت بالوقود، أو إذا رشّيت من قبل تگدر تشعل '
                      'كل البيوت المرشوشة وتقتل اللي داخلها حتى الزوار. هدفك تبقى الناجي الوحيد.',
                      'الحظ اختار إلك دور الحرّاق.\\n\\nتلعب لحسابك. كل ليلة ترش بيت بالوقود، أو إذا رشّيت من قبل تگدر '
                      'تشعل كل البيوت المرشوشة وتقتل اللي داخلها حتى الزوار. هدفك تبقى الناجي الوحيد.',
                      'هالمرة راح تلعب بدور الحرّاق.\\n\\nتلعب لحسابك. كل ليلة ترش بيت بالوقود، أو إذا رشّيت من قبل '
                      'تگدر تشعل كل البيوت المرشوشة وتقتل اللي داخلها حتى الزوار. هدفك تبقى الناجي الوحيد.',
                      'وصل دورك: الحرّاق.\\n\\nتلعب لحسابك. كل ليلة ترش بيت بالوقود، أو إذا رشّيت من قبل تگدر تشعل كل '
                      'البيوت المرشوشة وتقتل اللي داخلها حتى الزوار. هدفك تبقى الناجي الوحيد.'],
 'RoleInfoAugur': ['دورك هالكيم: المتنبّئ.\\n\\nكل صبح تراقب الطيور وتعرف دور مو موجود بالقرية. ما يطلعلك نفس الدور '
                   'مرتين.',
                   'إنت المتنبّئ بهالجولة.\\n\\nكل صبح تراقب الطيور وتعرف دور مو موجود بالقرية. ما يطلعلك نفس الدور '
                   'مرتين.',
                   'الحظ اختار إلك دور المتنبّئ.\\n\\nكل صبح تراقب الطيور وتعرف دور مو موجود بالقرية. ما يطلعلك نفس '
                   'الدور مرتين.',
                   'هالمرة راح تلعب بدور المتنبّئ.\\n\\nكل صبح تراقب الطيور وتعرف دور مو موجود بالقرية. ما يطلعلك نفس '
                   'الدور مرتين.',
                   'وصل دورك: المتنبّئ.\\n\\nكل صبح تراقب الطيور وتعرف دور مو موجود بالقرية. ما يطلعلك نفس الدور '
                   'مرتين.'],
 'RoleInfoChef': ['دورك هالكيم: الطبّاخ.\\n\\nكل يوم تختار بيت تنثر تمن عند بابه. قبل الغروب تعرف من الآثار إذا صاحبه '
                  'طلع وشكد شخص زاره.',
                  'إنت الطبّاخ بهالجولة.\\n\\nكل يوم تختار بيت تنثر تمن عند بابه. قبل الغروب تعرف من الآثار إذا صاحبه '
                  'طلع وشكد شخص زاره.',
                  'الحظ اختار إلك دور الطبّاخ.\\n\\nكل يوم تختار بيت تنثر تمن عند بابه. قبل الغروب تعرف من الآثار إذا '
                  'صاحبه طلع وشكد شخص زاره.',
                  'هالمرة راح تلعب بدور الطبّاخ.\\n\\nكل يوم تختار بيت تنثر تمن عند بابه. قبل الغروب تعرف من الآثار '
                  'إذا صاحبه طلع وشكد شخص زاره.',
                  'وصل دورك: الطبّاخ.\\n\\nكل يوم تختار بيت تنثر تمن عند بابه. قبل الغروب تعرف من الآثار إذا صاحبه طلع '
                  'وشكد شخص زاره.'],
 'RoleInfoBarkeep': ['دورك هالكيم: صاحب البار.\\n\\nتفتح البار كل ليلة. اللاعب اللي يزورك ثلاث ليالي يصير السكران '
                     'وتعرفون هويات بعض. احتمال زيارة كل لاعب هو 10 / (عدد اللاعبين + 5).',
                     'إنت صاحب البار بهالجولة.\\n\\nتفتح البار كل ليلة. اللاعب اللي يزورك ثلاث ليالي يصير السكران '
                     'وتعرفون هويات بعض. احتمال زيارة كل لاعب هو 10 / (عدد اللاعبين + 5).',
                     'الحظ اختار إلك دور صاحب البار.\\n\\nتفتح البار كل ليلة. اللاعب اللي يزورك ثلاث ليالي يصير '
                     'السكران وتعرفون هويات بعض. احتمال زيارة كل لاعب هو 10 / (عدد اللاعبين + 5).',
                     'هالمرة راح تلعب بدور صاحب البار.\\n\\nتفتح البار كل ليلة. اللاعب اللي يزورك ثلاث ليالي يصير '
                     'السكران وتعرفون هويات بعض. احتمال زيارة كل لاعب هو 10 / (عدد اللاعبين + 5).',
                     'وصل دورك: صاحب البار.\\n\\nتفتح البار كل ليلة. اللاعب اللي يزورك ثلاث ليالي يصير السكران وتعرفون '
                     'هويات بعض. احتمال زيارة كل لاعب هو 10 / (عدد اللاعبين + 5).'],
 'AboutVG': ['القروي — شرح الدور:\\nما عندك قدرة خاصة. بالنهار تناقش وتصوّت حتى تكشف الذيابة وتحمي القرية.',
             'شلون يلعب القروي؟\\nما عندك قدرة خاصة. بالنهار تناقش وتصوّت حتى تكشف الذيابة وتحمي القرية.',
             'قدرات القروي:\\nما عندك قدرة خاصة. بالنهار تناقش وتصوّت حتى تكشف الذيابة وتحمي القرية.',
             'دور القروي بالكيم:\\nما عندك قدرة خاصة. بالنهار تناقش وتصوّت حتى تكشف الذيابة وتحمي القرية.',
             'معلومات عن القروي:\\nما عندك قدرة خاصة. بالنهار تناقش وتصوّت حتى تكشف الذيابة وتحمي القرية.'],
 'AboutSeer': ['العرّاف — شرح الدور:\\nكل ليلة تختار لاعب وتعرف دوره الظاهر إلك. انتبه لمن تكشف هويتك، الذيابة ممكن '
               'تستهدفك.',
               'شلون يلعب العرّاف؟\\nكل ليلة تختار لاعب وتعرف دوره الظاهر إلك. انتبه لمن تكشف هويتك، الذيابة ممكن '
               'تستهدفك.',
               'قدرات العرّاف:\\nكل ليلة تختار لاعب وتعرف دوره الظاهر إلك. انتبه لمن تكشف هويتك، الذيابة ممكن تستهدفك.',
               'دور العرّاف بالكيم:\\nكل ليلة تختار لاعب وتعرف دوره الظاهر إلك. انتبه لمن تكشف هويتك، الذيابة ممكن '
               'تستهدفك.',
               'معلومات عن العرّاف:\\nكل ليلة تختار لاعب وتعرف دوره الظاهر إلك. انتبه لمن تكشف هويتك، الذيابة ممكن '
               'تستهدفك.'],
 'AboutWw': ['الذيب — شرح الدور:\\nالذيب يصيد ويا القطيع بالليل ويحاول يبعد الشبهات عنه بالنهار. إذا هاجم الملعون '
             'يتحول الملعون لذيب. وإذا أكل السكران، يتعطل الهجوم الجاي؛ إذا جانت أول ضحية من ضحيتين بسبب موت الجرو، '
             'يتعطل الهجوم الثاني بنفس الليلة.',
             'شلون يلعب الذيب؟\\nالذيب يصيد ويا القطيع بالليل ويحاول يبعد الشبهات عنه بالنهار. إذا هاجم الملعون يتحول '
             'الملعون لذيب. وإذا أكل السكران، يتعطل الهجوم الجاي؛ إذا جانت أول ضحية من ضحيتين بسبب موت الجرو، يتعطل '
             'الهجوم الثاني بنفس الليلة.',
             'قدرات الذيب:\\nالذيب يصيد ويا القطيع بالليل ويحاول يبعد الشبهات عنه بالنهار. إذا هاجم الملعون يتحول '
             'الملعون لذيب. وإذا أكل السكران، يتعطل الهجوم الجاي؛ إذا جانت أول ضحية من ضحيتين بسبب موت الجرو، يتعطل '
             'الهجوم الثاني بنفس الليلة.',
             'دور الذيب بالكيم:\\nالذيب يصيد ويا القطيع بالليل ويحاول يبعد الشبهات عنه بالنهار. إذا هاجم الملعون يتحول '
             'الملعون لذيب. وإذا أكل السكران، يتعطل الهجوم الجاي؛ إذا جانت أول ضحية من ضحيتين بسبب موت الجرو، يتعطل '
             'الهجوم الثاني بنفس الليلة.',
             'معلومات عن الذيب:\\nالذيب يصيد ويا القطيع بالليل ويحاول يبعد الشبهات عنه بالنهار. إذا هاجم الملعون يتحول '
             'الملعون لذيب. وإذا أكل السكران، يتعطل الهجوم الجاي؛ إذا جانت أول ضحية من ضحيتين بسبب موت الجرو، يتعطل '
             'الهجوم الثاني بنفس الليلة.'],
 'AboutHarlot': ['الزوارة — شرح الدور:\\nكل ليلة تختار لاعب تزوره. إذا رجعت سالم تعرف إنه مو ذيب. إذا زرت ذيب أو ضحية '
                 'الذيابة، تموت. إذا هاجموا بيتك وإنت بالزيارة، تنجو من هجوم بيتك.',
                 'شلون يلعب الزوارة؟\\nكل ليلة تختار لاعب تزوره. إذا رجعت سالم تعرف إنه مو ذيب. إذا زرت ذيب أو ضحية '
                 'الذيابة، تموت. إذا هاجموا بيتك وإنت بالزيارة، تنجو من هجوم بيتك.',
                 'قدرات الزوارة:\\nكل ليلة تختار لاعب تزوره. إذا رجعت سالم تعرف إنه مو ذيب. إذا زرت ذيب أو ضحية '
                 'الذيابة، تموت. إذا هاجموا بيتك وإنت بالزيارة، تنجو من هجوم بيتك.',
                 'دور الزوارة بالكيم:\\nكل ليلة تختار لاعب تزوره. إذا رجعت سالم تعرف إنه مو ذيب. إذا زرت ذيب أو ضحية '
                 'الذيابة، تموت. إذا هاجموا بيتك وإنت بالزيارة، تنجو من هجوم بيتك.',
                 'معلومات عن الزوارة:\\nكل ليلة تختار لاعب تزوره. إذا رجعت سالم تعرف إنه مو ذيب. إذا زرت ذيب أو ضحية '
                 'الذيابة، تموت. إذا هاجموا بيتك وإنت بالزيارة، تنجو من هجوم بيتك.'],
 'AboutDrunk': ['السكران — شرح الدور:\\nإنت ويا القرية وما عندك حركة خاصة. إذا الذيابة افترستك، تسكر من وراك وما تگدر '
                'تنفذ هجومها الجاي.',
                'شلون يلعب السكران؟\\nإنت ويا القرية وما عندك حركة خاصة. إذا الذيابة افترستك، تسكر من وراك وما تگدر '
                'تنفذ هجومها الجاي.',
                'قدرات السكران:\\nإنت ويا القرية وما عندك حركة خاصة. إذا الذيابة افترستك، تسكر من وراك وما تگدر تنفذ '
                'هجومها الجاي.',
                'دور السكران بالكيم:\\nإنت ويا القرية وما عندك حركة خاصة. إذا الذيابة افترستك، تسكر من وراك وما تگدر '
                'تنفذ هجومها الجاي.',
                'معلومات عن السكران:\\nإنت ويا القرية وما عندك حركة خاصة. إذا الذيابة افترستك، تسكر من وراك وما تگدر '
                'تنفذ هجومها الجاي.'],
 'AboutCursed': ['الملعون — شرح الدور:\\nتلعب ويا القرية مثل القروي. إذا الذيابة هاجمتك بدل ما تموت تتحول لذيب وتبدّل '
                 'فريقك.',
                 'شلون يلعب الملعون؟\\nتلعب ويا القرية مثل القروي. إذا الذيابة هاجمتك بدل ما تموت تتحول لذيب وتبدّل '
                 'فريقك.',
                 'قدرات الملعون:\\nتلعب ويا القرية مثل القروي. إذا الذيابة هاجمتك بدل ما تموت تتحول لذيب وتبدّل فريقك.',
                 'دور الملعون بالكيم:\\nتلعب ويا القرية مثل القروي. إذا الذيابة هاجمتك بدل ما تموت تتحول لذيب وتبدّل '
                 'فريقك.',
                 'معلومات عن الملعون:\\nتلعب ويا القرية مثل القروي. إذا الذيابة هاجمتك بدل ما تموت تتحول لذيب وتبدّل '
                 'فريقك.'],
 'AboutTraitor': ['الخاين — شرح الدور:\\nتلعب ويا القرية بالبداية. إذا ماتت كل الذيابة وإنت بعدك عايش، تتحول لذيب. '
                  'العرّاف ممكن يشوفك ذيب وممكن لا.',
                  'شلون يلعب الخاين؟\\nتلعب ويا القرية بالبداية. إذا ماتت كل الذيابة وإنت بعدك عايش، تتحول لذيب. '
                  'العرّاف ممكن يشوفك ذيب وممكن لا.',
                  'قدرات الخاين:\\nتلعب ويا القرية بالبداية. إذا ماتت كل الذيابة وإنت بعدك عايش، تتحول لذيب. العرّاف '
                  'ممكن يشوفك ذيب وممكن لا.',
                  'دور الخاين بالكيم:\\nتلعب ويا القرية بالبداية. إذا ماتت كل الذيابة وإنت بعدك عايش، تتحول لذيب. '
                  'العرّاف ممكن يشوفك ذيب وممكن لا.',
                  'معلومات عن الخاين:\\nتلعب ويا القرية بالبداية. إذا ماتت كل الذيابة وإنت بعدك عايش، تتحول لذيب. '
                  'العرّاف ممكن يشوفك ذيب وممكن لا.'],
 'AboutGA': ['الحارس — شرح الدور:\\nكل ليلة تختار لاعب تحميه من الهجوم. إذا اخترت تحرس ذيب، احتمال 50% يقتلك.',
             'شلون يلعب الحارس؟\\nكل ليلة تختار لاعب تحميه من الهجوم. إذا اخترت تحرس ذيب، احتمال 50% يقتلك.',
             'قدرات الحارس:\\nكل ليلة تختار لاعب تحميه من الهجوم. إذا اخترت تحرس ذيب، احتمال 50% يقتلك.',
             'دور الحارس بالكيم:\\nكل ليلة تختار لاعب تحميه من الهجوم. إذا اخترت تحرس ذيب، احتمال 50% يقتلك.',
             'معلومات عن الحارس:\\nكل ليلة تختار لاعب تحميه من الهجوم. إذا اخترت تحرس ذيب، احتمال 50% يقتلك.'],
 'AboutDetective': ['المحقّق — شرح الدور:\\nكل نهار تگدر تختار لاعب تحقق وياه وتكشف دوره. انتبه، احتمال 40% الذيابة '
                    'تعرف هويتك من التحقيق.',
                    'شلون يلعب المحقّق؟\\nكل نهار تگدر تختار لاعب تحقق وياه وتكشف دوره. انتبه، احتمال 40% الذيابة تعرف '
                    'هويتك من التحقيق.',
                    'قدرات المحقّق:\\nكل نهار تگدر تختار لاعب تحقق وياه وتكشف دوره. انتبه، احتمال 40% الذيابة تعرف '
                    'هويتك من التحقيق.',
                    'دور المحقّق بالكيم:\\nكل نهار تگدر تختار لاعب تحقق وياه وتكشف دوره. انتبه، احتمال 40% الذيابة '
                    'تعرف هويتك من التحقيق.',
                    'معلومات عن المحقّق:\\nكل نهار تگدر تختار لاعب تحقق وياه وتكشف دوره. انتبه، احتمال 40% الذيابة '
                    'تعرف هويتك من التحقيق.'],
 'AboutGunner': ['المسلّح — شرح الدور:\\nعندك طلقتين بالكيم تستخدمهن بالنهار. من تطخ، القرية تعرف إنك المسلّح ومو ذيب. '
                 'اختار أهدافك بحذر.',
                 'شلون يلعب المسلّح؟\\nعندك طلقتين بالكيم تستخدمهن بالنهار. من تطخ، القرية تعرف إنك المسلّح ومو ذيب. '
                 'اختار أهدافك بحذر.',
                 'قدرات المسلّح:\\nعندك طلقتين بالكيم تستخدمهن بالنهار. من تطخ، القرية تعرف إنك المسلّح ومو ذيب. اختار '
                 'أهدافك بحذر.',
                 'دور المسلّح بالكيم:\\nعندك طلقتين بالكيم تستخدمهن بالنهار. من تطخ، القرية تعرف إنك المسلّح ومو ذيب. '
                 'اختار أهدافك بحذر.',
                 'معلومات عن المسلّح:\\nعندك طلقتين بالكيم تستخدمهن بالنهار. من تطخ، القرية تعرف إنك المسلّح ومو ذيب. '
                 'اختار أهدافك بحذر.'],
 'AboutTanner': ['الدبّاغ — شرح الدور:\\nهدفك تخلي القرية تصوّت عليك وتعدمك. إذا انعدمت، تفوز والبقية يخسرون.',
                 'شلون يلعب الدبّاغ؟\\nهدفك تخلي القرية تصوّت عليك وتعدمك. إذا انعدمت، تفوز والبقية يخسرون.',
                 'قدرات الدبّاغ:\\nهدفك تخلي القرية تصوّت عليك وتعدمك. إذا انعدمت، تفوز والبقية يخسرون.',
                 'دور الدبّاغ بالكيم:\\nهدفك تخلي القرية تصوّت عليك وتعدمك. إذا انعدمت، تفوز والبقية يخسرون.',
                 'معلومات عن الدبّاغ:\\nهدفك تخلي القرية تصوّت عليك وتعدمك. إذا انعدمت، تفوز والبقية يخسرون.'],
 'AboutCult': ['عضو الطايفة — شرح الدور:\\nكل ليلة تختار لاعب تحاول تضمه للطايفة ويا جماعتك. هدفكم يصير كل اللاعبين '
               'الباقين من الطايفة.',
               'شلون يلعب عضو الطايفة؟\\nكل ليلة تختار لاعب تحاول تضمه للطايفة ويا جماعتك. هدفكم يصير كل اللاعبين '
               'الباقين من الطايفة.',
               'قدرات عضو الطايفة:\\nكل ليلة تختار لاعب تحاول تضمه للطايفة ويا جماعتك. هدفكم يصير كل اللاعبين الباقين '
               'من الطايفة.',
               'دور عضو الطايفة بالكيم:\\nكل ليلة تختار لاعب تحاول تضمه للطايفة ويا جماعتك. هدفكم يصير كل اللاعبين '
               'الباقين من الطايفة.',
               'معلومات عن عضو الطايفة:\\nكل ليلة تختار لاعب تحاول تضمه للطايفة ويا جماعتك. هدفكم يصير كل اللاعبين '
               'الباقين من الطايفة.'],
 'AboutCH': ['صيّاد الطايفة — شرح الدور:\\nكل ليلة تختار لاعب تتحرى عنه. إذا طلع عضو بالطايفة، تقتله. إذا الطايفة '
             'حاولت تحولك، أحدث عضو عندهم يموت.',
             'شلون يلعب صيّاد الطايفة؟\\nكل ليلة تختار لاعب تتحرى عنه. إذا طلع عضو بالطايفة، تقتله. إذا الطايفة حاولت '
             'تحولك، أحدث عضو عندهم يموت.',
             'قدرات صيّاد الطايفة:\\nكل ليلة تختار لاعب تتحرى عنه. إذا طلع عضو بالطايفة، تقتله. إذا الطايفة حاولت '
             'تحولك، أحدث عضو عندهم يموت.',
             'دور صيّاد الطايفة بالكيم:\\nكل ليلة تختار لاعب تتحرى عنه. إذا طلع عضو بالطايفة، تقتله. إذا الطايفة حاولت '
             'تحولك، أحدث عضو عندهم يموت.',
             'معلومات عن صيّاد الطايفة:\\nكل ليلة تختار لاعب تتحرى عنه. إذا طلع عضو بالطايفة، تقتله. إذا الطايفة حاولت '
             'تحولك، أحدث عضو عندهم يموت.'],
 'AboutWC': ['الولد المتوحّش — شرح الدور:\\nببداية الكيم تختار لاعب يكون قدوتك. إذا مات وإنت عايش، تتحول لذيب.',
             'شلون يلعب الولد المتوحّش؟\\nببداية الكيم تختار لاعب يكون قدوتك. إذا مات وإنت عايش، تتحول لذيب.',
             'قدرات الولد المتوحّش:\\nببداية الكيم تختار لاعب يكون قدوتك. إذا مات وإنت عايش، تتحول لذيب.',
             'دور الولد المتوحّش بالكيم:\\nببداية الكيم تختار لاعب يكون قدوتك. إذا مات وإنت عايش، تتحول لذيب.',
             'معلومات عن الولد المتوحّش:\\nببداية الكيم تختار لاعب يكون قدوتك. إذا مات وإنت عايش، تتحول لذيب.'],
 'AboutAppS': ['تلميذ العرّاف — شرح الدور:\\nبالبداية تلعب مثل القروي. إذا مات العرّاف الحقيقي وإنت عايش، تستلم قدرته '
               'وتصير العرّاف الجديد.',
               'شلون يلعب تلميذ العرّاف؟\\nبالبداية تلعب مثل القروي. إذا مات العرّاف الحقيقي وإنت عايش، تستلم قدرته '
               'وتصير العرّاف الجديد.',
               'قدرات تلميذ العرّاف:\\nبالبداية تلعب مثل القروي. إذا مات العرّاف الحقيقي وإنت عايش، تستلم قدرته وتصير '
               'العرّاف الجديد.',
               'دور تلميذ العرّاف بالكيم:\\nبالبداية تلعب مثل القروي. إذا مات العرّاف الحقيقي وإنت عايش، تستلم قدرته '
               'وتصير العرّاف الجديد.',
               'معلومات عن تلميذ العرّاف:\\nبالبداية تلعب مثل القروي. إذا مات العرّاف الحقيقي وإنت عايش، تستلم قدرته '
               'وتصير العرّاف الجديد.'],
 'AboutBH': ['مراقب العرّاف — شرح الدور:\\nالبوت يعرفك على العرّاف الحقيقي، مو الخبل. غير هذا تلعب ويا القرية.',
             'شلون يلعب مراقب العرّاف؟\\nالبوت يعرفك على العرّاف الحقيقي، مو الخبل. غير هذا تلعب ويا القرية.',
             'قدرات مراقب العرّاف:\\nالبوت يعرفك على العرّاف الحقيقي، مو الخبل. غير هذا تلعب ويا القرية.',
             'دور مراقب العرّاف بالكيم:\\nالبوت يعرفك على العرّاف الحقيقي، مو الخبل. غير هذا تلعب ويا القرية.',
             'معلومات عن مراقب العرّاف:\\nالبوت يعرفك على العرّاف الحقيقي، مو الخبل. غير هذا تلعب ويا القرية.'],
 'AboutMason': ['البنّاء — شرح الدور:\\nتعرف بقية البنّائين إذا موجودين، وهم يعرفوك. غير هذا تلعب مثل القروي.',
                'شلون يلعب البنّاء؟\\nتعرف بقية البنّائين إذا موجودين، وهم يعرفوك. غير هذا تلعب مثل القروي.',
                'قدرات البنّاء:\\nتعرف بقية البنّائين إذا موجودين، وهم يعرفوك. غير هذا تلعب مثل القروي.',
                'دور البنّاء بالكيم:\\nتعرف بقية البنّائين إذا موجودين، وهم يعرفوك. غير هذا تلعب مثل القروي.',
                'معلومات عن البنّاء:\\nتعرف بقية البنّائين إذا موجودين، وهم يعرفوك. غير هذا تلعب مثل القروي.'],
 'AboutDG': ['المتقمّص — شرح الدور:\\nالمتقمّص يختار لاعب ببداية الكيم، ومن يموت يستلم دوره. إذا اللاعب تحول للطايفة '
             'ياخذ دوره الأصلي. إذا استلم دور الولد المتوحّش، يتحول لذيب إذا قدوته ماتت، وإلا يرث قدوته. الطايفة ما '
             'تگدر تحوله وهو بعده المتقمّص؛ بعد التحول تنطبق قواعد دوره الجديد. ما يفوز بدون تحول إلا بحالة العاشقين.',
             'شلون يلعب المتقمّص؟\\nالمتقمّص يختار لاعب ببداية الكيم، ومن يموت يستلم دوره. إذا اللاعب تحول للطايفة '
             'ياخذ دوره الأصلي. إذا استلم دور الولد المتوحّش، يتحول لذيب إذا قدوته ماتت، وإلا يرث قدوته. الطايفة ما '
             'تگدر تحوله وهو بعده المتقمّص؛ بعد التحول تنطبق قواعد دوره الجديد. ما يفوز بدون تحول إلا بحالة العاشقين.',
             'قدرات المتقمّص:\\nالمتقمّص يختار لاعب ببداية الكيم، ومن يموت يستلم دوره. إذا اللاعب تحول للطايفة ياخذ '
             'دوره الأصلي. إذا استلم دور الولد المتوحّش، يتحول لذيب إذا قدوته ماتت، وإلا يرث قدوته. الطايفة ما تگدر '
             'تحوله وهو بعده المتقمّص؛ بعد التحول تنطبق قواعد دوره الجديد. ما يفوز بدون تحول إلا بحالة العاشقين.',
             'دور المتقمّص بالكيم:\\nالمتقمّص يختار لاعب ببداية الكيم، ومن يموت يستلم دوره. إذا اللاعب تحول للطايفة '
             'ياخذ دوره الأصلي. إذا استلم دور الولد المتوحّش، يتحول لذيب إذا قدوته ماتت، وإلا يرث قدوته. الطايفة ما '
             'تگدر تحوله وهو بعده المتقمّص؛ بعد التحول تنطبق قواعد دوره الجديد. ما يفوز بدون تحول إلا بحالة العاشقين.',
             'معلومات عن المتقمّص:\\nالمتقمّص يختار لاعب ببداية الكيم، ومن يموت يستلم دوره. إذا اللاعب تحول للطايفة '
             'ياخذ دوره الأصلي. إذا استلم دور الولد المتوحّش، يتحول لذيب إذا قدوته ماتت، وإلا يرث قدوته. الطايفة ما '
             'تگدر تحوله وهو بعده المتقمّص؛ بعد التحول تنطبق قواعد دوره الجديد. ما يفوز بدون تحول إلا بحالة العاشقين.'],
 'AboutCupid': ['الخطّابة — شرح الدور:\\nالخطّابة تختار لاعبين ببداية الكيم وتربط مصيرهم. يعرفون بعض بس مو أدوار بعض. '
                'من يموت واحد يموت الثاني. إذا ظلوا آخر لاعبين يفوزون سوا مهما كانت فرقهم، وإذا فاز فريق واحد منهم '
                'يفوز الثاني وياه.',
                'شلون يلعب الخطّابة؟\\nالخطّابة تختار لاعبين ببداية الكيم وتربط مصيرهم. يعرفون بعض بس مو أدوار بعض. من '
                'يموت واحد يموت الثاني. إذا ظلوا آخر لاعبين يفوزون سوا مهما كانت فرقهم، وإذا فاز فريق واحد منهم يفوز '
                'الثاني وياه.',
                'قدرات الخطّابة:\\nالخطّابة تختار لاعبين ببداية الكيم وتربط مصيرهم. يعرفون بعض بس مو أدوار بعض. من '
                'يموت واحد يموت الثاني. إذا ظلوا آخر لاعبين يفوزون سوا مهما كانت فرقهم، وإذا فاز فريق واحد منهم يفوز '
                'الثاني وياه.',
                'دور الخطّابة بالكيم:\\nالخطّابة تختار لاعبين ببداية الكيم وتربط مصيرهم. يعرفون بعض بس مو أدوار بعض. '
                'من يموت واحد يموت الثاني. إذا ظلوا آخر لاعبين يفوزون سوا مهما كانت فرقهم، وإذا فاز فريق واحد منهم '
                'يفوز الثاني وياه.',
                'معلومات عن الخطّابة:\\nالخطّابة تختار لاعبين ببداية الكيم وتربط مصيرهم. يعرفون بعض بس مو أدوار بعض. '
                'من يموت واحد يموت الثاني. إذا ظلوا آخر لاعبين يفوزون سوا مهما كانت فرقهم، وإذا فاز فريق واحد منهم '
                'يفوز الثاني وياه.'],
 'AboutHunter': ['الصيّاد — شرح الدور:\\nالصيّاد عنده فرصة يطلق طلقة أخيرة إذا مات، وممكن يقتل أحد زواره. إذا هاجمته '
                 'الذيابة، احتمال قتل ذيب واحد يبدأ من 30% ويزيد 20% لكل ذيب إضافي. إذا جان ذيب واحد ممكن ينجو، وإذا '
                 'أكثر يگدر يقتل واحد بس البقية ممكن تقتله. الطايفة عدها احتمال 50% تفشل بتحويله، وإذا فشلت عدّه '
                 'احتمال 50% يقتل أحدهم.',
                 'شلون يلعب الصيّاد؟\\nالصيّاد عنده فرصة يطلق طلقة أخيرة إذا مات، وممكن يقتل أحد زواره. إذا هاجمته '
                 'الذيابة، احتمال قتل ذيب واحد يبدأ من 30% ويزيد 20% لكل ذيب إضافي. إذا جان ذيب واحد ممكن ينجو، وإذا '
                 'أكثر يگدر يقتل واحد بس البقية ممكن تقتله. الطايفة عدها احتمال 50% تفشل بتحويله، وإذا فشلت عدّه '
                 'احتمال 50% يقتل أحدهم.',
                 'قدرات الصيّاد:\\nالصيّاد عنده فرصة يطلق طلقة أخيرة إذا مات، وممكن يقتل أحد زواره. إذا هاجمته '
                 'الذيابة، احتمال قتل ذيب واحد يبدأ من 30% ويزيد 20% لكل ذيب إضافي. إذا جان ذيب واحد ممكن ينجو، وإذا '
                 'أكثر يگدر يقتل واحد بس البقية ممكن تقتله. الطايفة عدها احتمال 50% تفشل بتحويله، وإذا فشلت عدّه '
                 'احتمال 50% يقتل أحدهم.',
                 'دور الصيّاد بالكيم:\\nالصيّاد عنده فرصة يطلق طلقة أخيرة إذا مات، وممكن يقتل أحد زواره. إذا هاجمته '
                 'الذيابة، احتمال قتل ذيب واحد يبدأ من 30% ويزيد 20% لكل ذيب إضافي. إذا جان ذيب واحد ممكن ينجو، وإذا '
                 'أكثر يگدر يقتل واحد بس البقية ممكن تقتله. الطايفة عدها احتمال 50% تفشل بتحويله، وإذا فشلت عدّه '
                 'احتمال 50% يقتل أحدهم.',
                 'معلومات عن الصيّاد:\\nالصيّاد عنده فرصة يطلق طلقة أخيرة إذا مات، وممكن يقتل أحد زواره. إذا هاجمته '
                 'الذيابة، احتمال قتل ذيب واحد يبدأ من 30% ويزيد 20% لكل ذيب إضافي. إذا جان ذيب واحد ممكن ينجو، وإذا '
                 'أكثر يگدر يقتل واحد بس البقية ممكن تقتله. الطايفة عدها احتمال 50% تفشل بتحويله، وإذا فشلت عدّه '
                 'احتمال 50% يقتل أحدهم.'],
 'AboutSK': ['السفّاح — شرح الدور:\\nإنت بفريق وحدك. كل ليلة تختار لاعب تقتله، وإذا هاجمتك الذيابة تقتل واحد منهم '
             'وتنجو. هدفك تبقى الناجي الأخير، إلا بحالة العاشقين.',
             'شلون يلعب السفّاح؟\\nإنت بفريق وحدك. كل ليلة تختار لاعب تقتله، وإذا هاجمتك الذيابة تقتل واحد منهم وتنجو. '
             'هدفك تبقى الناجي الأخير، إلا بحالة العاشقين.',
             'قدرات السفّاح:\\nإنت بفريق وحدك. كل ليلة تختار لاعب تقتله، وإذا هاجمتك الذيابة تقتل واحد منهم وتنجو. '
             'هدفك تبقى الناجي الأخير، إلا بحالة العاشقين.',
             'دور السفّاح بالكيم:\\nإنت بفريق وحدك. كل ليلة تختار لاعب تقتله، وإذا هاجمتك الذيابة تقتل واحد منهم '
             'وتنجو. هدفك تبقى الناجي الأخير، إلا بحالة العاشقين.',
             'معلومات عن السفّاح:\\nإنت بفريق وحدك. كل ليلة تختار لاعب تقتله، وإذا هاجمتك الذيابة تقتل واحد منهم '
             'وتنجو. هدفك تبقى الناجي الأخير، إلا بحالة العاشقين.'],
 'AboutMayor': ['المختار — شرح الدور:\\nتلعب ويا القرية. من تختار تكشف هويتك للكل، يصير صوتك بالإعدام ينحسب بصوتين.',
                'شلون يلعب المختار؟\\nتلعب ويا القرية. من تختار تكشف هويتك للكل، يصير صوتك بالإعدام ينحسب بصوتين.',
                'قدرات المختار:\\nتلعب ويا القرية. من تختار تكشف هويتك للكل، يصير صوتك بالإعدام ينحسب بصوتين.',
                'دور المختار بالكيم:\\nتلعب ويا القرية. من تختار تكشف هويتك للكل، يصير صوتك بالإعدام ينحسب بصوتين.',
                'معلومات عن المختار:\\nتلعب ويا القرية. من تختار تكشف هويتك للكل، يصير صوتك بالإعدام ينحسب بصوتين.'],
 'AboutPrince': ['الأمير — شرح الدور:\\nإذا حاولت القرية تعدمك أول مرة، تكشف هويتك وتنجو. قدرتك تشتغل مرة وحدة، وإذا '
                 'أعدموك مرة ثانية تموت.',
                 'شلون يلعب الأمير؟\\nإذا حاولت القرية تعدمك أول مرة، تكشف هويتك وتنجو. قدرتك تشتغل مرة وحدة، وإذا '
                 'أعدموك مرة ثانية تموت.',
                 'قدرات الأمير:\\nإذا حاولت القرية تعدمك أول مرة، تكشف هويتك وتنجو. قدرتك تشتغل مرة وحدة، وإذا أعدموك '
                 'مرة ثانية تموت.',
                 'دور الأمير بالكيم:\\nإذا حاولت القرية تعدمك أول مرة، تكشف هويتك وتنجو. قدرتك تشتغل مرة وحدة، وإذا '
                 'أعدموك مرة ثانية تموت.',
                 'معلومات عن الأمير:\\nإذا حاولت القرية تعدمك أول مرة، تكشف هويتك وتنجو. قدرتك تشتغل مرة وحدة، وإذا '
                 'أعدموك مرة ثانية تموت.'],
 'AboutSorcerer': ['الساحر — شرح الدور:\\nتفوز ويا الذيابة. كل ليلة تختار لاعب وتعرف إذا هو ذيب أو عرّاف، بس ما تكشف '
                   'بقية الأدوار بالتحديد.',
                   'شلون يلعب الساحر؟\\nتفوز ويا الذيابة. كل ليلة تختار لاعب وتعرف إذا هو ذيب أو عرّاف، بس ما تكشف '
                   'بقية الأدوار بالتحديد.',
                   'قدرات الساحر:\\nتفوز ويا الذيابة. كل ليلة تختار لاعب وتعرف إذا هو ذيب أو عرّاف، بس ما تكشف بقية '
                   'الأدوار بالتحديد.',
                   'دور الساحر بالكيم:\\nتفوز ويا الذيابة. كل ليلة تختار لاعب وتعرف إذا هو ذيب أو عرّاف، بس ما تكشف '
                   'بقية الأدوار بالتحديد.',
                   'معلومات عن الساحر:\\nتفوز ويا الذيابة. كل ليلة تختار لاعب وتعرف إذا هو ذيب أو عرّاف، بس ما تكشف '
                   'بقية الأدوار بالتحديد.'],
 'AboutClumsy': ['العفلگ — شرح الدور:\\nتلعب ويا القرية. من تصوّت، احتمال 50% صوتك يروح للاعب عشوائي بدل اللي اخترته.',
                 'شلون يلعب العفلگ؟\\nتلعب ويا القرية. من تصوّت، احتمال 50% صوتك يروح للاعب عشوائي بدل اللي اخترته.',
                 'قدرات العفلگ:\\nتلعب ويا القرية. من تصوّت، احتمال 50% صوتك يروح للاعب عشوائي بدل اللي اخترته.',
                 'دور العفلگ بالكيم:\\nتلعب ويا القرية. من تصوّت، احتمال 50% صوتك يروح للاعب عشوائي بدل اللي اخترته.',
                 'معلومات عن العفلگ:\\nتلعب ويا القرية. من تصوّت، احتمال 50% صوتك يروح للاعب عشوائي بدل اللي اخترته.'],
 'AboutBlacksmith': ['الحدّاد — شرح الدور:\\nعندك فضة تكفي ليلة وحدة بالكيم. بالنهار تختار تنثرها، وإذا استخدمتها تمنع '
                     'هجوم الذيابة بالليل. باقي الوقت تلعب مثل القروي.',
                     'شلون يلعب الحدّاد؟\\nعندك فضة تكفي ليلة وحدة بالكيم. بالنهار تختار تنثرها، وإذا استخدمتها تمنع '
                     'هجوم الذيابة بالليل. باقي الوقت تلعب مثل القروي.',
                     'قدرات الحدّاد:\\nعندك فضة تكفي ليلة وحدة بالكيم. بالنهار تختار تنثرها، وإذا استخدمتها تمنع هجوم '
                     'الذيابة بالليل. باقي الوقت تلعب مثل القروي.',
                     'دور الحدّاد بالكيم:\\nعندك فضة تكفي ليلة وحدة بالكيم. بالنهار تختار تنثرها، وإذا استخدمتها تمنع '
                     'هجوم الذيابة بالليل. باقي الوقت تلعب مثل القروي.',
                     'معلومات عن الحدّاد:\\nعندك فضة تكفي ليلة وحدة بالكيم. بالنهار تختار تنثرها، وإذا استخدمتها تمنع '
                     'هجوم الذيابة بالليل. باقي الوقت تلعب مثل القروي.'],
 'AboutAlphaWolf': ['زعيم الذيابة — شرح الدور:\\nتصيد ويا فريقك بالليل. احتمال 20% إنك تعدي ضحية القطيع وتتحول لذيب '
                    'بدل الموت، وهي تتحول الليلة التالية.',
                    'شلون يلعب زعيم الذيابة؟\\nتصيد ويا فريقك بالليل. احتمال 20% إنك تعدي ضحية القطيع وتتحول لذيب بدل '
                    'الموت، وهي تتحول الليلة التالية.',
                    'قدرات زعيم الذيابة:\\nتصيد ويا فريقك بالليل. احتمال 20% إنك تعدي ضحية القطيع وتتحول لذيب بدل '
                    'الموت، وهي تتحول الليلة التالية.',
                    'دور زعيم الذيابة بالكيم:\\nتصيد ويا فريقك بالليل. احتمال 20% إنك تعدي ضحية القطيع وتتحول لذيب بدل '
                    'الموت، وهي تتحول الليلة التالية.',
                    'معلومات عن زعيم الذيابة:\\nتصيد ويا فريقك بالليل. احتمال 20% إنك تعدي ضحية القطيع وتتحول لذيب بدل '
                    'الموت، وهي تتحول الليلة التالية.'],
 'AboutWolfCub': ['جرو الذيب — شرح الدور:\\nتصيد ويا فريقك مثل الذيب. إذا مت، الذيابة تگدر تهاجم ضحيتين بالليلة '
                  'التالية.',
                  'شلون يلعب جرو الذيب؟\\nتصيد ويا فريقك مثل الذيب. إذا مت، الذيابة تگدر تهاجم ضحيتين بالليلة التالية.',
                  'قدرات جرو الذيب:\\nتصيد ويا فريقك مثل الذيب. إذا مت، الذيابة تگدر تهاجم ضحيتين بالليلة التالية.',
                  'دور جرو الذيب بالكيم:\\nتصيد ويا فريقك مثل الذيب. إذا مت، الذيابة تگدر تهاجم ضحيتين بالليلة '
                  'التالية.',
                  'معلومات عن جرو الذيب:\\nتصيد ويا فريقك مثل الذيب. إذا مت، الذيابة تگدر تهاجم ضحيتين بالليلة '
                  'التالية.'],
 'AboutWolfMan': ['رجل الغاب — شرح الدور:\\nتلعب ويا القرية مثل القروي، بس العرّاف يشوفك ذيب رغم إنك مو من فريق '
                  'الذيابة.',
                  'شلون يلعب رجل الغاب؟\\nتلعب ويا القرية مثل القروي، بس العرّاف يشوفك ذيب رغم إنك مو من فريق الذيابة.',
                  'قدرات رجل الغاب:\\nتلعب ويا القرية مثل القروي، بس العرّاف يشوفك ذيب رغم إنك مو من فريق الذيابة.',
                  'دور رجل الغاب بالكيم:\\nتلعب ويا القرية مثل القروي، بس العرّاف يشوفك ذيب رغم إنك مو من فريق '
                  'الذيابة.',
                  'معلومات عن رجل الغاب:\\nتلعب ويا القرية مثل القروي، بس العرّاف يشوفك ذيب رغم إنك مو من فريق '
                  'الذيابة.'],
 'AboutLycan': ['الذيب المتنكّر — شرح الدور:\\nتلعب ويا الذيابة، بس العرّاف يشوفك قروي. بالليل تصيد ويا فريقك.',
                'شلون يلعب الذيب المتنكّر؟\\nتلعب ويا الذيابة، بس العرّاف يشوفك قروي. بالليل تصيد ويا فريقك.',
                'قدرات الذيب المتنكّر:\\nتلعب ويا الذيابة، بس العرّاف يشوفك قروي. بالليل تصيد ويا فريقك.',
                'دور الذيب المتنكّر بالكيم:\\nتلعب ويا الذيابة، بس العرّاف يشوفك قروي. بالليل تصيد ويا فريقك.',
                'معلومات عن الذيب المتنكّر:\\nتلعب ويا الذيابة، بس العرّاف يشوفك قروي. بالليل تصيد ويا فريقك.'],
 'AboutOracle': ['المخمّن — شرح الدور:\\nكل ليلة تختار لاعب. البوت يخبرك بدور مو دوره، من الأدوار اللي أصحابها بعدهم '
                 'عايشين. هاي معلومة استبعاد، مو كشف مباشر.',
                 'شلون يلعب المخمّن؟\\nكل ليلة تختار لاعب. البوت يخبرك بدور مو دوره، من الأدوار اللي أصحابها بعدهم '
                 'عايشين. هاي معلومة استبعاد، مو كشف مباشر.',
                 'قدرات المخمّن:\\nكل ليلة تختار لاعب. البوت يخبرك بدور مو دوره، من الأدوار اللي أصحابها بعدهم عايشين. '
                 'هاي معلومة استبعاد، مو كشف مباشر.',
                 'دور المخمّن بالكيم:\\nكل ليلة تختار لاعب. البوت يخبرك بدور مو دوره، من الأدوار اللي أصحابها بعدهم '
                 'عايشين. هاي معلومة استبعاد، مو كشف مباشر.',
                 'معلومات عن المخمّن:\\nكل ليلة تختار لاعب. البوت يخبرك بدور مو دوره، من الأدوار اللي أصحابها بعدهم '
                 'عايشين. هاي معلومة استبعاد، مو كشف مباشر.'],
 'AboutSandman': ['المنوّم — شرح الدور:\\nمرة وحدة بالكيم تگدر تنوّم الكل وتوقف استعمال القدرات الليلية.',
                  'شلون يلعب المنوّم؟\\nمرة وحدة بالكيم تگدر تنوّم الكل وتوقف استعمال القدرات الليلية.',
                  'قدرات المنوّم:\\nمرة وحدة بالكيم تگدر تنوّم الكل وتوقف استعمال القدرات الليلية.',
                  'دور المنوّم بالكيم:\\nمرة وحدة بالكيم تگدر تنوّم الكل وتوقف استعمال القدرات الليلية.',
                  'معلومات عن المنوّم:\\nمرة وحدة بالكيم تگدر تنوّم الكل وتوقف استعمال القدرات الليلية.'],
 'AboutPacifist': ['المسالم — شرح الدور:\\nمرة وحدة بالكيم تگدر تستخدم قدرتك حتى تلغي الإعدام بهاليوم.',
                   'شلون يلعب المسالم؟\\nمرة وحدة بالكيم تگدر تستخدم قدرتك حتى تلغي الإعدام بهاليوم.',
                   'قدرات المسالم:\\nمرة وحدة بالكيم تگدر تستخدم قدرتك حتى تلغي الإعدام بهاليوم.',
                   'دور المسالم بالكيم:\\nمرة وحدة بالكيم تگدر تستخدم قدرتك حتى تلغي الإعدام بهاليوم.',
                   'معلومات عن المسالم:\\nمرة وحدة بالكيم تگدر تستخدم قدرتك حتى تلغي الإعدام بهاليوم.'],
 'AboutWiseElder': ['الشيخ الحكيم — شرح الدور:\\nتنجو من أول هجوم للذيابة، بس الهجوم الثاني يقتلك. إذا الصياد أو '
                    'المسلّح قتلك بقدرته، يفقد قدرته ويصير قروي.',
                    'شلون يلعب الشيخ الحكيم؟\\nتنجو من أول هجوم للذيابة، بس الهجوم الثاني يقتلك. إذا الصياد أو المسلّح '
                    'قتلك بقدرته، يفقد قدرته ويصير قروي.',
                    'قدرات الشيخ الحكيم:\\nتنجو من أول هجوم للذيابة، بس الهجوم الثاني يقتلك. إذا الصياد أو المسلّح '
                    'قتلك بقدرته، يفقد قدرته ويصير قروي.',
                    'دور الشيخ الحكيم بالكيم:\\nتنجو من أول هجوم للذيابة، بس الهجوم الثاني يقتلك. إذا الصياد أو '
                    'المسلّح قتلك بقدرته، يفقد قدرته ويصير قروي.',
                    'معلومات عن الشيخ الحكيم:\\nتنجو من أول هجوم للذيابة، بس الهجوم الثاني يقتلك. إذا الصياد أو '
                    'المسلّح قتلك بقدرته، يفقد قدرته ويصير قروي.'],
 'AboutThief': ['الحرامي — شرح الدور:\\nبالوضع العادي، الحرامي يسرق دور لاعب بالليلة الأولى، وهذا اللاعب يصير قروي. '
                'بوضع الحرامي الكامل، المحاولة كل ليلة باحتمال نجاح 50%، وإذا نجحت يصير اللاعب اللي انسرق دوره هو '
                'الحرامي الجديد.',
                'شلون يلعب الحرامي؟\\nبالوضع العادي، الحرامي يسرق دور لاعب بالليلة الأولى، وهذا اللاعب يصير قروي. بوضع '
                'الحرامي الكامل، المحاولة كل ليلة باحتمال نجاح 50%، وإذا نجحت يصير اللاعب اللي انسرق دوره هو الحرامي '
                'الجديد.',
                'قدرات الحرامي:\\nبالوضع العادي، الحرامي يسرق دور لاعب بالليلة الأولى، وهذا اللاعب يصير قروي. بوضع '
                'الحرامي الكامل، المحاولة كل ليلة باحتمال نجاح 50%، وإذا نجحت يصير اللاعب اللي انسرق دوره هو الحرامي '
                'الجديد.',
                'دور الحرامي بالكيم:\\nبالوضع العادي، الحرامي يسرق دور لاعب بالليلة الأولى، وهذا اللاعب يصير قروي. '
                'بوضع الحرامي الكامل، المحاولة كل ليلة باحتمال نجاح 50%، وإذا نجحت يصير اللاعب اللي انسرق دوره هو '
                'الحرامي الجديد.',
                'معلومات عن الحرامي:\\nبالوضع العادي، الحرامي يسرق دور لاعب بالليلة الأولى، وهذا اللاعب يصير قروي. '
                'بوضع الحرامي الكامل، المحاولة كل ليلة باحتمال نجاح 50%، وإذا نجحت يصير اللاعب اللي انسرق دوره هو '
                'الحرامي الجديد.'],
 'AboutTroublemaker': ['المشاكلچي — شرح الدور:\\nتگدر تستخدم قدرتك حتى تخلي القرية تعدم مرتين بنفس اليوم.',
                       'شلون يلعب المشاكلچي؟\\nتگدر تستخدم قدرتك حتى تخلي القرية تعدم مرتين بنفس اليوم.',
                       'قدرات المشاكلچي:\\nتگدر تستخدم قدرتك حتى تخلي القرية تعدم مرتين بنفس اليوم.',
                       'دور المشاكلچي بالكيم:\\nتگدر تستخدم قدرتك حتى تخلي القرية تعدم مرتين بنفس اليوم.',
                       'معلومات عن المشاكلچي:\\nتگدر تستخدم قدرتك حتى تخلي القرية تعدم مرتين بنفس اليوم.'],
 'AboutChemist': ['الكيميائي — شرح الدور:\\nكل ثاني ليلة تختار لاعب يتحدى وياك بجرعتين، وحدة مسممة والثانية سليمة. هو '
                  'ياخذ وحدة وإنت الثانية، واللي يشرب المسممة يموت.',
                  'شلون يلعب الكيميائي؟\\nكل ثاني ليلة تختار لاعب يتحدى وياك بجرعتين، وحدة مسممة والثانية سليمة. هو '
                  'ياخذ وحدة وإنت الثانية، واللي يشرب المسممة يموت.',
                  'قدرات الكيميائي:\\nكل ثاني ليلة تختار لاعب يتحدى وياك بجرعتين، وحدة مسممة والثانية سليمة. هو ياخذ '
                  'وحدة وإنت الثانية، واللي يشرب المسممة يموت.',
                  'دور الكيميائي بالكيم:\\nكل ثاني ليلة تختار لاعب يتحدى وياك بجرعتين، وحدة مسممة والثانية سليمة. هو '
                  'ياخذ وحدة وإنت الثانية، واللي يشرب المسممة يموت.',
                  'معلومات عن الكيميائي:\\nكل ثاني ليلة تختار لاعب يتحدى وياك بجرعتين، وحدة مسممة والثانية سليمة. هو '
                  'ياخذ وحدة وإنت الثانية، واللي يشرب المسممة يموت.'],
 'AboutSnowWolf': ['الذيب الثلجي — شرح الدور:\\nبدل الصيد تختار لاعب غير الذيابة وتجمّده حتى تمنعه من قدرته الليلية. '
                   'ما تگدر تجمّد نفس اللاعب ليلتين ورا بعض.',
                   'شلون يلعب الذيب الثلجي؟\\nبدل الصيد تختار لاعب غير الذيابة وتجمّده حتى تمنعه من قدرته الليلية. ما '
                   'تگدر تجمّد نفس اللاعب ليلتين ورا بعض.',
                   'قدرات الذيب الثلجي:\\nبدل الصيد تختار لاعب غير الذيابة وتجمّده حتى تمنعه من قدرته الليلية. ما تگدر '
                   'تجمّد نفس اللاعب ليلتين ورا بعض.',
                   'دور الذيب الثلجي بالكيم:\\nبدل الصيد تختار لاعب غير الذيابة وتجمّده حتى تمنعه من قدرته الليلية. ما '
                   'تگدر تجمّد نفس اللاعب ليلتين ورا بعض.',
                   'معلومات عن الذيب الثلجي:\\nبدل الصيد تختار لاعب غير الذيابة وتجمّده حتى تمنعه من قدرته الليلية. ما '
                   'تگدر تجمّد نفس اللاعب ليلتين ورا بعض.'],
 'AboutGraveDigger': ['حفّار الگبور — شرح الدور:\\nحفّار الگبور يحفر قبور كل اللي ماتوا من آخر مرة حفر بيها. إذا ماكو '
                      'وفيات يبقى بالبيت. إذا طلع يحفر، الذيابة والطايفة ما يلكوه بالبيت، واللي يزوره ممكن يطيح بقبر '
                      'حسب عدد القبور المحفورة، والاحتمال ينخفض للنص إذا الزائر من القرية. كلما زادت القبور يزيد '
                      'احتمال الذيابة أو السفّاح يصادفوه ويقتلوه. السفّاح ممكن يلكاه بالبيت أو المقبرة، وممكن يتعثر '
                      'بقبر ويصاب برجله ويتغيّر هدفه بالليلة الجاية.',
                      'شلون يلعب حفّار الگبور؟\\nحفّار الگبور يحفر قبور كل اللي ماتوا من آخر مرة حفر بيها. إذا ماكو '
                      'وفيات يبقى بالبيت. إذا طلع يحفر، الذيابة والطايفة ما يلكوه بالبيت، واللي يزوره ممكن يطيح بقبر '
                      'حسب عدد القبور المحفورة، والاحتمال ينخفض للنص إذا الزائر من القرية. كلما زادت القبور يزيد '
                      'احتمال الذيابة أو السفّاح يصادفوه ويقتلوه. السفّاح ممكن يلكاه بالبيت أو المقبرة، وممكن يتعثر '
                      'بقبر ويصاب برجله ويتغيّر هدفه بالليلة الجاية.',
                      'قدرات حفّار الگبور:\\nحفّار الگبور يحفر قبور كل اللي ماتوا من آخر مرة حفر بيها. إذا ماكو وفيات '
                      'يبقى بالبيت. إذا طلع يحفر، الذيابة والطايفة ما يلكوه بالبيت، واللي يزوره ممكن يطيح بقبر حسب عدد '
                      'القبور المحفورة، والاحتمال ينخفض للنص إذا الزائر من القرية. كلما زادت القبور يزيد احتمال '
                      'الذيابة أو السفّاح يصادفوه ويقتلوه. السفّاح ممكن يلكاه بالبيت أو المقبرة، وممكن يتعثر بقبر '
                      'ويصاب برجله ويتغيّر هدفه بالليلة الجاية.',
                      'دور حفّار الگبور بالكيم:\\nحفّار الگبور يحفر قبور كل اللي ماتوا من آخر مرة حفر بيها. إذا ماكو '
                      'وفيات يبقى بالبيت. إذا طلع يحفر، الذيابة والطايفة ما يلكوه بالبيت، واللي يزوره ممكن يطيح بقبر '
                      'حسب عدد القبور المحفورة، والاحتمال ينخفض للنص إذا الزائر من القرية. كلما زادت القبور يزيد '
                      'احتمال الذيابة أو السفّاح يصادفوه ويقتلوه. السفّاح ممكن يلكاه بالبيت أو المقبرة، وممكن يتعثر '
                      'بقبر ويصاب برجله ويتغيّر هدفه بالليلة الجاية.',
                      'معلومات عن حفّار الگبور:\\nحفّار الگبور يحفر قبور كل اللي ماتوا من آخر مرة حفر بيها. إذا ماكو '
                      'وفيات يبقى بالبيت. إذا طلع يحفر، الذيابة والطايفة ما يلكوه بالبيت، واللي يزوره ممكن يطيح بقبر '
                      'حسب عدد القبور المحفورة، والاحتمال ينخفض للنص إذا الزائر من القرية. كلما زادت القبور يزيد '
                      'احتمال الذيابة أو السفّاح يصادفوه ويقتلوه. السفّاح ممكن يلكاه بالبيت أو المقبرة، وممكن يتعثر '
                      'بقبر ويصاب برجله ويتغيّر هدفه بالليلة الجاية.'],
 'AboutArsonist': ['الحرّاق — شرح الدور:\\nتلعب لحسابك. كل ليلة ترش بيت بالوقود، أو إذا رشّيت من قبل تگدر تشعل كل '
                   'البيوت المرشوشة وتقتل اللي داخلها حتى الزوار. هدفك تبقى الناجي الوحيد.',
                   'شلون يلعب الحرّاق؟\\nتلعب لحسابك. كل ليلة ترش بيت بالوقود، أو إذا رشّيت من قبل تگدر تشعل كل البيوت '
                   'المرشوشة وتقتل اللي داخلها حتى الزوار. هدفك تبقى الناجي الوحيد.',
                   'قدرات الحرّاق:\\nتلعب لحسابك. كل ليلة ترش بيت بالوقود، أو إذا رشّيت من قبل تگدر تشعل كل البيوت '
                   'المرشوشة وتقتل اللي داخلها حتى الزوار. هدفك تبقى الناجي الوحيد.',
                   'دور الحرّاق بالكيم:\\nتلعب لحسابك. كل ليلة ترش بيت بالوقود، أو إذا رشّيت من قبل تگدر تشعل كل '
                   'البيوت المرشوشة وتقتل اللي داخلها حتى الزوار. هدفك تبقى الناجي الوحيد.',
                   'معلومات عن الحرّاق:\\nتلعب لحسابك. كل ليلة ترش بيت بالوقود، أو إذا رشّيت من قبل تگدر تشعل كل '
                   'البيوت المرشوشة وتقتل اللي داخلها حتى الزوار. هدفك تبقى الناجي الوحيد.'],
 'AboutAugur': ['المتنبّئ — شرح الدور:\\nكل صبح تراقب الطيور وتعرف دور مو موجود بالقرية. ما يطلعلك نفس الدور مرتين.',
                'شلون يلعب المتنبّئ؟\\nكل صبح تراقب الطيور وتعرف دور مو موجود بالقرية. ما يطلعلك نفس الدور مرتين.',
                'قدرات المتنبّئ:\\nكل صبح تراقب الطيور وتعرف دور مو موجود بالقرية. ما يطلعلك نفس الدور مرتين.',
                'دور المتنبّئ بالكيم:\\nكل صبح تراقب الطيور وتعرف دور مو موجود بالقرية. ما يطلعلك نفس الدور مرتين.',
                'معلومات عن المتنبّئ:\\nكل صبح تراقب الطيور وتعرف دور مو موجود بالقرية. ما يطلعلك نفس الدور مرتين.'],
 'AboutChef': ['الطبّاخ — شرح الدور:\\nكل يوم تختار بيت تنثر تمن عند بابه. قبل الغروب تعرف من الآثار إذا صاحبه طلع '
               'وشكد شخص زاره.',
               'شلون يلعب الطبّاخ؟\\nكل يوم تختار بيت تنثر تمن عند بابه. قبل الغروب تعرف من الآثار إذا صاحبه طلع وشكد '
               'شخص زاره.',
               'قدرات الطبّاخ:\\nكل يوم تختار بيت تنثر تمن عند بابه. قبل الغروب تعرف من الآثار إذا صاحبه طلع وشكد شخص '
               'زاره.',
               'دور الطبّاخ بالكيم:\\nكل يوم تختار بيت تنثر تمن عند بابه. قبل الغروب تعرف من الآثار إذا صاحبه طلع وشكد '
               'شخص زاره.',
               'معلومات عن الطبّاخ:\\nكل يوم تختار بيت تنثر تمن عند بابه. قبل الغروب تعرف من الآثار إذا صاحبه طلع وشكد '
               'شخص زاره.'],
 'AboutBarkeep': ['صاحب البار — شرح الدور:\\nتفتح البار كل ليلة. اللاعب اللي يزورك ثلاث ليالي يصير السكران وتعرفون '
                  'هويات بعض. احتمال زيارة كل لاعب هو 10 / (عدد اللاعبين + 5).',
                  'شلون يلعب صاحب البار؟\\nتفتح البار كل ليلة. اللاعب اللي يزورك ثلاث ليالي يصير السكران وتعرفون هويات '
                  'بعض. احتمال زيارة كل لاعب هو 10 / (عدد اللاعبين + 5).',
                  'قدرات صاحب البار:\\nتفتح البار كل ليلة. اللاعب اللي يزورك ثلاث ليالي يصير السكران وتعرفون هويات '
                  'بعض. احتمال زيارة كل لاعب هو 10 / (عدد اللاعبين + 5).',
                  'دور صاحب البار بالكيم:\\nتفتح البار كل ليلة. اللاعب اللي يزورك ثلاث ليالي يصير السكران وتعرفون '
                  'هويات بعض. احتمال زيارة كل لاعب هو 10 / (عدد اللاعبين + 5).',
                  'معلومات عن صاحب البار:\\nتفتح البار كل ليلة. اللاعب اللي يزورك ثلاث ليالي يصير السكران وتعرفون '
                  'هويات بعض. احتمال زيارة كل لاعب هو 10 / (عدد اللاعبين + 5).'],
 'AboutFool': ['الخبل ينبلغ إنه العرّاف. كل ليلة يختار لاعب، بس النتيجة اللي توصله تكون دور عشوائي، مو بالضرورة دوره '
               'الحقيقي.',
               'الخبل ينبلغ إنه العرّاف. كل ليلة يختار لاعب، لكن النتيجة اللي توصله تكون دور عشوائي، مو بالضرورة دوره '
               'الحقيقي.',
               'اللي صار: الخبل ينبلغ إنه العرّاف. كل ليلة يختار لاعب، بس النتيجة اللي توصله تكون دور عشوائي، مو '
               'بالضرورة دوره الحقيقي.',
               'هسه الخبر: الخبل ينبلغ إنه العرّاف. كل ليلة يختار لاعب، بس النتيجة اللي توصله تكون دور عشوائي، مو '
               'بالضرورة دوره الحقيقي.',
               'من أحداث الكيم: الخبل ينبلغ إنه العرّاف. كل ليلة يختار لاعب، بس النتيجة اللي توصله تكون دور عشوائي، مو '
               'بالضرورة دوره الحقيقي.']}

def expand_iraqi_all(s):
    import re
    tree = E.fromstring(s)
    def signature(t):
        return frozenset(re.findall(r'\{\d+(?:[^{}]*)\}', t or ''))
    done = set()
    for node in tree.findall('string'):
        key = node.get('key')
        if key not in IRAQI_EVENT_VARIANTS:
            continue
        existing = node.findall('value')
        choices = IRAQI_EVENT_VARIANTS[key]
        if (not existing or any(v.attrib or len(v) for v in existing)
                or len({signature(v.text) for v in existing}) != 1
                or any(signature(v) != signature(existing[0].text) for v in choices)
                or len(set(choices)) != 5):
            raise ValueError('Unsafe Iraqi locale expansion: ' + key)
        for old in existing:
            node.remove(old)
        for choice in choices:
            E.SubElement(node, 'value').text = choice
        done.add(key)
    if done != set(IRAQI_EVENT_VARIANTS):
        raise ValueError('Missing Iraqi locale keys: ' + repr(set(IRAQI_EVENT_VARIANTS) - done))
    return E.tostring(tree, encoding='unicode')
edit('Languages/Iraqi.xml', expand_iraqi_all)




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
    s=swap(s,'        private bool DoGameEnd(ITeam team)','        private sealed class ReportEvent\n        {\n            public int Day;\n            public GameTime Phase;\n            public string Text;\n        }\n        private readonly object ReportGate = new object();\n        private readonly List<ReportEvent> ReportEvents = new List<ReportEvent>();\n        private readonly HashSet<string> ReportDeaths = new HashSet<string>();\n        private readonly Dictionary<long, int> ReportScores = new Dictionary<long, int>();\n        private bool ReportPublished;\n        private string ReportName(IPlayer p)\n        {\n            if (p == null) return "لاعب غير معروف";\n            try { return p.GetName(playerList: true); } catch { return "لاعب " + p.Id; }\n        }\n        private string ReportRole(IRole role)\n        {\n            try { return GetLocaleString(role.ToString()); }\n            catch { return role.ToString().FormatHTML(); }\n        }\n        private string ReportActor(IPlayer p) => ReportName(p) + " (" + ReportRole(p.PlayerRole) + ")";\n        private void ReportAdd(string text)\n        {\n            lock (ReportGate)\n                if (!ReportPublished) ReportEvents.Add(new ReportEvent { Day = Math.Max(1, GameDay), Phase = Time, Text = text });\n        }\n        private void ReportScore(IPlayer p, int delta)\n        {\n            if (p == null) return;\n            lock (ReportGate)\n            {\n                ReportScores.TryGetValue(p.Id, out int total);\n                ReportScores[p.Id] = total + delta;\n            }\n        }\n        private int ReportTeamAction(IPlayer actor, IPlayer target)\n        {\n            if (actor == null || target == null || actor.Id == target.Id) return 0;\n            if (actor.Team != ITeam.Village && actor.Team != ITeam.Wolf && actor.Team != ITeam.Cult) return 0;\n            return actor.Team == target.Team ? -2 : 1;\n        }\n        private void ReportChoice(IPlayer actor, IPlayer target, QuestionType q)\n        {\n            // Raw selections are not highlights; resolved outcomes are recorded separately.\n        }\n        private void ReportVote(IPlayer actor, IPlayer target)\n        {\n            ReportScore(actor, ReportTeamAction(actor, target));\n        }\n        private void ReportKill(IPlayer victim, KillMthd? method, IEnumerable<IPlayer> killers)\n        {\n            if (victim == null) return;\n            var actors = (killers ?? Enumerable.Empty<IPlayer>()).Where(p => p != null).GroupBy(p => p.Id).Select(g => g.First()).ToList();\n            string key = GameDay + "|" + victim.Id + "|" + method;\n            lock (ReportGate) if (!ReportDeaths.Add(key)) return;\n            string who = string.Join("، ", actors.Where(x => x.Id != victim.Id).Select(ReportActor));\n            string name = ReportActor(victim);\n            string action;\n            switch (method)\n            {\n                case KillMthd.Lynch: action = "انعدم " + name + " بـ" + victim.Votes + " أصوات."; break;\n                case KillMthd.Eat: action = (string.IsNullOrEmpty(who) ? "الذيابة" : who) + " افترسوا " + name + "."; break;\n                case KillMthd.Shoot: case KillMthd.HunterShot: action = (string.IsNullOrEmpty(who) ? "انطخ" : who + " أطلق النار على") + " " + name + "."; break;\n                case KillMthd.Flee: action = name + " طلع من الكيم."; ReportScore(victim, -4); break;\n                case KillMthd.Idle: action = name + " انشال من الكيم لأن ما شارك."; ReportScore(victim, -3); break;\n                case KillMthd.LoverDied: action = name + " مات بسبب موت حبيبه."; break;\n                case KillMthd.Burn: case KillMthd.VisitBurning: action = name + " مات بالحريگ" + (string.IsNullOrEmpty(who) ? "." : " بسبب " + who + "."); break;\n                case KillMthd.SerialKilled: action = (string.IsNullOrEmpty(who) ? "السفّاح" : who) + " قتل " + name + "."; break;\n                case KillMthd.FallGrave: action = name + " طاح بالگبر ومات."; break;\n                default: action = name + " مات" + (string.IsNullOrEmpty(who) ? "." : " بسبب " + who + "."); break;\n            }\n            ReportAdd(action);\n            if (method != KillMthd.Lynch && method != KillMthd.Flee && method != KillMthd.Idle && method != KillMthd.LoverDied)\n                foreach (var actor in actors) ReportScore(actor, ReportTeamAction(actor, victim));\n        }\n        private static string ReportTeam(ITeam t)\n        {\n            switch (t)\n            {\n                case ITeam.Village: return "أهل القرية";\n                case ITeam.Wolf: return "الذيابة";\n                case ITeam.Cult: return "الطايفة";\n                case ITeam.Tanner: return "الدبّاغ";\n                case ITeam.SerialKiller: return "السفّاح";\n                case ITeam.Arsonist: return "الحرّاق";\n                case ITeam.Lovers: return "العاشقين";\n                case ITeam.SKHunter: return "الصيّاد والسفّاح";\n                case ITeam.Thief: return "الحرامي";\n                case ITeam.NoOne: return "محد فاز";\n                default: return "الفريق المحايد";\n            }\n        }\n        // Called only after DoGameEnd has marked the game finished and sent the result.\n        // Never publishes private chats; only in-game actions and results.\n        private void PublishGameReport(ITeam team)\n        {\n            try\n            {\n                List<ReportEvent> events;\n                Dictionary<long, int> scores;\n                lock (ReportGate)\n                {\n                    if (ReportPublished || IsRunning || Players == null) return;\n                    ReportPublished = true;\n                    events = ReportEvents.ToList();\n                    scores = new Dictionary<long, int>(ReportScores);\n                }\n                var roster = Players.ToList();\n                var ranked = roster.Select(p => new { Player = p, Score = (scores.TryGetValue(p.Id, out var pts) ? pts : 0) + (p.Won ? 3 : 0) + (!p.IsDead ? 1 : 0) })\n                    .OrderByDescending(x => x.Score).ThenBy(x => x.Player.Id).ToList();\n                var lines = new List<string> {\n                    "<b>📜 أبرز أحداث كيم ذيب الغلابة</b>",\n                    "عدد اللاعبين: " + roster.Count + " | مدة الكيم: " + (_timePlayed ?? DateTime.Now.Subtract(_timeStarted)).ToString(@"hh\\:mm\\:ss"),\n                    "<b>النتيجة: " + ReportTeam(team) + "</b>"\n                };\n                int lastDay = -1; GameTime lastPhase = GameTime.Night;\n                foreach (var e in events)\n                {\n                    if (e.Day != lastDay || e.Phase != lastPhase)\n                    {\n                        lines.Add("\\n<b>" + (e.Phase == GameTime.Night ? "🌙 الليلة " : "☀️ اليوم ") + e.Day +\n                            (e.Phase == GameTime.Lynch ? " — التصويت" : "") + "</b>");\n                        lastDay = e.Day; lastPhase = e.Phase;\n                    }\n                    lines.Add("• " + e.Text);\n                }\n                if (events.Count == 0) lines.Add("ماكو أحداث بارزة مسجلة.");\n                if (ranked.Count > 0)\n                {\n                    lines.Add("\\n🏅 <b>نجم الكيم:</b> " + ReportName(ranked[0].Player));\n                    var worst = ranked.Count > 1 ? ranked.Last().Player : ranked[0].Player;\n                    lines.Add("📉 <b>الأقل أداءً:</b> " + ReportName(worst));\n                }\n                string part = "";\n                foreach (string line in lines)\n                {\n                    // A line consists of bounded nicknames, never broken HTML entities.\n                    if (part.Length > 0 && part.Length + line.Length + 1 > 3200)\n                    {\n                        Send(part, ChatId).GetAwaiter().GetResult();\n                        part = "<b>📜 تكملة سجل الكيم</b>\\n";\n                    }\n                    part += line + "\\n";\n                }\n                if (part.Length > 0) Send(part, ChatId).GetAwaiter().GetResult();\n            }\n            catch { Console.Error.WriteLine("Game report could not be sent; no alternate destination used."); }\n        }\n'+'\n        private bool DoGameEnd(ITeam team)')
    anchor='                if (target == null)\n                {\n                    Send(GetLocaleString("NoPlayerName"), query.From.Id);\n                    return;\n                }'
    s=swap(s,anchor,anchor+'\n                ReportChoice(player, target, qtype);')
    for key, phrase in [('MayorReveal','كشف دوره للكل.'),('PacifistNoLynch','لغى الإعدام.'),('BlacksmithSpreadSilver','نثر الفضة.'),('SandmanSleepAll','نوّم الكل.'),('TroublemakerDoubleLynch','فعّل إعدام مرتين.')]:
        line='SendWithQueue(GetLocaleString("'+key+'", player.GetName()));'
        s=swap(s,line,'ReportAdd(ReportActor(player) + " '+phrase+'");\n                    '+line)
    s=swap(s,'player.Choice = -2;\n                    //Program.MessagesSent++;','player.Choice = -2;\n                    //Program.MessagesSent++;')

    s=swap(s,'target.Votes++;\n\n                            if (SecretLynch','target.Votes++;\n                            ReportVote(p, target);\n\n                            if (SecretLynch')
    s=swap(s,'SendWithQueue(GetLocaleString("PrinceLynched", lynched.GetName()));','ReportAdd(ReportActor(lynched) + " حصل على " + lynched.Votes + " أصوات، بس نجا بقدرته.");\n                            SendWithQueue(GetLocaleString("PrinceLynched", lynched.GetName()));')
    s=swap(s,'SendWithQueue(GetLocaleString("LynchTie"));','ReportAdd("صار تعادل بالتصويت، محد انعدم.");\n                        SendWithQueue(GetLocaleString("LynchTie"));')
    s=swap(s,'SendWithQueue(GetLocaleString("NoLynchVotes"));','ReportAdd("محد صوّت، ما صار إعدام.");\n                        SendWithQueue(GetLocaleString("NoLynchVotes"));')
    s=swap(s,'p.IsDead = true;\n            if (killers != null && killMethod.HasValue)','p.IsDead = true;\n            ReportKill(p, killMethod, killers);\n            if (killers != null && killMethod.HasValue)')
    s=swap(s,'private void DBKill(IPlayer killer, IPlayer victim, KillMthd method)\n        {','private void DBKill(IPlayer killer, IPlayer victim, KillMthd method)\n        {\n            ReportKill(victim, method, new[] { killer });')
    s=swap(s,'Send(GetLocaleString("GuardSaved", save.GetName()), ga.Id);','ReportAdd(ReportActor(ga) + " أنقذ " + ReportName(save) + " من الهجوم.");\n                                ReportScore(ga, save.Team == ga.Team ? 2 : 0);\n                                Send(GetLocaleString("GuardSaved", save.GetName()), ga.Id);')
    s=swap(s,'Send(GetLocaleString("GuardSavedFromFire", save.GetName()), ga.Id);','ReportAdd(ReportActor(ga) + " أنقذ " + ReportName(save) + " من الحريگ.");\n                                ReportScore(ga, save.Team == ga.Team ? 2 : 0);\n                                Send(GetLocaleString("GuardSavedFromFire", save.GetName()), ga.Id);')
    s=swap(s,'Send(GetLocaleString("SeerSees", target.GetName(), GetDescription(role)), seer.Id);','if (target.Team != seer.Team && (role == target.PlayerRole || (role == IRole.Wolf && WolfRoles.Contains(target.PlayerRole)))) ReportAdd(ReportActor(seer) + " شاف " + ReportName(target) + " بدور " + ReportRole(role) + ".");\n                        if ((role == target.PlayerRole || (role == IRole.Wolf && WolfRoles.Contains(target.PlayerRole))) && target.Team != seer.Team) ReportScore(seer, 2);\n                        Send(GetLocaleString("SeerSees", target.GetName(), GetDescription(role)), seer.Id);')
    s=swap(s,'Send(GetLocaleString("DetectiveSnoop", check.GetName(), GetDescription(check.PlayerRole)), detect.Id);','if (check.Team != detect.Team) ReportAdd(ReportActor(detect) + " كشف دور " + ReportName(check) + ": " + ReportRole(check.PlayerRole) + ".");\n                    if (check.Team != detect.Team) ReportScore(detect, 2);\n                    Send(GetLocaleString("DetectiveSnoop", check.GetName(), GetDescription(check.PlayerRole)), detect.Id);')
    s=swap(s,'Send(GetLocaleString("NegSeerSees", target.GetName(), GetDescription(possibleRoles[0])), oracle.Id);','Send(GetLocaleString("NegSeerSees", target.GetName(), GetDescription(possibleRoles[0])), oracle.Id);')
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
        'انتهى دورك هالمرة. إذا عدك كلمة أخيرة للربع، رد على هاي الرسالة قبل نهاية الكيم.',
        'طلعت من الكيم، بس بعد عندك مجال تترك كلمة أخيرة. جاوبني هنا إذا تحب.',
        'هنا انتهى دورك. شنو آخر كلمة تريد توصلها لأهل القرية؟ رد هنا.',
        'بعدك تگدر تترك رسالة أخيرة للقرية. دزها برد على هاي الرسالة.',
        'الكيم راح يكمل بدونك، وإذا تحب تكول شي أخير للربع، رد هنا.']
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
                    lines.Add("📉 <b>الأقل أداءً:</b> " + ReportName(worst));
                }''','''                string starMedia=EventMedia("Star"), worstMedia=EventMedia("Worst");
                string starText=null,worstText=null;
                if (ranked.Count > 0)
                {
                    starText="🏅 <b>نجم الكيم:</b> " + ReportName(ranked[0].Player);
                    var worst = ranked.Count > 1 ? ranked.Last().Player : ranked[0].Player;
                    worstText="📉 <b>الأقل أداءً:</b> " + ReportName(worst);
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

# End-of-game rating and exact timer presets. No schema or game decisions are changed.
def rated_node(s):
    s=swap(s,'var timeToAdd = Math.Max(((Players.Count(x => !x.IsDead) / 5) - 1) * 30, 60);','var timeToAdd = 60; // Existing stored value is the displayed seconds minus 60.')
    s=swap(s,'DbGroup.LynchTime.ToBold() ?? Settings.TimeLynch.ToBold()','(DbGroup.LynchTime ?? Settings.TimeLynch).ToBold()')
    # Rating counters are separate from event text and from game state.
    s=swap(s,'private bool ReportPublished;','''private bool ReportPublished;
        private sealed class RatingStats
        {
            public int GoodVote, BadVote, GoodAction, BadAction, Flee, Idle;
            public int Reveals, Saves, Attacks, Converts;
        }
        private readonly Dictionary<long, RatingStats> RatingStatsById = new Dictionary<long, RatingStats>();
        private RatingStats RatingStatsFor(long id)
        {
            RatingStats value;
            if (!RatingStatsById.TryGetValue(id, out value))
                RatingStatsById[id] = value = new RatingStats();
            return value;
        }
        private void RateOutcome(IPlayer actor, IPlayer target, bool vote)
        {
            if (actor == null || target == null || actor.Id == target.Id) return;
            int effect = 0;
            if (actor.InLove && actor.LoverId == target.Id) effect = -1;
            else if (actor.Team == ITeam.Village || actor.Team == ITeam.Wolf || actor.Team == ITeam.Cult)
            {
                // Neutral roles have ambiguous goals: don't treat them as enemies automatically.
                if (actor.Team == target.Team) effect = -1;
                else if (target.Team == ITeam.Village || target.Team == ITeam.Wolf ||
                         target.Team == ITeam.Cult || target.Team == ITeam.SerialKiller ||
                         target.Team == ITeam.Arsonist) effect = 1;
            }
            else if (!vote && (actor.Team == ITeam.SerialKiller || actor.Team == ITeam.Arsonist)) effect = 1;
            if (effect == 0) return;
            lock (ReportGate)
            {
                var r = RatingStatsFor(actor.Id);
                if (vote) { if (effect > 0) r.GoodVote++; else r.BadVote++; }
                else { if (effect > 0) { r.GoodAction++; r.Attacks++; } else r.BadAction++; }
            }
        }
        private sealed class FinalRating
        {
            public IPlayer Player;
            public double Score, Win, Alive, Votes, Actions, Penalty;
            public int GoodVote, BadVote, GoodAction, BadAction;
            public int Reveals, Saves, Attacks, Converts;
        }
        private List<FinalRating> FinalRatings;
        private List<FinalRating> BuildRatings()
        {
            lock (ReportGate)
            {
                return Players.Select(p =>
                {
                    var r = RatingStatsFor(p.Id);
                    var result = new FinalRating
                    {
                        Player = p,
                        Win = p.Won ? 0.8 : 0,
                        Alive = p.IsDead ? 0 : 0.3,
                        GoodVote = r.GoodVote, BadVote = r.BadVote,
                        GoodAction = r.GoodAction, BadAction = r.BadAction,
                        Reveals = r.Reveals, Saves = r.Saves, Attacks = r.Attacks, Converts = r.Converts,
                        Votes = (1.4 * r.GoodVote - 0.8 * r.BadVote) / Math.Max(1, r.GoodVote + r.BadVote),
                        Actions = Math.Min(2.4, 0.8 * r.GoodAction + (p.Won && p.Team == ITeam.Tanner ? 1.6 : 0))
                                  - Math.Min(1.8, 0.9 * r.BadAction),
                        Penalty = r.Flee > 0 ? -3 : r.Idle > 0 ? -2 : 0
                    };
                    result.Score = Math.Round(Math.Max(0, Math.Min(10, 6 + result.Win + result.Alive +
                        result.Votes + result.Actions + result.Penalty)), 1, MidpointRounding.AwayFromZero);
                    return result;
                }).OrderByDescending(r => r.Score).ThenBy(r => r.Player.Id).ToList();
            }
        }
        private static string RatingNumber(double score) => score.ToString("0.0", System.Globalization.CultureInfo.InvariantCulture);
        private static string RatingBadge(double score) => score >= 8 ? "🟩" : score >= 6 ? "🟨" : score >= 4 ? "🟧" : "🟥";
        private string AwardReason(FinalRating r, bool best)
        {
            var reasons = new List<string>();
            if (best)
            {
                if (r.GoodVote > 0) reasons.Add("صوّت لصالح فريقه: " + r.GoodVote);
                if (r.GoodAction > 0)
                {
                    bool visible = DbGroup.ShowRolesEnd == "All" ||
                        (DbGroup.ShowRolesEnd == "Living" && !r.Player.IsDead);
                    if (visible)
                    {
                        if (r.Reveals > 0) reasons.Add("كشف أدوار خصومه: " + r.Reveals);
                        if (r.Saves > 0) reasons.Add("أنقذ لاعبين من فريقه: " + r.Saves);
                        if (r.Attacks > 0) reasons.Add("تخلّص من خصومه: " + r.Attacks);
                        if (r.Converts > 0) reasons.Add("ساهم بضم لاعبين لفريقه: " + r.Converts);
                        int other = r.GoodAction - r.Reveals - r.Saves - r.Attacks - r.Converts;
                        if (other > 0) reasons.Add("أفعال مفيدة ثانية: " + other);
                    }
                    else reasons.Add("أفعال مفيدة: " + r.GoodAction);
                }
                if (r.Player.Won && r.Player.Team == ITeam.Tanner) reasons.Add("حقق هدف دوره");
                if (r.Player.Won) reasons.Add("فاز");
                if (!r.Player.IsDead) reasons.Add("ظل عايش لحد النهاية");
                if (r.BadVote > 0) reasons.Add("تصويت ضد فريقه: " + r.BadVote);
                if (r.BadAction > 0) reasons.Add("أفعال مؤذية لفريقه: " + r.BadAction);
            }
            else
            {
                if (r.Penalty == -3) reasons.Add("انسحب من الكيم (ناقص 3 درجات)");
                if (r.Penalty == -2) reasons.Add("انشال بسبب الخمول (ناقص درجتين)");
                if (r.BadVote > 0) reasons.Add("تصويت ضد فريقه: " + r.BadVote);
                if (r.BadAction > 0) reasons.Add("أفعال مؤذية لفريقه: " + r.BadAction);
                if (r.GoodVote == 0 && r.GoodAction == 0 && !(r.Player.Won && r.Player.Team == ITeam.Tanner))
                    reasons.Add("ما سجل تصويت أو أفعال مفيدة قابلة للتقييم");
                if (!r.Player.Won) reasons.Add("ما فاز");
            }
            if (best && r.Penalty < 0) reasons.Add(r.Penalty == -3 ? "انسحب من الكيم" : "انشال بسبب الخمول");
            if (reasons.Count == 0) reasons.Add(best ? "درجته الأعلى من النقاط المسجلة بهالكيم" : "نقاطه المسجلة أقل من البقية");
            return "السبب: " + string.Join("، ", reasons) + ".";
        }
        private string RatingLine(FinalRating r, bool showRole)
        {
            var p = r.Player;
            return (p.IsDead ? "💀 " : "🟢 ") + ReportName(p) +
                (showRole ? " — " + GetDescription(p.PlayerRole) + (DbGroup.ShowRolesEnd == "Living" ? " " + GetLocaleString(p.Team + "TeamEnd") : "") + (p.InLove ? " ❤️" : "") : "") +
                (p.Fled ? " (طلع)" : "") + " | " + RatingBadge(r.Score) + " <b>" + RatingNumber(r.Score) + "/10</b>";
        }
        private InlineKeyboardMarkup SaveRatingDetails(List<FinalRating> ranked)
        {
            try
            {
                const string dir = "/app/Logs/ww-ratings";
                System.IO.Directory.CreateDirectory(dir);
                string token = System.Guid.NewGuid().ToString("N");
                foreach (var file in System.IO.Directory.GetFiles(dir, "*.txt"))
                    try { if (System.IO.File.GetLastWriteTimeUtc(file) < DateTime.UtcNow.AddDays(-7)) System.IO.File.Delete(file); } catch { }
                foreach (var r in ranked)
                {
                    var details = "<b>📊 تقييمك بكيم ذيب الغلابة</b>\\n" +
                        ReportName(r.Player) + " — " + GetDescription(r.Player.PlayerRole) + "\\n" +
                        RatingBadge(r.Score) + " <b>" + RatingNumber(r.Score) + "/10</b>\\n\\n" +
                        "الدرجة الأساسية: 6.0\\n" +
                        "الفوز: " + RatingNumber(r.Win) + "\\n" +
                        "البقاء: " + RatingNumber(r.Alive) + "\\n" +
                        "التصويت: " + RatingNumber(r.Votes) + " (مفيد: " + r.GoodVote + "، ضد الفريق: " + r.BadVote + ")\\n" +
                        "الأفعال المسجلة: " + RatingNumber(r.Actions) + " (مفيدة: " + r.GoodAction + "، مؤذية: " + r.BadAction + ")\\n" +
                        "الانسحاب أو الخمول: " + RatingNumber(r.Penalty) + "\\n\\n" +
                        "الموت بحد ذاته ما ينقص درجتك. التقييم يعتمد على الأحداث اللي يكدر البوت يقيسها، مو على الحچي بالكروب.";
                    System.IO.File.WriteAllText(System.IO.Path.Combine(dir, token + "_" + r.Player.Id + ".txt"), details);
                }
                return new InlineKeyboardMarkup(new[] { InlineKeyboardButton.WithUrl("📊 تحليل أدائي", "https://t.me/" + Program.Me.Username + "?start=rating_" + token) });
            }
            catch (Exception e) { Console.Error.WriteLine("Rating details unavailable: " + e.GetType().Name); return null; }
        }
        private void QueueFinalRating(string narrative, string media)
        {
            FinalRatings = BuildRatings();
            var ranked = FinalRatings;
            var lines = new List<string> { "<b>🏁 خلص الكيم — ذيب الغلابة</b>", narrative,
                "👥 " + ranked.Count + " لاعب | 🟢 " + ranked.Count(r => !r.Player.IsDead) +
                " | 💀 " + ranked.Count(r => r.Player.IsDead),
                "⏱ " + (_timePlayed ?? DateTime.Now.Subtract(_timeStarted)).ToString(@"hh\\:mm\\:ss") };
            // Match the existing role-visibility settings; don't expose hidden roles here.
            if (DbGroup.ShowRolesEnd == "None")
            {
                lines.Add("\\n<b>📊 تقييم اللاعبين</b>");
                lines.AddRange(ranked.Select(r => RatingLine(r, false)));
            }
            else
            {
                var visible = ranked.Where(r => DbGroup.ShowRolesEnd == "All" || !r.Player.IsDead).ToList();
                lines.Add("\\n<b>🏆 الفايزين</b>");
                lines.AddRange(visible.Where(r => r.Player.Won).Select(r => RatingLine(r, true)));
                if (!visible.Any(r => r.Player.Won)) lines.Add("—");
                lines.Add("\\n<b>الخاسرين</b>");
                lines.AddRange(visible.Where(r => !r.Player.Won).Select(r => RatingLine(r, true)));
                if (!visible.Any(r => !r.Player.Won)) lines.Add("—");
            }
            if (ranked.Count > 0)
            {
                var best = ranked.First();
                var worst = ranked.Last();
                int bestTies = ranked.Count(x => x.Score == best.Score);
                int worstTies = ranked.Count(x => x.Score == worst.Score);
                lines.Add("\\n🏅 <b>نجم الكيم:</b> " + ReportName(best.Player) + (bestTies > 1 ? " (تعادل ويا " + (bestTies - 1) + ")" : "") + " — <b>" + RatingNumber(best.Score) + "/10</b>");
                lines.Add(AwardReason(best, true));
                if (worst.Score != best.Score)
                {
                    lines.Add("📉 <b>الأقل أداءً:</b> " + ReportName(worst.Player) + (worstTies > 1 ? " (تعادل ويا " + (worstTies - 1) + ")" : "") + " — <b>" + RatingNumber(worst.Score) + "/10</b>");
                    lines.Add(AwardReason(worst, false));
                }
                else lines.Add("📉 <b>الأقل أداءً:</b> ماكو فرق بالتقييم.");
            }
            var menu = SaveRatingDetails(ranked);
            string part = ""; bool first = true;
            foreach (string line in lines)
            {
                if (part.Length > 0 && part.Length + line.Length + 1 > 3200)
                {
                    SendWithQueue(new Message(part, first ? media : null) { Standalone = true });
                    first = false; part = "<b>📊 تكملة التقييم</b>\\n";
                }
                part += line + "\\n";
            }
            if (part.Length > 0)
                SendWithQueue(new Message(part, first ? media : null) { Standalone = true, ResultMenu = menu });
        }
''')
    # Existing report score calls for verified informational/protection successes and inactivity.
    s=swap(s,'ReportScores[p.Id] = total + delta;', '''ReportScores[p.Id] = total + delta;
                var r = RatingStatsFor(p.Id);
                if (delta == 2)
                {
                    r.GoodAction++;
                    if (p.PlayerRole == IRole.GuardianAngel) r.Saves++;
                    else if (p.PlayerRole == IRole.Seer || p.PlayerRole == IRole.Detective) r.Reveals++;
                }
                else if (delta == -4) r.Flee++;
                else if (delta == -3) r.Idle++;''')
    s=swap(s,'ReportScore(actor, ReportTeamAction(actor, target));','ReportScore(actor, ReportTeamAction(actor, target));\n            RateOutcome(actor, target, true);')
    s=swap(s,'foreach (var actor in actors) ReportScore(actor, ReportTeamAction(actor, victim));','''foreach (var actor in actors)
                {
                    ReportScore(actor, ReportTeamAction(actor, victim));
                    // Only direct intentional attack methods, never incidental/random deaths.
                    if (method == KillMthd.Eat || method == KillMthd.Shoot || method == KillMthd.HunterShot ||
                        method == KillMthd.SerialKilled || method == KillMthd.Hunt || method == KillMthd.HunterCult ||
                        method == KillMthd.Burn)
                        RateOutcome(actor, victim, false);
                }''')
    s=swap(s,'Transform(target, IRole.Cultist, TransformationMethod.ConvertToCult, newTeamMembers: cultists, oldTeamMates: Players.Where(x => x.PlayerRole == IRole.Mason && x.Id != target.Id && !x.IsDead));','''Transform(target, IRole.Cultist, TransformationMethod.ConvertToCult, newTeamMembers: cultists, oldTeamMates: Players.Where(x => x.PlayerRole == IRole.Mason && x.Id != target.Id && !x.IsDead));
                foreach (var c in voteCult.GroupBy(x => x.Id).Select(x => x.First()))
                    lock (ReportGate) { var rating = RatingStatsFor(c.Id); rating.GoodAction++; rating.Converts++; }''')
    s=swap(s,'Send(GetLocaleString("SeerSees", target.GetName(), GetDescription(IRole.Seer)), sorcerer.Id);','Send(GetLocaleString("SeerSees", target.GetName(), GetDescription(IRole.Seer)), sorcerer.Id);\n                            lock (ReportGate) { var rating = RatingStatsFor(sorcerer.Id); rating.GoodAction++; rating.Reveals++; }')
    # Ensure the results and highlights are sent in their original topic and in order.
    s=swap(s,'public bool Joining { get; set; } = false;', '''public bool Joining { get; set; } = false;
            public bool Standalone { get; set; }
            public InlineKeyboardMarkup ResultMenu { get; set; }''')
    s=swap(s,'if (m.Joining)\n                        {','''if (m.Standalone)
                        {
                            _messageQueue.Dequeue();
                            if (!String.IsNullOrEmpty(final)) { Send(final, menu: requestPM ? _requestPMButton : null).GetAwaiter().GetResult(); final = ""; }
                            requestPM = false; pList = false;
                            SendStandalone(m);
                            continue;
                        }
                        if (m.Joining)
                        {''')
    s=swap(s,'if (m.GifId != null)\n                    {','''if (m.Standalone)
                    {
                        if (!String.IsNullOrEmpty(final)) { Send(final).GetAwaiter().GetResult(); final = ""; }
                        SendStandalone(m);
                        continue;
                    }
                    if (m.GifId != null)
                    {''')
    s=swap(s,'private void SendPlayerList(bool joining = false)','''private void SendStandalone(Message m)
        {
            try { SendMediaWithText(m.Msg, m.GifId, ChatId, m.ResultMenu).GetAwaiter().GetResult(); }
            catch (Exception e) { Console.Error.WriteLine("Final message failed: " + e.GetType().Name); }
        }

        private void SendPlayerList(bool joining = false)''')
    # Keep report event generation identical; substitute rating-based awards and order sends.
    start=s.index('private void PublishGameReport(ITeam team)')
    end=s.index('private bool DoGameEnd(',start)
    block=s[start:end]
    block=swap(block,'var ranked = roster.Select(p => new { Player = p, Score = (scores.TryGetValue(p.Id, out var pts) ? pts : 0) + (p.Won ? 3 : 0) + (!p.IsDead ? 1 : 0) })\n                    .OrderByDescending(x => x.Score).ThenBy(x => x.Player.Id).ToList();','var ranked = FinalRatings ?? BuildRatings();')
    block=swap(block,'worstText="📉 <b>الأقل أداءً:</b> " + ReportName(worst);','worstText=ranked.First().Score == ranked.Last().Score ? "📉 <b>الأقل أداءً:</b> ماكو فرق بالتقييم." : "📉 <b>الأقل أداءً:</b> " + ReportName(worst);')
    block=swap(block,'if(starMedia==null && worstMedia==null) {lines.Add("\\n"+starText);lines.Add(worstText);}','// Awards already appear in the final result; preserve configured award media below.')
    block=block.replace('Send(part, ChatId).GetAwaiter().GetResult();','SendWithQueue(new Message(part) { Standalone = true });')
    block=block.replace('SendMediaWithText(starText,starMedia,ChatId).GetAwaiter().GetResult();','if (starMedia != null) SendWithQueue(new Message(starText, starMedia) { Standalone = true });').replace('SendMediaWithText(worstText,worstMedia,ChatId).GetAwaiter().GetResult();','if (worstMedia != null) SendWithQueue(new Message(worstText, worstMedia) { Standalone = true });')
    s=s[:start]+block+s[end:]
    start=s.index('private bool DoGameEnd(')
    end=s.index('var customwins =',start)
    block=s[start:end]
    block=swap(block,'var msg = "";','var msg = "";\n                string victoryMedia = null;')
    block,n=re.subn(r'SendWithQueue\(msg, GetRandomImage\((\w+)\)\);',r'victoryMedia = GetRandomImage(\1);',block)
    assert n==10,n
    a=block.index('                switch (DbGroup.ShowRolesEnd)')
    b=block.index('                SendWithQueue(msg);',a)+len('                SendWithQueue(msg);')
    block=block[:a]+'''                if (game.TimeStarted.HasValue)
                    _timePlayed = game.TimeEnded.Value - game.TimeStarted.Value;
                try { QueueFinalRating(msg, victoryMedia); }
                catch (Exception e)
                {
                    // Rating errors must never stop an otherwise completed game.
                    Console.Error.WriteLine("Rating result unavailable: " + e.GetType().Name);
                    SendWithQueue(msg, victoryMedia);
                    var fallback = GetLocaleString("PlayersAlive") + ": " + Players.Count(x => !x.IsDead) + "/" + Players.Count + "\\n";
                    foreach (var p in Players.Where(p => DbGroup.ShowRolesEnd == "All" || DbGroup.ShowRolesEnd == "None" || !p.IsDead))
                        fallback += p.GetName() + (DbGroup.ShowRolesEnd == "None" ? "" : " — " + GetDescription(p.PlayerRole) + " " + GetLocaleString(p.Won ? "Won" : "Lost")) + "\\n";
                    SendWithQueue(fallback);
                }
                '''+block[b:]
    return s[:start]+block+s[end:]
edit('Werewolf Node/Werewolf.cs',rated_node)

def rating_control(s):
    a='                    if (String.IsNullOrEmpty(args[1]))'
    return swap(s,a,'''                    if (args.Length > 1 && args[1] != null && args[1].StartsWith("rating_", StringComparison.Ordinal))
                    {
                        Guid token;
                        var result = "ما لكيت تقييم إلك بهذا الكيم، أو انتهت مدة حفظه.";
                        if (Guid.TryParseExact(args[1].Substring(7), "N", out token))
                        {
                            try
                            {
                                var path = System.IO.Path.Combine("/app/Logs/ww-ratings", token.ToString("N") + "_" + u.Message.From.Id + ".txt");
                                if (System.IO.File.Exists(path) && System.IO.File.GetLastWriteTimeUtc(path) >= DateTime.UtcNow.AddDays(-7))
                                    result = System.IO.File.ReadAllText(path);
                            }
                            catch { }
                        }
                        Bot.Send(result, u.Message.Chat.Id);
                        return;
                    }

'''+a)
edit('Werewolf Control/Commands/GeneralCommands.cs',rating_control)

def expanded_timers(s):
    for mode,field,choices,offset in [
        ('day','DayTime',[60,75,90,105,120,135,150,180,210,240,270,300,360,420,480,600],60),
        ('night','NightTime',[15,20,30,45,60,75,90,105,120,150,180,210,240,300],0),
        ('lynch','LynchTime',[15,20,30,45,60,75,90,105,120,150,180,210,240,300],0)]:
        start=s.index('case "'+mode+'timer":')
        end=s.index('case "set'+mode+'":',start)
        b=s[start:end]
        a=b.index('buttons.Add(InlineKeyboardButton.WithCallbackData("')
        z=b.index('Bot.ReplyToCallback',a)
        cs=', '.join(map(str,choices))
        b=b[:a]+'''foreach (int seconds in new[] { '''+cs+''' })
                                buttons.Add(InlineKeyboardButton.WithCallbackData(seconds.ToString(), $"set'''+mode+'''|{groupid}|{seconds - '''+str(offset)+'''}"));
                            var rows = buttons.Select((button,index) => new { button,index })
                                .GroupBy(x => x.index / 3).Select(g => g.Select(x => x.button).ToArray()).ToList();
                            rows.Add(new[] { InlineKeyboardButton.WithCallbackData(Cancel, $"set'''+mode+'''|{groupid}|cancel") });
                            menu = new InlineKeyboardMarkup(rows.ToArray());
                            '''+b[z:]
        # One switch scope in C#: use unique row variable per timer.
        b=b.replace('var rows =','var '+mode+'Rows =').replace('rows.Add(',mode+'Rows.Add(').replace('rows.ToArray()',mode+'Rows.ToArray()')
        s=s[:start]+b+s[end:]
        old='grp.'+field+' = int.Parse(choice);'
        values=', '.join(str(c-offset) for c in choices)
        new='''int '''+mode+'''Seconds;
                            if (!int.TryParse(choice, out '''+mode+'''Seconds) || !new[] { '''+values+''' }.Contains('''+mode+'''Seconds))
                            {
                                Bot.Api.AnswerCallbackQueryAsync(callbackQueryId: query.Id, text: "اختار وقت من القائمة.");
                                return;
                            }
                            grp.'''+field+' = '+mode+'Seconds;'
        s=swap(s,old,new)
    return s
edit('Werewolf Control/Handlers/UpdateHandler.cs',expanded_timers)

def timer_words(s):
    texts={
        "SetDayTimeQ":"اختار مدة الصبح بالثواني. الوقت اللي تختاره هو نفسه المستخدم بالكيم.\\nالافتراضي: {0}\\nالحالي: {1}",
        "SetDayTimeA":"تم، وقت الصبح {0} ثانية.",
        "SetNightTimeQ":"اختار مدة الليل بالثواني. بعض الأدوار تحتاج 120 ثانية على الأقل بأول ليلة، وإذا الكل خلص اختياراته ممكن ينتهي الليل أبكر.\\nالافتراضي: {0}\\nالحالي: {1}",
        "SetNightTimeA":"تم، وقت الليل {0} ثانية.",
        "SetLynchTimeQ":"اختار مدة التصويت بالثواني. إذا الكل صوّت ممكن يخلص أبكر.\\nالافتراضي: {0}\\nالحالي: {1}",
        "SetLynchTimeA":"تم، وقت التصويت {0} ثانية."
    }
    for key,value in texts.items():
        pat=r'(<string key="'+key+r'">\s*<value>).*?(</value>)'
        s,n=re.subn(pat,lambda m:m[1]+value+m[2],s,count=1,flags=re.S)
        assert n==1,key
    return s
edit('Languages/Iraqi.xml',timer_words)


# Presentation-only: safe name rendering, bidirectional layout, and readable rosters.
def unified_display_names(s):
    start=s.index('        private static string ListTextLimit(')
    end=s.index('        public static string GetName(this IPlayer',start)
    helper=r"""
        // Count text elements rather than UTF-16 units. Preserve combining
        // accents, surrogate pairs, emoji modifiers, ZWJ sequences and flags.
        private static System.Collections.Generic.List<string> VisibleNameElements(string input)
        {
            var parts = new System.Collections.Generic.List<string>();
            int previous = -1, regionalRun = 0;
            for (int i = 0; i < input.Length;)
            {
                int len = char.IsSurrogatePair(input, i) ? 2 : 1;
                int cp = len == 2 ? char.ConvertToUtf32(input, i) : input[i];
                var cat = System.Globalization.CharUnicodeInfo.GetUnicodeCategory(input, i);
                string piece = input.Substring(i, len);
                i += len;
                bool regional = cp >= 0x1F1E6 && cp <= 0x1F1FF;
                bool extend = cat == System.Globalization.UnicodeCategory.NonSpacingMark ||
                    cat == System.Globalization.UnicodeCategory.SpacingCombiningMark ||
                    cat == System.Globalization.UnicodeCategory.EnclosingMark ||
                    cp == 0x200D || cp == 0x200C || previous == 0x200D ||
                    (cp >= 0x1F3FB && cp <= 0x1F3FF) ||
                    (cp >= 0xE0020 && cp <= 0xE007F) ||
                    (regional && regionalRun % 2 == 1);
                if (extend && parts.Count > 0) parts[parts.Count - 1] += piece;
                else parts.Add(piece);
                regionalRun = regional ? regionalRun + 1 : 0;
                previous = cp;
            }
            return parts;
        }

        private static string ListTextLimit(string s, int limit)
        {
            if (limit <= 0) return s;
            var parts = VisibleNameElements(s);
            if (parts.Count <= limit) return s;
            return string.Concat(parts.Take(limit - 1)) + "…";
        }

        private static string UniversalListName(IPlayer player, string decorated, bool dead,
            bool menu = false, int maxVisible = 0)
        {
            string original = CleanListText(decorated);
            string raw = CleanListText(player.Name);
            string alias = CleanListText(PlainFallback(raw, player));
            long id = player.TeleUser?.Id ?? player.Id;
            string Link(string text) => menu ? text :
                $"<a href=\"tg://user?id={id}\">{text.FormatHTML()}</a>";
            string Safe(string text) => menu ? text : text.FormatHTML();
            // Keep compatibility lettering outside the link, retaining the
            // known-working plain alias as the clickable fallback.
            bool basic = raw.All(IsBasicNameChar) && raw.Any(char.IsLetterOrDigit);
            bool distinct = raw.Length > 0 && original.Length > 0 && !basic &&
                !string.Equals(raw, alias, StringComparison.Ordinal);
            if (raw.Length == 0 || original.Length == 0) original = alias;
            if (maxVisible > 0 && distinct)
            {
                int a = VisibleNameElements(alias).Count;
                int o = VisibleNameElements(original).Count;
                // The space and parentheses are 3 visible characters.
                if (a + o + 3 > maxVisible)
                {
                    int aliasBudget = Math.Min(a, Math.Max(5, (maxVisible - 3) / 2));
                    int originalBudget = maxVisible - 3 - aliasBudget;
                    if (originalBudget < 2) { original = alias; distinct = false; }
                    else
                    {
                        original = ListTextLimit(original, originalBudget);
                        alias = ListTextLimit(alias, aliasBudget);
                    }
                }
            }
            if (maxVisible > 0 && !distinct) original = ListTextLimit(original, maxVisible);
            // Preserve the readable alternative even for blank-display or
            // unknown decorations; never replace the database name or ID.
            string display = distinct
                ? "\u2068" + Safe(original) + "\u2069 (" + "\u2068" + Link(alias) + "\u2069)"
                : Link(original);
            return "\u2068" + display + "\u2069";
        }

"""
    s=s[:start]+helper+s[end:]
    s=swap(s,'bool dead = false, bool playerList = false)','bool dead = false, bool playerList = false, int maxVisible = 0)')
    s=swap(s,'var name = player.Name;', 'var name = player.Name ?? "";')
    start=s.index('            if (menu)\n                return name;',s.index('public static string GetName(this IPlayer'))
    end=s.index('\n        }',start)
    s=s[:start]+'''            // All player-facing name calls use the same renderer. Menu labels
            // remain plain text; the callback payload is still the numeric ID.
            string display = UniversalListName(player, name, dead, menu, maxVisible);
            return dead && !playerList && !menu ? "<b>" + display + "</b>" : display;'''+s[end:]
    return s
edit('Werewolf Node/Helpers/Extensions.cs', unified_display_names)

def layout_node(s):
    # Keep voting payloads and player names used by game logic unchanged.
    s=swap(s,'InlineKeyboardButton.WithCallbackData(x.Name,', 'InlineKeyboardButton.WithCallbackData(x.GetName(menu: true),')
    s=swap(s,'GetLocaleString("ChoiceAccepted") + " - " + target.Name','GetLocaleString("ChoiceAccepted") + " - " + target.GetName(menu: true)')
    # Start announcements are made before the initiating user joins.
    s=swap(s,'u.FirstName.FormatHTML());', '(new IPlayer { TeleUser = u, Name = u.FirstName, Id = u.Id }).GetName());')
    # Only change the non-joining roster rendering; join/edit lifecycle stays intact.
    start=s.index('                            LastPlayersOutput = DateTime.Now;',s.index('private void SendPlayerList(bool joining = false)'))
    end=s.index('                        _playerListChanged = false;',start)
    s=s[:start]+r'''                            LastPlayersOutput = DateTime.Now;
                            var alive = players.Where(p => !p.IsDead).ToList();
                            var dead = players.Where(p => p.IsDead).OrderBy(p => p.TimeDied).ToList();
                            var loveEmojiList = new List<string> { "❤️", "🧡", "💛", "💚", "💜", "🤎" };
                            var loveEmoji = GameBalancing.IsDateAnywhere(14, 2, 2021) ? loveEmojiList[Program.R.Next(0, loveEmojiList.Count)] : "❤️";
                            if (ShufflePlayerList) alive = alive.OrderBy(p => Program.R.Next()).ToList();
                            else loveEmoji = "❤️";
                            msg = "<b>👥 قائمة اللاعبين — " + players.Count + " لاعب</b>\n\n"
                                + "<b>🟢 العايشين (" + alive.Count + ")</b>\n";
                            foreach (var p in alive)
                                msg += "🟢 " + p.GetName(playerList: true) + "\n";
                            if (alive.Count == 0) msg += "—\n";
                            msg += "\n" + ResultDivider + "\n<b>💀 الميتين (" + dead.Count + ")</b>\n";
                            foreach (var p in dead)
                            {
                                string details = p.GetName(dead: true, playerList: true);
                                if (p.Fled) details += " — " + GetLocaleString("RanAway");
                                if (DbGroup.HasFlag(GroupConfig.ShowRolesDeath))
                                    details += " — " + GetDescription(p.PlayerRole) + (p.InLove ? loveEmoji : "");
                                msg += "💀 <s>" + details + "</s>\n";
                            }
                            if (dead.Count == 0) msg += "—\n";
                        }
'''+s[end:]
    start=s.index('        private string RatingLine(FinalRating r, bool showRole)')
    end=s.index('        private InlineKeyboardMarkup SaveRatingDetails',start)
    s=s[:start]+r'''        private const string ResultDivider = "────────────────";
        private string RatingLine(FinalRating r, bool showRole, bool star)
        {
            var p = r.Player;
            string number = RatingNumber(r.Score);
            string pad = number.Length < 4 ? "\u2007" : "";
            // LRM anchors the paragraph; LRI isolates the badge and score.
            // Each name is already isolated by GetName. Role is a separate FSI.
            return "\u200E\u2066" + (star ? "🟦" : RatingBadge(r.Score)) + " <b>" + number + "</b>" +
                pad + " ┊\u2069 " + p.GetName(playerList: true, maxVisible: 18) +
                (p.IsDead ? " \u2066💀\u2069" : "") +
                (showRole ? " · \u2068" + GetDescription(p.PlayerRole) +
                    (DbGroup.ShowRolesEnd == "Living" ? " " + GetLocaleString(p.Team + "TeamEnd") : "") +
                    (p.InLove ? " ❤️" : "") + "\u2069" : "") +
                (p.Fled ? " (طلع)" : "");
        }

        // Every quote is complete and individually bounded. The existing
        // message splitter must never split an HTML tag or a player line.
        private List<string> RatingGroup(string title, List<FinalRating> group, bool showRole, FinalRating star)
        {
            var result = new List<string>();
            string heading = ResultDivider + "\n<b>" + title + " (" + group.Count + ")</b>\n";
            string part = "";
            foreach (var r in group)
            {
                string line = RatingLine(r, showRole, r == star);
                if (part.Length > 0 && part.Length + line.Length + 2 > 2400)
                {
                    result.Add(heading + "<blockquote>" + part + "</blockquote>");
                    part = "";
                }
                if (part.Length > 0) part += "\n\n";
                part += line;
            }
            result.Add(heading + "<blockquote>" + (part.Length == 0 ? "—" : part) + "</blockquote>");
            return result;
        }
''' + s[end:]
    start=s.index('            var lines = new List<string> {',s.index('private void QueueFinalRating('))
    end=s.index('            var menu = SaveRatingDetails(ranked);',start)
    s=s[:start]+r'''            var lines = new List<string> { "<b>🏁 GAME OVER</b>", narrative,
                "👥 " + ranked.Count + " لاعب | ⏱ " + (_timePlayed ?? DateTime.Now.Subtract(_timeStarted)).ToString(@"hh\:mm\:ss"),
                "العايشين: <b>" + ranked.Count(r => !r.Player.IsDead) + "</b> | الميتين: <b>" + ranked.Count(r => r.Player.IsDead) + "</b>" };
            var best = ranked.FirstOrDefault();
            if (DbGroup.ShowRolesEnd == "None")
                lines.AddRange(RatingGroup("📊 تقييم اللاعبين", ranked, false, best));
            else
            {
                var visible = ranked.Where(r => DbGroup.ShowRolesEnd == "All" || !r.Player.IsDead).ToList();
                lines.AddRange(RatingGroup("🏆 الفايزين", visible.Where(r => r.Player.Won).ToList(), true, best));
                lines.AddRange(RatingGroup("الخاسرين", visible.Where(r => !r.Player.Won).ToList(), true, best));
            }
            if (best != null)
            {
                var worst = ranked.Last();
                int bestTies = ranked.Count(x => x.Score == best.Score);
                int worstTies = ranked.Count(x => x.Score == worst.Score);
                lines.Add(ResultDivider + "\n<b>🏅 نجم الكيم</b>\n\u200E\u2066🟦 <b>" + RatingNumber(best.Score) + "/10</b> ┊\u2069 " +
                    best.Player.GetName(playerList: true, maxVisible: 18) + (bestTies > 1 ? " (تعادل ويا " + (bestTies - 1) + ")" : "") +
                    "\n<blockquote>" + AwardReason(best, true).FormatHTML() + "</blockquote>");
                if (worst.Score != best.Score)
                    lines.Add("<b>📉 الأقل أداءً</b>\n\u200E\u2066" + RatingBadge(worst.Score) + " <b>" + RatingNumber(worst.Score) + "/10</b> ┊\u2069 " +
                        worst.Player.GetName(playerList: true, maxVisible: 18) + (worstTies > 1 ? " (تعادل ويا " + (worstTies - 1) + ")" : "") +
                        "\n<blockquote>" + AwardReason(worst, false).FormatHTML() + "</blockquote>");
                else lines.Add("📉 <b>الأقل أداءً:</b> ماكو فرق بالتقييم.");
            }
''' + s[end:]
    # Keep the join-message edit within Telegram's size budget. For a very
    # long live roster, split at complete lines and preserve the first message ID.
    s=swap(s,'players.Aggregate("", (current, p) => current + ($"{p.GetName(playerList: true)}\\n"));',
        'players.Aggregate("", (current, p) => current + ($"{p.GetName(playerList: true, maxVisible: 80)}\\n"));')
    s=swap(s,'SendWithQueue(new Message(msg) { PlayerList = true, Joining = joining });',
        'if (joining) SendWithQueue(new Message(msg) { PlayerList = true, Joining = true });\n                        else QueueLiveRoster(msg);')
    s=swap(s,'        public void OutputPlayers()',r"""
        private static int RosterTextLength(string html)
        {
            return System.Net.WebUtility.HtmlDecode(System.Text.RegularExpressions.Regex.Replace(html, "<[^>]*>", "")).Length;
        }

        private void QueueLiveRoster(string msg)
        {
            string part = ""; bool first = true;
            foreach (string line in msg.Split('\n'))
            {
                if (part.Length > 0 && RosterTextLength(part + line) > 3200)
                {
                    SendWithQueue(new Message(part) { PlayerList = first, Standalone = !first });
                    first = false; part = "<b>👥 تكملة قائمة اللاعبين</b>\n";
                }
                part += line + "\n";
            }
            if (part.Length > 0)
                SendWithQueue(new Message(part) { PlayerList = first, Standalone = !first });
        }

        public void OutputPlayers()""")
    s=swap(s,'if (!String.IsNullOrEmpty(final)) { Send(final, menu: requestPM ? _requestPMButton : null).GetAwaiter().GetResult(); final = ""; }',
        'if (!String.IsNullOrEmpty(final)) { try { var sent = Send(final, menu: requestPM ? _requestPMButton : null).GetAwaiter().GetResult(); if (pList) _playerListId = sent.MessageId; } catch { if (pList) _playerListId = 0; } final = ""; }')
    # Modern Telegram HTML quotes are server-side; if a client/server rejects
    # that tag, retry the same topic with a plain layout, not General.
    s=swap(s,'catch (Exception e) { Console.Error.WriteLine("Final message failed: " + e.GetType().Name); }',
'''catch (Exception e)
            {
                if (m.Msg.Contains("<blockquote>") && e.Message.IndexOf("parse", StringComparison.OrdinalIgnoreCase) >= 0)
                {
                    try { SendMediaWithText(m.Msg.Replace("<blockquote>", "").Replace("</blockquote>", ""), null, ChatId, m.ResultMenu).GetAwaiter().GetResult(); return; }
                    catch { }
                }
                Console.Error.WriteLine("Final message failed: " + e.GetType().Name);
            }''')
    return s
edit('Werewolf Node/Werewolf.cs', layout_node)


# Keep the victory announcement/media and the rating report in separate FIFO
# messages. Both use the existing same-topic standalone sender.
def split_victory_rating(s):
    s=swap(s, 'private void QueueFinalRating(string narrative, string media)', 'private void QueueFinalRating()')
    s=swap(s, 'var lines = new List<string> { "<b>🏁 GAME OVER</b>", narrative,',
        'var lines = new List<string> { "<b>🏁 GAME OVER</b>",')
    start=s.index('private void QueueFinalRating()')
    end=s.index('private string ReportName(',start)
    section=s[start:end]
    section=swap(section, 'string part = ""; bool first = true;', 'string part = "";')
    assert section.count('first ? media : null') == 2
    section=section.replace('new Message(part, first ? media : null)', 'new Message(part)')
    section=swap(section, 'first = false; part =', 'part =')
    s=s[:start]+section+s[end:]
    s=swap(s, 'try { QueueFinalRating(msg, victoryMedia); }',
        '''// Queue exactly one victory announcement, even when no media is configured.
                SendWithQueue(new Message(msg, victoryMedia) { Standalone = true });
                try { QueueFinalRating(); }''')
    s=swap(s, '                    SendWithQueue(msg, victoryMedia);\n                    var fallback',
        '                    var fallback')
    s=swap(s, '                    SendWithQueue(fallback);\n                }',
        '                    SendWithQueue(new Message(fallback) { Standalone = true });\n                }')
    return s
edit('Werewolf Node/Werewolf.cs', split_victory_rating)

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
