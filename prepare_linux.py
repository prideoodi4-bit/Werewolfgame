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
