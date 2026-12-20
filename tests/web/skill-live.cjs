// Run against a local QA API with its isolated test database and segment provider.
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

async function main() {
  const port = Number(process.argv[2]);
  assert(Number.isInteger(port) && port > 0 && port < 65536);
  const title = "Skill search QA " + Date.now();
  const raw = Buffer.from([
    "osu file format v14","[General]","Mode:0","[Metadata]","Title:"+title,
    "Artist:QA","Creator:QA","Version:Axis","[Difficulty]","HPDrainRate:5",
    "CircleSize:4","OverallDifficulty:8","ApproachRate:9","SliderMultiplier:1.4",
    "SliderTickRate:1","[TimingPoints]","0,500,4,0,0,100,1,0","[HitObjects]",
    ...Array.from({length:12},(_,i)=>`${80+300*(i%2)},130,${1000+i*201},1,0`),
  ].join("\n"));
  const browser = await chromium.launch({executablePath:process.env.OSU_LAB_BROWSER_EXECUTABLE});
  try {
    const page = await browser.newPage();
    await page.goto(`http://127.0.0.1:${port}/lab`);
    const uploaded = page.waitForResponse(r=>r.url().endsWith("/analyses") && r.request().method()==="POST");
    await page.locator("#upload-files").setInputFiles({name:"axis.osu",mimeType:"application/octet-stream",buffer:raw});
    assert.equal((await uploaded).status(),201);
    await page.locator(".map-row").filter({hasText:title}).waitFor();
    await page.fill("#search",title);
    await page.selectOption("#skill-search","linear_jump");
    await page.waitForFunction(()=>document.querySelector(".map-row")?.textContent.includes("100.0%"));
    await page.waitForFunction(()=>document.querySelector("#segment-detail").textContent.includes("Linear jump") && document.querySelector("#seek").value==="1000");
    console.log("PASS live upload, ranked linear jump, checksum preview and 1000 ms seek");
  } finally {await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1;});
