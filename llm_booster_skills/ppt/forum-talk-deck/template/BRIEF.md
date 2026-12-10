# Brief: <talk title>

Every agent that builds a page reads this file first. Fill every line; write `待补` where you do not know yet.

## Talk

- **Title:** <short, memorable; at most ~24 characters on the cover>
- **Subtitle:** <the workload, the method, the hardware>
- **Event, date, slot:** <ROCm Forum, YYYY-MM-DD, 20 min + Q&A>
- **Speaker:** <name, team>
- **Public talk:** yes. Nothing private on a page or in the notes (see "Sources").

## Audience

<who they are, what they already know (e.g. KV cache, prefill / decode, TP), what they have never seen>

## Message

<the one sentence they should remember>

Story arc, one line per chapter:

1. <what the workload looks like>
2. <why it is hard: the challenges>
3. <what we built: the techniques, by family>
4. <the measured result>

Families (one colour each, set `SECTIONS` in kit/style.py): <Memory = green, Scheduling = amber, Compute = cyan>

## Vocabulary

| Term | Use it for | Do not use it for |
| --- | --- | --- |
| <generic adjective, e.g. agentic> | <the workload in general> | <the benchmark> |
| <benchmark name> | <its dashboard and results> | <the workload in general> |
| <recipe / doc> | called by its heading | its file name (URL only) |

## Hardware and software

<GPU, count per node, engine and version, libraries, model and precision, recipe>

## Numbers we may show

| Number | Meaning | Source (public URL) | Measured / derived |
| --- | --- | --- | --- |
| | | | |

## Sources

Allowed (public): <upstream repos, public benchmark pages, public datasets, published blogs>

Read for facts but never cite or link: <internal drafts>

Never on a page or in the notes: private repo names and links, chat and drive links, internal branch names, home paths, unreleased commit ids, internal prompts or scripts. Add the talk's own internal names to `PRIVATE` in merge.py.

## Design rules

The page rules in ../SKILL.md ("Page", "Style"): one message per page, title ≤ 60 characters at 28 pt, a visual on ≥ 60 % of the content area, ≤ ~35 words of body, body ≥ 18 pt, labels ≥ 12 pt, one caveat in the 11 pt source line, the colour semantics, native charts, Chinese notes ending with `Sources:`.

## For each page agent

- Own only `slides/<id>/`. Do not edit `kit/`; put extra helpers in your builder.
- Loop: `python3 build.py` → read `<id>_p1.png` → fix overlap, overflow, wrapping, empty areas → again (2–4 rounds).
- Reply in at most 150 words: the files, what the page shows, numbers you derived or could not verify, open decisions for the owner.
