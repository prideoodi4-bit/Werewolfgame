using System;
using System.Data;
using System.Data.SqlClient;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using System.Threading;

internal static class DbInit
{
    // This initializer is intended for a newly provisioned, empty hosted SQL Server database.
    // No CREATE DATABASE, DROP, DELETE or database-name switch. The connection selects its database.
    static object Scalar(SqlConnection c, SqlTransaction tx, string sql)
    {
        using (var cmd = new SqlCommand(sql,c,tx)) { cmd.CommandTimeout=180; return cmd.ExecuteScalar(); }
    }
    static void Run(SqlConnection c, SqlTransaction tx, string sql)
    {
        using (var cmd = new SqlCommand(sql,c,tx)) { cmd.CommandTimeout=180; cmd.ExecuteNonQuery(); }
    }
    static string[] Batches(string sql)
    {
        // Strip only the two original scripts' database-selection line.
        sql = Regex.Replace(sql, @"^[ \t]*USE[ \t]+\[werewolf\][ \t]*;?[ \t]*\r?$", "", RegexOptions.Multiline | RegexOptions.IgnoreCase);
        return Regex.Split(sql, @"^[ \t]*GO[ \t]*(?:--[^\r\n]*)?\r?$", RegexOptions.Multiline | RegexOptions.IgnoreCase)
            .Where(b => !string.IsNullOrWhiteSpace(b))
            // SQL Management Studio view-diagram metadata is not required by the game.
            .Where(b => !Regex.IsMatch(b, @"^\s*EXEC\s+sys\.sp_addextendedproperty\s+@name=N'MS_Diagram", RegexOptions.IgnoreCase))
            .ToArray();
    }
    static void Script(SqlConnection c, SqlTransaction tx, string path)
    {
        var batches=Batches(File.ReadAllText(path));
        for(int i=0;i<batches.Length;i++)
        {
            try { Run(c,tx,batches[i]); }
            catch(SqlException e) {
                Console.Error.WriteLine("Schema batch "+(i+1)+" of "+batches.Length+" failed (SQL error "+e.Number+", line "+e.LineNumber+")");
                throw;
            }
        }
    }
    static bool IsReady(SqlConnection c, SqlTransaction tx)
    {
        return Convert.ToInt32(Scalar(c,tx,
          "SELECT CASE WHEN OBJECT_ID(N'db_owner.GlobalBan',N'U') IS NOT NULL AND OBJECT_ID(N'dbo.Language',N'U') IS NOT NULL AND OBJECT_ID(N'dbo.KillMethod',N'U') IS NOT NULL AND OBJECT_ID(N'dbo.Group',N'U') IS NOT NULL AND OBJECT_ID(N'dbo.Player',N'U') IS NOT NULL AND OBJECT_ID(N'dbo.Game',N'U') IS NOT NULL THEN 1 ELSE 0 END"))==1;
    }
    static void Initialize(SqlConnection c)
    {
        using(var tx=c.BeginTransaction(IsolationLevel.Serializable))
        {
            try
            {
                if(Convert.ToInt32(Scalar(c,tx,"SELECT CASE WHEN OBJECT_ID(N'dbo.WW_RailwayInitialized',N'U') IS NOT NULL THEN 1 ELSE 0 END"))==1)
                {
                    if(!IsReady(c,tx)) throw new InvalidOperationException("Initialization marker exists but required tables are missing.");
                    tx.Commit(); return;
                }
                int count=Convert.ToInt32(Scalar(c,tx,"SELECT COUNT(*) FROM sys.objects WHERE is_ms_shipped=0 AND type IN ('U','V','P','PC','FN','IF','TF','FS','FT','SN','TR','SO')"));
                if(count!=0) throw new InvalidOperationException("Database contains existing objects. Refusing to initialize. Use a new, empty dedicated database.");
                Console.WriteLine("Initializing existing empty hosted database");
                Script(c,tx,"/app/railway-schema.sql");
                Script(c,tx,"/app/register_iraqi.sql");
                if(!IsReady(c,tx)) throw new InvalidOperationException("Required SQL tables missing after schema import.");
                Run(c,tx,"CREATE TABLE dbo.WW_RailwayInitialized (Ready bit NOT NULL); INSERT dbo.WW_RailwayInitialized VALUES (1)");
                tx.Commit();
                Console.WriteLine("Database schema initialized successfully");
            }
            catch
            {
                try { tx.Rollback(); } catch { }
                throw;
            }
        }
    }
    static int Main()
    {
        try
        {
            var raw=Environment.GetEnvironmentVariable("WW_SQL_CONNECTION");
            var target=new SqlConnectionStringBuilder(raw);
            if(string.IsNullOrWhiteSpace(target.InitialCatalog) ||
                new[]{"master","model","msdb","tempdb","distribution"}.Any(n=>string.Equals(n,target.InitialCatalog,StringComparison.OrdinalIgnoreCase)))
                throw new InvalidOperationException("WW_SQL_CONNECTION must name your new dedicated database, not a system database.");
            bool init=Environment.GetEnvironmentVariable("WW_INIT_DB")=="1";
            using(var c=new SqlConnection(target.ConnectionString))
            {
                // Retry only connection opening; never replay an uncertain schema transaction.
                for(int i=0;;i++)
                {
                    try { c.Open(); break; }
                    catch(SqlException e)
                    {
                        if(i>=5 || (e.Number!=53 && e.Number!=-1 && e.Number!=2 && e.Number!=4060 && e.Number!=-2)) throw;
                        Console.Error.WriteLine("Database connection not ready; retrying");
                        Thread.Sleep(5000);
                    }
                }
                if(init) Initialize(c);
                else if(!IsReady(c,null)) throw new InvalidOperationException("Required SQL tables missing. On a new empty dedicated database, set WW_INIT_DB=1.");
            }
            Console.WriteLine("Database connection succeeded");
            return 0;
        }
        catch(Exception e)
        {
            // Never print the connection string, credentials, SQL text or arbitrary provider error details.
            Console.Error.WriteLine("Database initialization failed: "+e.GetType().Name+" "+(e is SqlException ? "SQL error "+((SqlException)e).Number : e is InvalidOperationException ? e.Message : ""));
            return 1;
        }
    }
}
