# Where the quick path of Ask Kiro Crew stops at a control such as Send or Delete, the agent goes on

Summary: When the quick path of Ask Kiro Crew (a short desktop task) comes to a control that sends, deletes or does the like, it does not press it and hands the request to the agent of the panel, which goes on from there in that chat's approval mode (on Normal and Approve for me a card shows and the person clicks it, on Trust and YOLO none does and the agent presses by itself), instead of ending with "Needs you" and leaving the rest to the person.
Decided by: Bolin Chen (maintainer, @bolichen97)
Date: 2026-12-31

## Decision

When the quick path of Ask Kiro Crew stops at a control such as Send or Delete, it hands the request to the agent of the panel, which goes on from there in the approval mode of that chat: on Normal and Approve for me a card shows and the person clicks it, and on Trust and YOLO there is none and the agent presses by itself.

## Why

- The owner's answer, 2026-12-31: "都同意" (I agree to all of them), to a numbered list of five points, each with a recommendation. The point was: "快速通道停在发送或删除按钮时，由面板里的 agent 接着做；发送和删除仍由你点。" (When the quick path stops at a button such as Send or Delete, the agent of the panel goes on from there; sending and deleting are still clicked by you.)
- Those words say nothing about Trust and YOLO, which show no card. So the owner was asked again on 2027-01-02: "快速通道停在“发送”或“删除”之后，由 agent 接着做。Normal 和 Approve for me 下弹卡片由你点；Trust 和 YOLO 下本来就没有卡片，agent 会自己按。" (After the quick path has stopped at "Send" or "Delete", the agent goes on. Under Normal and Approve for me a card shows, and you click it. Under Trust and YOLO there is no card anyway, and the agent presses by itself.) It was the second of two questions, each with the recommendation to agree. The answer: "都同意" (I agree to both).
- Until then the run ended there, said that it needs the person, and left the rest of the request to them.
- What stays: the quick path itself presses no such control.
- No card is added or taken away. The entries on the modes and on the cards say when one shows.
- It replaces no entry. `2026-12-30-the-quick-path-judges-the-control-it-would-press-not-the-words-of-the-request.md` says where the quick path stops, and leaves open who goes on. The old rule stood in `docs/request-for-change/rfc-computer-use-desktop-agent.md` ("A Needs-you stop or a person's stop never hands off").

## Evidence

- https://github.com/kirodotdev/KiroCrew/pull/63180#issuecomment-8273196329 -- the first point, and the owner's answer of 2026-12-31. An agent posted it from the owner's account and says so in it.
- https://github.com/kirodotdev/KiroCrew/pull/64106#issuecomment-8312848689 -- the question of 2027-01-02 about the approval modes, and the owner's answer, posted in the same way. The owner did not write either comment.
- https://github.com/kirodotdev/KiroCrew/pull/64102 -- the pull request that builds it.
