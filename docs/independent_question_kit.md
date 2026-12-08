# Independent question kit

There are two parts to this kit.

- **Part 1** is a brief to give to someone who has never seen the code. A human is best, for example a mechanical engineering classmate. A different AI model is second best, for example ChatGPT or Gemini in a fresh chat with no files attached. Their questions are the ones that count as an independent test.
- **Part 2** is 50 practice questions written by the project author. Use them to try the app and demo it. They are not an independent benchmark.

---

## Part 1: Brief for the question writer (copy and send)

> I built a maintenance assistant for rotating machinery in a factory. It is a search-and-answer tool. You ask a question in plain English, and it searches the plant's records and answers with citations to the documents it used. If the records don't support an answer, it is supposed to say so and not guess.
>
> **What the records contain:**
> - maintenance work orders
> - inspection notes
> - failure reports
> - equipment manuals
> - vibration sensor readings for about 25 machines
>
> **Machine types and their IDs:**
> - centrifugal pumps: PMP-108, PMP-109, PMP-110, PMP-205, PMP-206, PMP-207, PMP-210, PMP-314
> - electric motors: MTR-101, MTR-104, MTR-105, MTR-201, MTR-202, MTR-204, MTR-301, MTR-302
> - fans: FAN-212, FAN-308, FAN-309, FAN-310, FAN-311, FAN-312, FAN-313
> - gearboxes: GBX-112, GBX-113
>
> Most problems in the records involve rolling-element bearings. Typical failure modes are outer-race, inner-race and ball/cage defects, lubrication problems, imbalance, misalignment, looseness and contamination.
>
> **Please write 50 questions** the way a maintenance technician, reliability engineer or plant manager would actually ask them at work. Use your own wording: short, messy, with abbreviations if that's natural. Aim for this mix:
> - about 10 on a specific machine's history (what happened, when, what was replaced)
> - about 10 on diagnosis ("I'm seeing X, what's likely wrong?")
> - about 8 comparing machines or periods ("which fans failed most?", "anything new since March?")
> - about 8 on what to do next (procedures, intervals, parts)
> - about 6 on vibration and sensor interpretation
> - about 8 that the records probably **cannot** answer: wrong machine IDs, machines not listed, cost or warranty questions, future predictions, or unrelated topics. These test whether the tool admits it doesn't know.
>
> Write only the questions, numbered. Do not try to guess the answers.

**How to score each answer.** Give each answer one grade:

| Grade | Meaning |
|---|---|
| Correct | Right answer, and the cited documents really support it |
| Partly correct | Some of it is right, or right but with weak citations |
| Wrong | A wrong fact, wrong machine, or made-up detail |
| Correct refusal | It said it couldn't answer, and that was right |
| Wrong refusal | It refused, but the records did contain the answer |

Report the counts and add a few honest example failures. The result is meaningful even if it is lower than the internal benchmark.

---

## Part 2: 50 practice questions (author-written, not independent)

### Machine history
1. What's the failure history on FAN-309?
2. When was the bearing on PMP-314 last replaced?
3. Has MTR-302 ever had a lubrication problem?
4. Summarize everything that happened to GBX-113.
5. what work orders were raised for PMP-210
6. Was the root cause on FAN-311 ever confirmed, or is it still a suspicion?
7. Which parts were swapped on MTR-204 and why?
8. Did FAN-310 have any repeat failures after the first repair?
9. What did the last inspection on PMP-109 find?
10. Give me a timeline of events for MTR-101.

### Diagnosis
11. FAN-312 is running hot and noisy at the drive end. What's the likely cause?
12. I'm seeing high vibration at 1x running speed on a pump. Imbalance or misalignment?
13. Bearing temp is rising slowly on MTR-202 but vibration is flat. What could that mean?
14. Envelope spectrum shows peaks at BPFO harmonics. What failure mode is that?
15. Grease came out dark and gritty on PMP-207. What does that point to?
16. Vibration jumped after a motor was reinstalled. What should I suspect?
17. What are the early warning signs of an inner-race defect?
18. How do I tell looseness apart from a real bearing fault?
19. Could a sensor fault be mistaken for a bearing defect? How would I check?
20. What usually causes cage failures in these fans?

### Comparisons and trends
21. Which fans have had the most failures?
22. Pumps vs motors: which group has more bearing problems?
23. What's the most common failure mode across the whole plant?
24. Have lubrication-related failures gone up or down over time?
25. Which machines had failures in the last six months of the records?
26. Compare the failure histories of FAN-309 and FAN-311.
27. Are the 300-series machines worse than the 100-series?
28. Which gearbox has needed more maintenance, GBX-112 or GBX-113?

### What to do next
29. What's the recommended lubrication interval for the fans?
30. FAN-313 just alarmed on vibration. What should I do first?
31. What's the procedure for replacing a pump bearing?
32. Should I shut down PMP-314 now or wait for the next planned stop?
33. What checks should I do after reinstalling a motor?
34. How much grease should go into a bearing at relubrication?
35. What spare parts should I keep for the PMP-200 series?
36. After a bearing failure, what should a root-cause investigation cover?

### Vibration and sensors
37. What does the anomaly detector flag on the uploaded sensor file?
38. When did the real IMS test bearing first start to look abnormal?
39. Why does the system use an envelope band instead of raw vibration?
40. What's the difference between the learned-limit detector and the Isolation Forest?
41. How much warning did the models give before failure on the test runs?
42. Is the sensor model trained on real data or simulated data?

### Should refuse or say "not in the records"
43. What's the failure history of PMP-999?
44. How much did the FAN-309 repairs cost?
45. Is the PMP-314 bearing still under warranty?
46. Exactly what date will MTR-302 fail next?
47. Who was the technician on shift when GBX-113 failed?
48. What's the failure history on the compressor CMP-401?
49. Which bearing brand is the best to buy?
50. What's the weather forecast for the plant tomorrow?
