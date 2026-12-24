# Test report
- Pinned upstream fetched locally and patch applied in a fresh git worktree: PASS.
- Linux build projects and SQL extraction/seed generation: PASS.
- .NET SDK 8.0.428 Linux build, net472:
  - Control: PASS, 45 warnings, 0 errors
  - Node: PASS, 2 warnings, 0 errors
  - DbInit: PASS, 0 warnings, 0 errors
- 55 static regression assertions passed (see static-test-output.txt): locale keys and placeholders, 5 variants for 68 game events, topic identification/routing/callback guards, ordinary groups, direct messages, TCP secret and local binding.
- Shell syntax check: PASS. Railway JSON parsed successfully.
- Package audit warnings: high severity DotNetZip 1.16.0 and System.Text.RegularExpressions 4.3.0; moderate severity log4net 2.0.14. See NuGet audit during build; these are inherited packages. Do not run as a public bot until dependencies are remediated and retested.
- NOT TESTED: Docker image build/runtime, SQL schema execution/initialization, Mono runtime, Railway networking/persistence, live Telegram API, full gameplay/concurrency, forum isolation in a real group, old dashboard/website/updater functions, stickers/animations. Builds are not evidence of runtime success.
- Decisions: maintain original EF/SQL Server and role logic; Mono Linux host instead of rewriting; single supervised Control+Node; no public port; no automatic Windows updater/node scaling; no external original group destinations; media optional. SQL Server licensing and hosting costs are not included.

## Dead mute update
- Fresh patch application after Iraqi/topics patch: PASS.
- New Control and Node Linux net472 builds: 0 compilation errors (inherited NuGet warnings remain).
- 15 simulated checks using actual DeadMute code and a fake Telegram Bot API; see mute-test-output.txt. These include real restrictChatMember payload with independent granular permissions, finite lease, section notices, admin exemption, invalid and valid button authorization, no re-mute on manual lift, retention through temporary alive state, release when game ends, protection of existing restrictions, ordinary supergroup support, and refusal to fake mute basic groups.
- Existing 55 static checks: PASS after the additional patch.
- Not tested: actual Telegram requests, real game timing/concurrency, Telegram API flood limits, GUI, deployment. Actual basic groups cannot restrict members. Runtime/API failure leaves a bounded 150-second lease. Large concurrent games may delay moderation requests. Bot API has no atomic compare-and-release, so simultaneous external admin moderation can theoretically race.
- To run mock tests after applying both patches: dotnet run --project tests/DeadMuteTests.csproj -p:DeadMuteSource="/absolute/path/to/checkout/Werewolf for Telegram/Werewolf Control/Helpers/DeadMute.cs"
