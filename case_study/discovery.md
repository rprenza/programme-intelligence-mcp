# Discovery

Questions for the first meeting with a contractor. The people I want in the room are the planning lead and the project director. The aim is to find one workflow that is worth doing, safe to do and possible to measure.

## Planning lead

### Users and current workflow
1. Show me the last revision you compared. What did you open first?
2. Who does the comparison, and who checks it?
3. Which tools do you use: P6, Asta, MS Project, Excel? What do you export, and in which format?
4. How long does it take, from receiving the revision to sending the report?
5. Which step do you like least? Which step goes wrong most often?

### Data
6. Do activity ids stay the same between revisions? What happens when the contractor changes them?
7. How good is the logic? How many open ends or broken links do you expect to see?
8. Where do the causes of delay live: site reports, emails, meetings, or in people's heads?
9. Do you use working calendars? Do you report slips in working days or calendar days?

### Trust
10. When did a wrong number last reach the client? What did it cost?
11. What would you need to see before you put your name on a report that an agent drafted?

## Project director

### Outcome
12. What do you decide from this report? What would you do earlier if you had it sooner?
13. How many early warnings were late last year? What did that cost?
14. If this works, what is different in three months?

### Decision
15. Who approves a new tool that reads project data? Who can stop it?
16. Is there a budget, or do we need to prove the value first?
17. What else did you try? Why did it stop?

## IT and security

18. May programme data leave your network? Is there a client or contract rule about this?
19. Who may see what? For example, may a subcontractor see another subcontractor's float?
20. Which identity system do you use? Is a bearer token enough for a pilot? What do you need for production?
21. What must be logged, for how long, and who reads the log?
22. May an agent create documents or email drafts? May it ever send one?

## Success measures

Agree on these before the pilot. Measure the current state first.

| Measure | Today | Target | How to measure |
|---|---|---|---|
| Time from revision to report | [[ask the planning lead]] | [[agree]] | Timestamps |
| Wrong figures per report | [[ask the planning lead]] | 0 | Check against the engine |
| Figures with a source | [[ask the planning lead]] | 100% | `verify_citations` |
| Days from slip to early warning | [[ask the project director]] | [[agree]] | Notice dates |
| Cost per report | [[ask]] | [[agree]] | Credits and hours |

## When I would say no

- Activity ids change in every revision, and nobody can map them.
- Nobody will review the output.
- The customer wants the agent to send contract notices alone.
- The team makes one small programme update a quarter. The work costs less than the setup.
- The real problem is that site progress is not recorded. An agent cannot fix missing data.

## After the meeting

I send one page: the workflow in their words, the one step to start with, the data I need, who approves, and the measure that decides if we go on.
