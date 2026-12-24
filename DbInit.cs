using System;
using System.Data.SqlClient;
using System.IO;
using System.Text.RegularExpressions;
using System.Threading;

internal static class DbInit {
    static void Run(SqlConnection c, string sql) {
        using (var cmd = new SqlCommand(sql,c)) { cmd.CommandTimeout=180; cmd.ExecuteNonQuery(); }
    }
    static void Script(SqlConnection c, string path) {
        foreach (string b in Regex.Split(File.ReadAllText(path), @"^\s*GO\s*(?:--.*)?$", RegexOptions.Multiline|RegexOptions.IgnoreCase))
            if (!string.IsNullOrWhiteSpace(b)) Run(c,b);
    }
    static int Main() {
        try {
            var raw = Environment.GetEnvironmentVariable("WW_SQL_CONNECTION");
            var target = new SqlConnectionStringBuilder(raw);
            if (!string.Equals(target.InitialCatalog,"werewolf",StringComparison.OrdinalIgnoreCase)) throw new InvalidOperationException("Database must be named werewolf");
            bool init = Environment.GetEnvironmentVariable("WW_INIT_DB")=="1";
            var master = new SqlConnectionStringBuilder(raw); master.InitialCatalog="master";
            for(int i=0;i<30;i++) {
                try {
                    using(var c=new SqlConnection(init?master.ConnectionString:target.ConnectionString)) {
                        c.Open();
                        if(init) {
                            bool exists;
                            using(var q=new SqlCommand("SELECT DB_ID(N'werewolf')",c)) exists=q.ExecuteScalar()!=DBNull.Value;
                            if(!exists) {
                                Console.WriteLine("Creating fresh database");
                                Run(c,"CREATE DATABASE [werewolf]");
                                Script(c,"/app/railway-schema.sql");
                                Script(c,"/app/register_iraqi.sql");
                                Run(c,"CREATE TABLE dbo.WW_RailwayInitialized (Ready bit NOT NULL); INSERT dbo.WW_RailwayInitialized VALUES (1)");
                            } else {
                                c.ChangeDatabase("werewolf");
                                using(var q=new SqlCommand("SELECT OBJECT_ID(N'dbo.WW_RailwayInitialized')",c))
                                    if(q.ExecuteScalar()==DBNull.Value) throw new InvalidOperationException("Existing database not initialized by this kit. Refusing to modify it. Restore/import manually and disable WW_INIT_DB.");
                            }
                        } else {
                            using(var q=new SqlCommand("SELECT CASE WHEN OBJECT_ID(N'db_owner.GlobalBan') IS NOT NULL AND OBJECT_ID(N'dbo.Language') IS NOT NULL AND OBJECT_ID(N'dbo.KillMethod') IS NOT NULL THEN 1 ELSE 0 END",c)) { if(Convert.ToInt32(q.ExecuteScalar())!=1) throw new InvalidOperationException("Required SQL tables missing"); }
                        }
                    }
                    Console.WriteLine("Database connection succeeded"); return 0;
                } catch(SqlException e) {
                    // Retry connection only; never repeat a partially executed schema.
                    if(e.Number!=53 && e.Number!=-1 && e.Number!=2 && e.Number!=4060 && e.Number!=-2) throw;
                    if(i==29) throw;
                    Console.Error.WriteLine("Database not reachable; retrying"); Thread.Sleep(5000);
                }
            }
            return 1;
        } catch(Exception e) {
            Console.Error.WriteLine("Database initialization failed: "+e.GetType().Name+" "+(e is SqlException ? "SQL error "+((SqlException)e).Number : e is InvalidOperationException ? e.Message : ""));
            return 1;
        }
    }
}
