<#
.SYNOPSIS
    AI-DLC Stop hook — hard-enforce the independent LLM-as-Judge.
.DESCRIPTION
    Fires when the main agent tries to end its turn. If the AI-DLC state shows the
    "Build and Test" stage is COMPLETE but the build-and-test summary does NOT contain
    an independent verdict from the `llm-as-judge-for-aidlc` subagent, the hook BLOCKS
    the stop (exit 2) and tells the model to run the judge before presenting Gate 4.

    Fail-open: any unexpected error exits 0 (allow) so a broken hook never bricks a
    session. Narrowly scoped: does nothing unless this is an AI-DLC project whose
    Build & Test stage is already marked complete.
.NOTES
    Wired via .claude/settings.json -> hooks.Stop. Reads the hook payload (JSON) from
    stdin; uses its `cwd` to locate aidlc-docs/.
#>
[CmdletBinding()]
param()

try {
    # --- Read hook payload from stdin ---
    $raw = [Console]::In.ReadToEnd()
    $cwd = (Get-Location).Path
    $stopActive = $false
    if ($raw) {
        try {
            $payload = $raw | ConvertFrom-Json
            if ($payload.cwd) { $cwd = [string]$payload.cwd }
            if ($null -ne $payload.stop_hook_active) { $stopActive = [bool]$payload.stop_hook_active }
        } catch { }
    }

    $statePath   = Join-Path $cwd 'aidlc-docs\aidlc-state.md'
    $summaryPath = Join-Path $cwd 'aidlc-docs\construction\build-and-test\build-and-test-summary.md'

    # Not an AI-DLC project (or no state yet) -> nothing to enforce.
    if (-not (Test-Path $statePath)) { exit 0 }

    $state = Get-Content $statePath -Raw -ErrorAction Stop

    # Is the Build and Test stage marked complete?
    $btComplete = $false
    foreach ($line in ($state -split "`n")) {
        if ($line -imatch 'build\s*and\s*test') {
            if ($line -imatch 'COMPLETE' -or $line -imatch '\[x\]') { $btComplete = $true; break }
        }
    }
    # Build & Test not finished yet -> allow stop, nothing to check.
    if (-not $btComplete) { exit 0 }

    # Build & Test is complete: require an independent judge verdict in the summary.
    $hasVerdict = $false
    if (Test-Path $summaryPath) {
        $summary = Get-Content $summaryPath -Raw -ErrorAction Stop
        $namedJudge = $summary -imatch 'llm-as-judge-for-aidlc'
        $hasScore   = ($summary -imatch 'VERDICT') -or ($summary -imatch 'final\s*total') -or ($summary -imatch '(?im)^\s*total\s*:')
        if ($namedJudge -and $hasScore) { $hasVerdict = $true }
    }

    if ($hasVerdict) { exit 0 }   # judge ran and was recorded -> allow stop.

    # --- BLOCK: Build & Test complete but no independent judge verdict recorded ---
    $reason = @'
[AI-DLC GATE GUARD] Build & Test is marked COMPLETE but the build-and-test summary has
no independent LLM-as-Judge verdict. You must NOT self-grade the code or present Gate 4.

Do this before stopping:
1. Invoke the Opus subagent `llm-as-judge-for-aidlc` (Agent/Task tool,
   subagent_type: "llm-as-judge-for-aidlc"), passing the changed files,
   aidlc-docs/inception/requirements/requirements.md, and the latest test results.
2. Run the score>=75 / max-5-iteration loop: the subagent judges, YOU apply its fixes.
3. Record the result in aidlc-docs/construction/build-and-test/build-and-test-summary.md,
   including a line naming the judge, e.g.:
   "Judge: llm-as-judge-for-aidlc (independent Opus subagent) - final total: NN/100 - pass: true"
   and the per-iteration VERDICT scores.
Then finish. (To bypass this guard, the user can disable the Stop hook in .claude/settings.json.)
'@
    [Console]::Error.WriteLine($reason)
    exit 2
}
catch {
    # Fail-open: never block a session because the guard itself errored.
    exit 0
}
