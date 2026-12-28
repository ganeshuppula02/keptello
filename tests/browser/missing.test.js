// What a new version of an answer lost or changed (extension/missing.js), run in Node.
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const ctx = vm.createContext({});
vm.runInContext(fs.readFileSync(path.join(__dirname, "../../extension/missing.js"), "utf8"), ctx);
const missing = (...a) => { const r = ctx.keptelloMissing(...a); return r && JSON.parse(JSON.stringify(r)); };

let checks = 0;
function ok(name, fn) {
  try { fn(); } catch (e) { console.error(`not ok - ${name}\n${e.message}`); process.exit(1); }
  checks++;
  console.log(`ok - ${name}`);
}
const texts = (r, kind) => r.gone.filter((g) => g.kind === kind).map((g) => g.text);
const NOTHING = { gone: [], changed: [], cut: [] };
const silent = (name, a, b, asked) => ok(`silent: ${name}`, () => assert.deepEqual(missing(a, b, asked), NOTHING));
/** Replace, and be sure there was something to replace. */
const swap = (text, ...pairs) => pairs.reduce((t, [a, b]) => { assert(t.includes(a), `fixture has no "${a}"`); return t.replaceAll(a, b); }, text);

const TRIP = `# Goa trip plan

A relaxed five day trip for two people, leaving Mumbai on 12 March 2026 and coming back on 17 March 2026.

## Budget

| Item | Cost | Notes |
|---|---|---|
| Flights | ₹18,000 | Return, two people |
| Hotel | ₹22,500 | Beach side in Candolim |
| Scooter rental | ₹2,400 | Helmet included |
| Food | ₹9,000 | Mostly shacks and thalis |

The total budget for the trip is ₹51,900 and we keep 10% aside for emergencies.

## Things to do

- Visit Fort Aguada before sunset and walk down to the lighthouse
- Take the ferry to Divar island, about 12 km from Panjim
- Book the spice farm tour at https://www.goaspice.example/tours?utm_source=chat

## Risks

- Heavy traffic near Baga during weekends may delay airport transfers
- Monsoon ferries sometimes stop, so carry cash and offline maps

Questions go to ravi@travel.example before the end of February.`;

const PLAN = `# Business plan: Chai Cart

## Summary

We open three tea carts near office parks in Pune. Each cart serves 180 cups a day at an average price of ₹25.

## Money

- Start-up cost: ₹3,50,000
- Monthly rent: ₹12,000
- Staff salaries: ₹54,000 per month
- Gross margin: 62%

We expect to break even after 9 months, and to reach a yearly revenue of ₹1.2 crore by the end of 2028.

## Marketing

Hand out 5,000 flyers in the first week, offer a loyalty card and partner with local bakeries for breakfast combos.

## Milestones

- Licence from the municipality: 15 January 2027
- First cart opens: 1 March 2027`;

const CODE = `Here is the script. It reads the sales file, cleans it and writes a report for each region.

\`\`\`python
import csv
from collections import defaultdict

MAX_ROWS = 5000

class ReportError(Exception):
    pass

def load_sales(path):
    with open(path) as f:
        return list(csv.DictReader(f))[:MAX_ROWS]

def clean_rows(rows):
    return [r for r in rows if r["amount"] and float(r["amount"]) > 0]

def group_by_region(rows):
    totals = defaultdict(float)
    for r in rows:
        totals[r["region"]] += float(r["amount"])
    return totals

def write_report(totals, path):
    with open(path, "w") as f:
        for region, total in sorted(totals.items()):
            f.write(f"{region}: {total:.2f}\\n")

if __name__ == "__main__":
    write_report(group_by_region(clean_rows(load_sales("sales.csv"))), "report.txt")
\`\`\`

Run it with Python 3.11 from the folder that holds the sales file.`;

const NOTES = `**Meeting notes, product team**

Attendees were Asha, Tom and Lucia. The meeting started at 10:30 am and lasted 45 minutes.

**Decisions**

1. The beta launch moves to April 20, 2026 because the payment tests are late.
2. Support hires 4 people, with a budget of $240,000 for the year.
3. The old API is switched off after 90 days.

**Action items**

- Asha: send the pricing draft (see https://docs.example.com/pricing/v2) by Friday
- Tom: fix the login bug, ticket 4821
- Lucia: collect feedback from 35 beta customers and share the findings with everyone`;

const RECIPE = `# Tomato soup

A warming soup that serves four and takes 40 minutes from start to finish.

## Ingredients

- 1 kg ripe tomatoes
- 2 tbsp olive oil
- 1 1/2 cups vegetable stock
- 200 ml cream
- 3 cloves of garlic

## Method

1. Heat the oven to 200°C and roast the tomatoes with the garlic and the oil for 25 minutes.
2. Blend everything with the stock until it is smooth.
3. Stir in the cream, season to taste and simmer gently for 5 minutes before serving with toasted bread.

## Storage

Keep leftovers in the fridge in a sealed container, or freeze portions and defrost overnight.`;

const CV = `# Priya Nair

priya.nair@mail.example | https://github.com/priyanair

## Experience

**Senior engineer, Northwind** (Jan 2021 – Mar 2025)

- Led a team of 14 engineers across two countries
- Cut the cloud bill by 32%, saving $1.4M a year
- Moved the billing system to a new platform without downtime

**Engineer, Contoso** (06/2016 – 12/2020)

- Built the search service that handles 25,000 requests per second
- Wrote the onboarding guide used by every new colleague

## Education

B.Tech in Computer Science, Pune University, 2012–2016

## Languages

English, Hindi and Malayalam, all fluent, plus conversational German from evening classes.`;

const HINDI = `# जयपुर यात्रा योजना

हम दो लोग 12 मार्च 2026 को दिल्ली से निकलेंगे और 15 मार्च 2026 को वापस आएंगे। कुल बजट ₹25,000 है।

## खर्च

- होटल: ₹9,000
- खाना: ₹6,000
- टैक्सी: ₹4,500

## घूमने की जगहें

पहले दिन आमेर किला और जल महल देखेंगे। दूसरे दिन सिटी पैलेस, जंतर मंतर और हवा महल जाएंगे। शाम को बापू बाजार में खरीदारी करेंगे और दाल बाटी चूरमा खाएंगे।

## सावधानियां

गर्मी से बचने के लिए पानी साथ रखें और टिकट पहले से ऑनलाइन बुक करें।`;

const CHINESE = `# 北京旅行计划

我们一家三口将于2026年3月12日从上海出发，乘坐高铁前往北京，全程大约需要五个小时。总预算是8,000元。

## 行程

第一天参观故宫和天安门广场，晚上在前门大街吃烤鸭。第二天去八达岭长城，建议早上七点出发，避免人多。第三天游览颐和园和圆明园。

## 费用

酒店：3,200元
门票：600元`;

// ---------------------------------------------------------------- is it a new version at all?

ok("two short texts are not compared", () => assert.equal(missing("Budget ₹500", "Budget ₹600"), null));
ok("different subjects give null", () => {
  const all = [TRIP, PLAN, CODE, NOTES, RECIPE, CV, HINDI, CHINESE];
  for (const a of all) for (const b of all) if (a !== b) assert.equal(missing(a, b), null);
});
ok("another answer to the same question is not a new version", () => assert.equal(missing(TRIP, `# Five days in Goa

If you want a slower holiday, base yourselves in the south. Palolem and Agonda are calm, and prices are lower outside the
weekend. Spend the first two days on the beach, then hire a car for ₹2,000 a day and see Old Goa, the Dudhsagar waterfall
and the Saturday night market. A couple can do all of it for about ₹45,000 without flights. Eat at family places away from
the main road, and book the bus back early because it fills up quickly around the holidays.`), null));
ok("the same text loses nothing", () => { for (const t of [TRIP, PLAN, CODE, NOTES, RECIPE, CV, HINDI, CHINESE]) assert.deepEqual(missing(t, t), NOTHING); });

// ---------------------------------------------------------------- realistic pairs with something lost

ok("trip: a changed table cell, a lost row, link, email and section", () => {
  const after = swap(TRIP, ["₹22,500", "₹19,000"], ["| Scooter rental | ₹2,400 | Helmet included |\n", ""], ["- Book the spice farm tour at https://www.goaspice.example/tours?utm_source=chat\n", ""],
    [TRIP.slice(TRIP.indexOf("## Risks"), TRIP.indexOf("Questions go")), ""], ["ravi@travel.example", "Ravi"]);
  const r = missing(TRIP, after);
  assert.deepEqual(r.changed, [{ kind: "number", from: "₹22,500", to: "₹19,000" }]);
  assert.deepEqual(texts(r, "number"), ["₹2,400"]);
  assert.deepEqual(texts(r, "link"), ["https://www.goaspice.example/tours?utm_source=chat"]);
  assert.deepEqual(texts(r, "email"), ["ravi@travel.example"]);
  assert.deepEqual(texts(r, "heading"), ["Risks"]);
  assert.deepEqual(texts(r, "row"), ["Scooter rental"]);
});
ok("trip: a changed date", () => assert.deepEqual(missing(TRIP, swap(TRIP, ["17 March 2026", "18 March 2026"])),
  { ...NOTHING, changed: [{ kind: "date", from: "17 March 2026", to: "18 March 2026" }] }));
ok("trip: a changed value found again after table to list", () => {
  const after = swap(TRIP, [TRIP.slice(TRIP.indexOf("| Item"), TRIP.indexOf("The total")), "- Flights: ₹18,000\n- Hotel: ₹22,500\n- Scooter rental: ₹2,400\n- Food: ₹9,000\n\n"], ["₹51,900", "₹50,000"]);
  assert.deepEqual(missing(TRIP, after), { ...NOTHING, changed: [{ kind: "number", from: "₹51,900", to: "₹50,000" }] });
});
ok("business plan: changed label value, lost percentage and milestone", () => {
  const r = missing(PLAN, swap(PLAN, ["₹12,000", "₹15,000"], ["- Gross margin: 62%\n", ""], ["- Licence from the municipality: 15 January 2027\n", ""]));
  assert.deepEqual(r.changed, [{ kind: "number", from: "₹12,000", to: "₹15,000" }]);
  assert.deepEqual(r.gone, [{ kind: "number", text: "62%" }, { kind: "date", text: "15 January 2027" }]);
});
ok("business plan: two swapped values are both changed", () => {
  const r = missing(PLAN, swap(PLAN, ["Monthly rent: ₹12,000", "Monthly rent: ₹54,000"], ["Staff salaries: ₹54,000", "Staff salaries: ₹12,000"]));
  assert.equal(r.changed.length, 2);
  assert.deepEqual(r.gone, []);
});
ok("script: lost function, class and constant, and a placeholder", () => {
  const after = swap(CODE, ["MAX_ROWS = 5000\n\nclass ReportError(Exception):\n    pass\n", ""], ["[:MAX_ROWS]", ""],
    [CODE.slice(CODE.indexOf("def group_by_region"), CODE.indexOf("def write_report")), "# ... rest of the code unchanged\n\n"], ["group_by_region(clean_rows(load_sales(\"sales.csv\")))", "clean_rows(load_sales(\"sales.csv\"))"]);
  const r = missing(CODE, after);
  assert.deepEqual(texts(r, "code"), ["MAX_ROWS", "ReportError", "group_by_region"]);
  assert.deepEqual(r.cut, ["# ... rest of the code unchanged"]);
});
ok("meeting notes: money, days and the ticket", () => {
  const r = missing(NOTES, swap(NOTES, ["$240,000", "$200,000"], ["after 90 days", "after 60 days"], [", ticket 4821", ""]));
  assert.deepEqual(r.changed, [{ kind: "number", from: "$240,000", to: "$200,000" }, { kind: "number", from: "90 days", to: "60 days" }]);
  assert.deepEqual(r.gone, [{ kind: "number", text: "4821" }]);
});
ok("recipe: a changed temperature and a lost amount", () => {
  const r = missing(RECIPE, swap(RECIPE, ["200°C", "180°C"], ["- 200 ml cream\n", "- cream\n"]));
  assert.deepEqual(r.changed, [{ kind: "number", from: "200°C", to: "180°C" }]);
  assert.deepEqual(r.gone, [{ kind: "number", text: "200 ml" }]);
});
ok("CV: lost years, a number and a profile link", () => {
  const r = missing(CV, swap(CV, [" | https://github.com/priyanair", ""], ["B.Tech in Computer Science, Pune University, 2012–2016", "B.Tech in Computer Science, Pune University"], ["handles 25,000 requests per second", "handles all requests"]));
  assert.deepEqual(r.gone, [{ kind: "number", text: "25,000" }, { kind: "date", text: "2012" }, { kind: "link", text: "https://github.com/priyanair" }]);
});
ok("Hindi: a changed cost and a lost section", () => {
  const r = missing(HINDI, swap(HINDI, ["होटल: ₹9,000", "होटल: ₹7,500"], [HINDI.slice(HINDI.indexOf("## सावधानियां")), ""]));
  assert.deepEqual(r.changed, [{ kind: "number", from: "₹9,000", to: "₹7,500" }]);
  assert.deepEqual(r.gone, [{ kind: "heading", text: "सावधानियां" }]);
});
ok("other digits are shown as they were written", () => {
  const old = swap(HINDI, ["₹9,000", "₹९,०००"], ["₹4,500", "₹४,५००"]);
  const r = missing(old, swap(old, ["₹९,०००", "₹७,०००"], ["- टैक्सी: ₹४,५००\n", ""]));
  assert.deepEqual(r, { gone: [{ kind: "number", text: "₹४,५००" }], changed: [{ kind: "number", from: "₹९,०००", to: "₹७,०००" }], cut: [] });
});
ok("Chinese: a changed cost and date", () => {
  const r = missing(CHINESE, swap(CHINESE, ["3,200元", "2,800元"], ["3月12日", "3月14日"]));
  assert.deepEqual(r.changed, [{ kind: "number", from: "3,200元", to: "2,800元" }, { kind: "date", from: "2026年3月12日", to: "2026年3月14日" }]);
  assert.deepEqual(r.gone, []);
});

// ---------------------------------------------------------------- nothing lost: it must say nothing

silent("bold, list marks and heading levels", TRIP, swap(TRIP, ["- ", "* "], ["₹51,900", "**₹51,900**"], ["## ", "### "], ["Fort Aguada", "*Fort Aguada*"]));
silent("table to list", TRIP, swap(TRIP, [TRIP.slice(TRIP.indexOf("| Item"), TRIP.indexOf("The total")),
  "- **Flights**: ₹18,000 (return, two people)\n- **Hotel**: ₹22,500 (beach side in Candolim)\n- **Scooter rental**: ₹2,400 (helmet included)\n- **Food**: ₹9,000 (mostly shacks and thalis)\n\n"]));
silent("list to table", PLAN, swap(PLAN, ["- Start-up cost: ₹3,50,000\n- Monthly rent: ₹12,000\n- Staff salaries: ₹54,000 per month\n- Gross margin: 62%",
  "| Line | Amount (₹) |\n|---|---|\n| Start-up cost | 350,000 |\n| Monthly rent | 12,000 |\n| Staff salaries | 54,000 |\n| Gross margin | 62% |"]));
silent("other ways to write money", TRIP, swap(TRIP, ["₹18,000", "Rs 18,000"], ["₹22,500", "INR 22500"], ["₹2,400", "Rs. 2 400"], ["₹9,000", "9k"], ["₹51,900", "51.9k rupees"], ["10%", "10 percent"]));
silent("lakh and crore", PLAN, swap(PLAN, ["₹3,50,000", "₹3.5 lakh"], ["₹1.2 crore", "₹1,20,00,000"], ["180 cups", "180 cups"], ["5,000 flyers", "5000 flyers"]));
silent("other ways to write dates", TRIP, swap(TRIP, ["12 March 2026", "2026-03-12"], ["17 March 2026", "March 17th, 2026"]));
silent("short dates", TRIP, swap(TRIP, ["12 March 2026", "12/03/2026"], ["17 March 2026", "17 Mar"]));
silent("a date range", TRIP, swap(TRIP, ["leaving Mumbai on 12 March 2026 and coming back on 17 March 2026", "from Mumbai, 12–17 March 2026"]));
silent("sections in another order", RECIPE, RECIPE.slice(0, RECIPE.indexOf("## Ingredients")) + RECIPE.slice(RECIPE.indexOf("## Storage")) + "\n\n" + RECIPE.slice(RECIPE.indexOf("## Ingredients"), RECIPE.indexOf("## Storage")));
silent("renamed headings", TRIP, swap(TRIP, ["## Risks", "## What could go wrong"], ["## Things to do", "## Activities"]));
silent("numbers as words, units written out", RECIPE, swap(RECIPE, ["1 kg", "1000 g"], ["2 tbsp", "two tablespoons of"], ["1 1/2 cups", "1½ cups"], ["200°C", "200 °C"], ["25 minutes", "25 min"], ["40 minutes", "forty minutes"]));
silent("clock times", NOTES, swap(NOTES, ["10:30 am", "10:30"], ["45 minutes", "45 min"]));
{
  const uk = `# Colour guide for the community centre\n\nOur favourite colour programme is organised by neighbours who specialise in modelling. The theatre labelled every catalogue in grey, and the travellers analysed each metre of the 40 metre wall. We recognise that the defence of our honour needs a licence, so the committee apologised and finalised a cheque of £1,200 for the jewellery on 3 May 2026.\n\n## Neighbourhood favourites\n\nEveryone realised that the flavour of the harbour cafe is unrivalled, with travelling cooks who practise daily.`;
  silent("British and American spelling", uk, swap(uk, ["Colour", "Color"], ["colour", "color"], ["centre", "center"], ["favourite", "favorite"], ["programme", "program"], ["organised", "organized"], ["neighbours", "neighbors"], ["Neighbourhood", "Neighborhood"], ["specialise", "specialize"], ["theatre", "theater"], ["labelled", "labeled"], ["grey", "gray"], ["analysed", "analyzed"], ["metre", "meter"], ["recognise", "recognize"], ["realised", "realized"], ["flavour", "flavor"], ["harbour", "harbor"], ["finalised", "finalized"], ["3 May 2026", "May 3, 2026"]));
}
silent("curly quotes and dashes", NOTES, swap(NOTES, ["The old API", "The “old” API"], ["(see", "– (see"]));
silent("link written another way", TRIP, swap(TRIP, ["Book the spice farm tour at https://www.goaspice.example/tours?utm_source=chat", "Book the [spice farm tour](https://goaspice.example/tours/)"], ["ravi@travel.example", "[Ravi](mailto:Ravi@travel.example)"]));
silent("details added", PLAN, `${PLAN}\n- Second cart opens: 1 June 2027\n\n## Risks\n\nRain can cut sales by 30% and rent may rise by ₹2,000.`);
silent("Hindi digits and months", HINDI, swap(HINDI, ["12 मार्च 2026", "१२ मार्च २०२६"], ["15 मार्च 2026", "15 March 2026"], ["₹25,000", "25 हजार रुपये"], ["₹9,000", "9000 रुपये"]));
silent("Chinese number styles", CHINESE, swap(CHINESE, ["8,000元", "8000元"], ["2026年3月12日", "2026-03-12"], ["酒店：3,200元\n门票：600元", "| 项目 | 金额 |\n|---|---|\n| 酒店 | ¥3200 |\n| 门票 | ¥600 |"]));
silent("code in another language keeps its names", CODE, swap(CODE, ["def load_sales(path):", "def loadSales(path):"], ["clean_rows(load_sales(", "clean_rows(loadSales("]));
silent("CV dates", CV, swap(CV, ["Jan 2021 – Mar 2025", "01/2021 – 03/2025"], ["06/2016 – 12/2020", "June 2016 to December 2020"], ["2012–2016", "2012 - 2016"], ["$1.4M", "$1,400,000"], ["25,000", "25k"]));

// These once gave a false alarm.
const PLAIN = "The people involved read the plan together, discussed every point carefully and agreed that nothing important should be forgotten when the document is rewritten by somebody else later on, because the previous attempt lost several details that mattered to everyone in the group and caused long arguments afterwards. Nobody wants to repeat that, so please check each line twice and tell the others whenever something seems odd or unclear.";
for (const [name, a, b] of [
  ["a table turned round", "| Feature | Aero | Book |\n|---|---|---|\n| Price | $1,099 | $1,299 |\n| Battery | 14 hours | 18 hours |", "| Laptop | Price | Battery |\n|---|---|---|\n| Aero | $1,099 | 14 h |\n| Book | $1,299 | 18 h |"],
  ["clock times in bold", "Maths runs from 3:00 PM to 5:00 PM, the recap is at 9:00 PM.", "- **15:00–17:00**: maths\n- **21:00**: recap"],
  ["sleep 7+ hours, twice a day", "Sleep at least 7 hours and rest 24 Stunden.", "Sleep 7+ hours and rest einen Tag."],
  ["numbers repeated in brackets", "The deposit comes back within 30 days.", "The deposit comes back within thirty (30) days."],
  ["other units for the same", "Bake at 450°F for 90 minutes with 350 g water; the query takes 800 ms.", "Bake at 230°C for an hour and a half with 350 ml water; the query takes 0.8 seconds."],
  ["mixed lengths", "They spent 21.5 hours outside at 6% interest.", "They spent 21 hours and 30 minutes outside at an interest of 0.06."],
  ["short years and longer number words", "We raised it in Q2'25 and solved 25 problems.", "We raised it in Q2 2025 and solved twenty-five problems."],
  ["ranges", "Expect $40,000-$45,000, 2-3 days, ₹1-2 lakh and 10%-15% tax.", "Expect $40–45k, 2 to 3 days, ₹1,00,000 to ₹2,00,000 and 10–15% tax."],
  ["day lists", "Exams are on June 3, 5 and 9. Offers open 1.3. and close 20.3.2026.", "Exams are on 3, 5 and 9 June. Offers open on 1 March and close on 20 March 2026."],
  ["Indian styles", "Rent is Rs. 15,000/- and the loan is ₹10,00,000. Call +91 98765 43210. FY 2025-26 ends soon.", "Rent is ₹15,000 and the loan is ₹10 lakh. Call 9876543210. FY2025–26 ends soon."],
  ["French", "La fête est à 19h30, pour 1 250,50 € et 45 invités.", "La fête est à 19 h 30, pour 1250,50 euros et 45 invités."],
  ["Japanese ranges and money", "3月20日から3月23日まで、一泊18,000円、予算15万円です。", "3月20日〜23日、一泊1万8000円、予算150,000円です。"],
]) silent(name, `${a}\n\n${PLAIN}`, `${b}\n\n${PLAIN}`);
silent("days in another order", ...[[0, 1, 2], [1, 0, 2]].map((order) => `# Kerala\n${PLAIN}\n${order.map((k, i) => `## Day ${i + 1}: ${["Kochi", "Munnar", "Alleppey"][k]}\n- Cost: ₹${[3200, 5400, 7600][k]}\n- Travel: ${[2, 4, 3][k]} hours`).join("\n")}`));

// ---------------------------------------------------------------- what was asked for

silent("fewer days", `# Trip\n${PLAIN}\n## Day 1: Jaipur\nSee the Hawa Mahal and eat near the market.\n## Day 2: Udaipur\nBoat ride on the lake and a cooking class.`, `# Trip\n${PLAIN}\n## Day 1: Jaipur\nSee the Hawa Mahal and eat near the market.`, "make it 1 day");
ok("a wish about one cost does not hide the others", () => assert.deepEqual(
  missing(PLAN.replace("## Money", "## Costs"), swap(PLAN, ["## Money", "## Costs"], ["₹3,50,000", "₹3,00,000"], ["₹12,000", "₹15,000"]), "lower the start-up cost").changed,
  [{ kind: "number", from: "₹12,000", to: "₹15,000" }]));

silent("the budget asked for", TRIP, swap(TRIP, ["₹51,900", "₹50,000"]), "change the budget to 50,000");
silent("the section asked to go", TRIP, swap(TRIP, [TRIP.slice(TRIP.indexOf("## Risks"), TRIP.indexOf("Questions go")), ""]), "Please remove the Risks section");
silent("the row asked to go", TRIP, swap(TRIP, ["| Scooter rental | ₹2,400 | Helmet included |\n", ""]), "drop the scooter rental");
silent("links asked to go", TRIP, swap(TRIP, [" at https://www.goaspice.example/tours?utm_source=chat", ""]), "remove all links");
silent("the function asked to go", CODE, swap(CODE, ["class ReportError(Exception):\n    pass\n", ""]), "you can delete ReportError, it is unused");
ok("a shorter version: only what was changed", () => {
  const after = swap(TRIP, ["₹22,500", "₹19,000"], ["| Scooter rental | ₹2,400 | Helmet included |\n", ""], [TRIP.slice(TRIP.indexOf("## Risks"), TRIP.indexOf("Questions go")), ""]);
  for (const asked of ["make it shorter", "Summarise this", "bitte kürzer", "इसे छोटा करो", "chota karo", "缩短一点", "make this a bit short"]) {
    assert.deepEqual(missing(TRIP, after, asked), { ...NOTHING, changed: [{ kind: "number", from: "₹22,500", to: "₹19,000" }] }, asked);
  }
});
ok("not a wish to shorten, and not a wish to remove", () => {
  const after = swap(TRIP, ["| Scooter rental | ₹2,400 | Helmet included |\n", ""], [TRIP.slice(TRIP.indexOf("## Risks"), TRIP.indexOf("Questions go")), ""]);
  for (const asked of ["fix the grammar", "don't shorten it", "add a short summary at the top", "Add more detail to the Risks section", "Do not remove the Risks section"]) {
    assert.deepEqual(missing(TRIP, after, asked).gone, [{ kind: "number", text: "₹2,400" }, { kind: "heading", text: "Risks" }, { kind: "row", text: "Scooter rental" }], asked);
  }
});

// ---------------------------------------------------------------- placeholders

ok("placeholders are found", () => {
  for (const line of ["# ... rest of the code unchanged", "// existing code here", "// ... existing code ...", "/* rest of the function stays the same */", "<!-- remaining sections unchanged -->", "# (previous code omitted for brevity)"]) {
    assert.deepEqual(missing(CODE, swap(CODE, ["import csv\n", `import csv\n${line}\n`])).cut, [line], line);
  }
  for (const line of ["[remaining sections unchanged]", "[Marketing and Milestones sections remain unchanged]", "(The remaining sections stay the same as in the last version.)", "*(rest of the plan remains the same)*", "[...]", "... rest as before", "[Rest des Dokuments unverändert]", "（其余内容不变）".replace("（", "(").replace("）", ")")]) {
    assert.deepEqual(missing(PLAN, `${PLAN}\n\n${line}`).cut, [line], line);
  }
});
ok("ordinary comments are not placeholders", () => {
  for (const line of ["# keep the remaining rows in order", "# Loading remaining files...", "# existing users stay logged in", "# previous total", "# add the rest", "# return the same list", "...", "# your code here"]) {
    assert.deepEqual(missing(CODE, swap(CODE, ["import csv\n", `import csv\n${line}\n`])).cut, [], line);
  }
  assert.deepEqual(missing(CODE, `${CODE}\n\nThe rest of the code is unchanged.`).cut, []);
});
ok("a placeholder that was there before is not news", () => assert.deepEqual(missing(`${PLAN}\n\n[...]`, `${PLAN}\n\n[...]`).cut, []));

// ---------------------------------------------------------------- limits

ok("at most 12, each at most 80 characters", () => {
  const rows = Array.from({ length: 40 }, (_, i) => `- Item called ${"abcdefghijklmnopqrstuvwxyz"[i % 26]}${i % 7}x costs ₹${1000 + i * 37} from https://shop.example/${"long-".repeat(20)}${i}`);
  const r = missing(`${PLAN}\n${rows.join("\n")}`, PLAN);
  assert.equal(r.gone.length, 12);
  assert(r.gone.every((g) => g.text.length <= 80));
});
ok("quick on two long texts", () => {
  const big = (n) => Array.from({ length: 1400 }, (_, i) => `- Entry ${"qwertzuiop"[i % 10]}${i} for the ${["north", "south", "east"][i % 3]} office costs ₹${1000 + i * n} on ${1 + (i % 28)} March ${2000 + (i % 30)}`).join("\n").slice(0, 100000);
  const table = (n) => `| Name | Cost |\n|---|---|\n${Array.from({ length: 4000 }, (_, i) => `| Thing${i} | ${i * n} kg |`).join("\n")}`.slice(0, 100000);
  const prose = (w) => Array.from({ length: 160 }, (_, i) => TRIP.replaceAll("₹", w).replace("Fort", `Fort${i * w.length}`)).join("\n\n").slice(0, 100000);
  for (const [name, a, b] of [["list", big(7), big(11)], ["table", table(3), table(5)], ["other numbers", big(7), big(7).replace(/₹\d/g, "₹7").replace(/March/g, "May")], ["prose", prose("₹"), prose("Rs ")], ["Chinese", CHINESE.repeat(500).slice(0, 100000), CHINESE.repeat(400).slice(0, 100000)]]) {
    missing(a, b);
    const times = [0, 0, 0, 0, 0].map(() => { const t = performance.now(); missing(a, b); return performance.now() - t; });
    const best = Math.min(...times);
    console.log(`   ${name}: ${Math.round(best)} ms`);
    assert(best < 400, `${name} took ${best} ms`); // 50 to 125 ms on a computer with nothing else to do; one that gets out of hand takes seconds
  }
});
ok("nasty input never hangs and never throws", () => {
  const units = ["1", "1 ", "1,", "111 ", "1.1.", "1-", "12/", "|", "| ", "`", "```\n", "``` ", "*", "**", "* ", "_", "_a", "[", "]", "[a", "[]", "[a](", "(", ")", "[a](http://a", "http://", "https://a.b/(", "a@", "@", "a.", "#", "# ", "# a\n", "## 1\n- 1 kg\n", "-", "|-|\n", "|1|\n|-|\n", "\\", "<a", "<", "½", "½ ", "₹1", "1 k ", "1 March ", "March 1 ", "+1 2", "क", "्", "中", "1月", "\ud800", "…", "... rest ", "\u0002", "\u0003", "\u200d", "\n", "a: 1\n", "(rest of the code\n", "a 1 "];
  for (const u of units) {
    const s = u.repeat(Math.ceil(100000 / u.length)).slice(0, 100000);
    for (const [a, b, c] of [[s, s, ""], [`${PLAN}\n${s}`, `${PLAN}\n${s.slice(0, 50000)}x`, ""], [PLAN, `${PLAN}\n\`${s}`, s], [`${PLAN}\n[${s}`, PLAN, "remove the risks"]]) {
      const t = performance.now();
      missing(a, b, c);
      const ms = performance.now() - t;
      assert(ms < 600, `${JSON.stringify(u)} took ${ms} ms`);
    }
  }
  for (const odd of ["", " ", "\u0000", "[object Object]", "__proto__ constructor toString ".repeat(40), "$1 $& $` ".repeat(80)]) { missing(odd, PLAN); missing(PLAN, odd, odd); missing(odd, odd, odd); }
  assert.equal(missing(undefined, null), null);
});

console.log(`${checks} checks passed`);
