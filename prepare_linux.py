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
