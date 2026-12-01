# Security policy

Context Passport handles potentially sensitive transcripts and Git changes. Treat generated handoffs as private until you review them.

Version 0.1 is an early release. Redaction is a best-effort convenience, not a guarantee that data is safe to share. See [the privacy model](docs/PRIVACY.md).

## Reporting

Use GitHub's **Security → Report a vulnerability** on this repository when private reporting is available. If that control is unavailable, open an issue with only a request for a private contact method. Do not include secrets, private exports, or exploit payloads containing real data in a public issue.

A report should include the affected version, operating system, a minimal synthetic reproduction, and impact. Do not use this tool to test repositories or data you are not authorized to access.

No response-time SLA or paid audit is claimed.

## What 0.2 adds

- `context-passport security-check FILE` runs the credential-shape patterns and
  advisory prompt-injection heuristics over a transcript or an existing passport
  and prints a report. It is read-only and best-effort by design.
- `create` records *advisory* prompt-injection review candidates found in
  imported transcripts. Findings are review candidates, not verdicts: transcripts
  legitimately discuss attacks, and quoting an instruction is not obeying one.
  Context Passport never executes transcript content regardless.
- The MCP server (optional) redacts tool output with the same engine before it
  leaves the process.

The honest limitation is unchanged: pattern scanning cannot guarantee that every
secret is caught, and a clean report never proves absence of secrets. Review
exports before sharing.
