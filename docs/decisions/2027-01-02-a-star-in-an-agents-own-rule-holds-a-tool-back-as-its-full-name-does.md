# A star in an agent's own rule holds a tool back as the tool's full name does

Summary: When an agent's own permission rules hold a tool back with a star, such as `*send_message` in an `exclude` or an `ask` for `*`, a person gets the approval card before that tool runs, in the same modes and as often as when the rule has the tool's full name; it is the same card and no new kind, and a rule with another wildcard (`?`, brackets, braces) shows no card that it did not show.
Decided by: Bolin Chen (maintainer, @bolichen97)
Date: 2027-01-02

## Decision

When an agent's own permission rules hold a tool back with a `*`, Kiro Crew shows a person the approval card before that tool runs and does not answer for them, as it does when the rule has the tool's full name.

- Which calls: on Kiro Agent, the calls that Kiro Crew answered although such a rule holds them back. These are its own tools that send or record (`send_message`, `session_send`, `session_broadcast`, `session_ledger_record`, `work_report`, `work_ledger_record`, `work_ask_record`, `work_ledger_rebuild`) and each MCP tool that a PreToolUse hook of the agent watches.
- In which mode and how often: as with the full name. On Normal each call asks, unless the person has allowed that tool for good. Under Trust and YOLO none does ([entry of 2026-12-21](2026-12-21-trust-asks-once-a-session-and-yolo-asks-only-for-the-held-class-in-every-session.md)).
- Only the star: a rule with a `?`, brackets, braces or `!` shows no card that it did not show.

Not decided here: the card of the AWS access tool. Every chat has it by the [entry of 2026-11-27](2026-11-27-kiro-crew-hands-a-chat-aws-credentials-only-after-a-person-confirms-the-account-and-role.md). An agent with an `allow` for `*` did not get it, and its call was refused with no question.

## Why

- The owner was asked, on 2027-01-02: "agent 自己的规则用 `*`（例如 `*send_message`）拦住一个工具时，和写全名一样，先弹卡片再调用。" (When an agent's own rule holds a tool back with a `*`, for example `*send_message`, a card shows before the call, as it does when the rule has the full name.) It was the first of two questions, each with the recommendation to agree. The answer: "都同意" (I agree to both).
- Told with it the same morning: under Trust and YOLO no card shows.
- The owner was asked about the point as it is quoted here. Which calls it reaches and that other wildcards stay as they are come from the design, and each of them only narrows it.
- Only the owner adds a card or shows one more often ([entry of 2026-12-22](2026-12-22-only-the-owner-adds-an-approval-card.md)), and a person now sees this card where Kiro Crew answered before.

## Evidence

- https://github.com/kirodotdev/KiroCrew/pull/64063#issuecomment-8312848374 -- the question and the owner's answer. An agent posted this record from the owner's account and says so in it; the owner did not write the comment.
- https://github.com/kirodotdev/KiroCrew/pull/64063 -- the change that does this.
