// Catalogue UI smoke, with a synthetic HTTP API in CI or an existing live catalogue.
const { chromium } = require("playwright");
const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");
const assert = require("node:assert/strict");
const { createHash } = require("node:crypto");
const web = path.resolve(__dirname, "../../src/osu_skill_lab/web");
const raw = Buffer.from([
  "osu file format v14","[General]","Mode:0","[Metadata]","Title:Axis",
  "Artist:QA","Creator:QA","Version:Test","[Difficulty]","HPDrainRate:5",
  "CircleSize:4","OverallDifficulty:8","ApproachRate:9","SliderMultiplier:1.4",
  "SliderTickRate:1","[TimingPoints]","0,500,4,0,0,100,1,0","[HitObjects]",
  ...Array.from({length:10},(_,i)=>`${80+300*(i%2)},130,${1000+i*227},1,0`),
].join("\n"));
const sha = createHash("sha256").update(raw).digest("hex");
const row = {analysis_id:1,title:"Axis",artist:"QA",creator:"QA",difficulty_name:"Test",
  beatmap_id:123,sr:5.2,ar:9,od:8,predictions:["large jumps","aim","cross screen jumps","aim consistency","triples","finger control","complex patterns","slider jumps","1-2","doubles","awkward aim","high spacing"]};
row.weighted_tags=[
  {tag:"jumps",role:"primary",difficulty_share:.61,episodes:9,note_coverage:.52},
  {tag:"bursts",role:"present",difficulty_share:.003,episodes:1,note_coverage:.01}
];
const card = {weighted_tags:row.weighted_tags,predictions:row.predictions,analysis:{id:1,beatmap:{...row,sha256:sha,sources:[{requested_beatmap_id:123}]},
  difficulty:{approach_rate:9,overall_difficulty:8,circle_size:4},features:{head_object_count:10,red_bpm_min:120,red_bpm_max:120,object_start_span_ms:2043},
  difficulty_snapshots:[{status:"complete",configuration:{provider:"rosu-pp-py"},values:{star_rating:5.2}}]},
  current_identity:null,versions:[]};
function json(res,value){res.setHeader("Content-Type","application/json");res.end(JSON.stringify(value));}
let revision = 1;
function handler(req,res) {
  const url = new URL(req.url,"http://localhost");
  if (url.pathname==="/lab/api/sync") {
    return json(res,{archive:"test",revision,imported:revision,skipped:0,issue:revision===3?"mirror_forbidden":null});
  }
  if (url.pathname==="/lab/api/styles") {
    const jumps = Array(11).fill(0);
    jumps[5] = 1;
    return json(res,{rated_maps:1,counts:{jumps}});
  }
  if (url.pathname==="/lab/api/catalogue") {
    const rows = url.searchParams.getAll("tag").includes("-jumps") ? [] : [row];
    return json(res,{rows,catalogue_maps:rows.length,classified_maps:rows.length,available_tags:["aim","jumps","streams"],next_cursor:null});
  }
  if (url.pathname==="/lab/api/analyses/1") return json(res,card);
  if (url.pathname==="/lab/api/analyses/1/preview") {res.end(raw);return;}
  if (url.pathname.startsWith("/lab/assets/") || url.pathname==="/lab") {
    const file=path.join(web,url.pathname==="/lab"?"index.html":path.basename(url.pathname));
    if(fs.existsSync(file)){
      res.setHeader("Content-Type",({".js":"text/javascript",".html":"text/html",".css":"text/css",".svg":"image/svg+xml",".woff2":"font/woff2"})[path.extname(file)]);
      res.end(fs.readFileSync(file));return;
    }
  }
  res.statusCode=404;res.end();
}
async function main(){
  const live=process.env.OSU_LAB_LIVE_URL;
  const server=live?null:http.createServer(handler);
  if(server) await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
  let browser;
  try{
    browser=await chromium.launch({executablePath:process.env.OSU_LAB_BROWSER_EXECUTABLE});
    const page=await browser.newPage({viewport:{width:1440,height:950}});
    const errors=[];
    page.on("pageerror",error=>errors.push(String(error)));
    await page.goto((live||"http://127.0.0.1:"+server.address().port)+"/lab");
    await page.locator("#tag-picker option[value=jumps]").waitFor({state:"attached"});
    await page.selectOption("#tag-picker","jumps");
    if (!live) {
      await page.getByText("Импорт data.ppy.sh",{exact:false}).waitFor();
      await page.click("#expand");
      const bpm = page.getByLabel("BPM от",{exact:true});
      await bpm.fill("180");
      await bpm.press("Enter");
      assert.equal(await page.inputValue("#query"),"bpm>=180");
      await page.fill("#query","stars>=7 ar<10");
      assert.equal(await bpm.inputValue(),"");
      const low = page.getByLabel("Минимальный SR");
      assert.equal(await low.inputValue(),"7");
      await low.press("ArrowRight");
      assert((await page.inputValue("#query")).includes("stars>=7.1"));
      const updated = page.waitForRequest(r => {
        const p = new URL(r.url()).searchParams;
        return p.get("q")==="stars>=5" && p.get("tag")==="jumps";
      });
      await page.fill("#query","stars>=5");
      await updated;
      await page.click("#browse-tab");
      await page.getByRole("button",{name:"Jumps · 5★ · 1"}).click();
      assert.equal(await page.inputValue("#query"),"stars>=5 stars<6");
      assert.equal(await page.locator("#quick [data-tag=jumps]").getAttribute("aria-pressed"),"true");
      assert.equal(await page.locator(".map-row .tag").count(),row.predictions.length);
      await page.locator(".map-row .tag").first().click();
      assert.equal(await page.locator("#picked .chip").count(),2);
      await page.getByRole("button",{name:"Убрать large jumps"}).click();
    }
    await page.locator(".map-open").first().click();
    await page.locator("#map-detail").waitFor();
    if (!live) {
      await page.locator("#skills").getByRole("button",{name:"Large Jumps",exact:true}).waitFor();
      if(process.env.OSU_LAB_SMOKE_SCREENSHOT) await page.screenshot({path:process.env.OSU_LAB_SMOKE_SCREENSHOT,fullPage:true});
      revision=2;
      await page.evaluate(()=>document.dispatchEvent(new Event("visibilitychange")));
      await page.locator("#sync-refresh").waitFor();
      assert(await page.locator("#card").isVisible());
      await page.keyboard.press("Escape");
      await page.click("#sync-refresh");
      await page.locator("#sync-refresh").waitFor({state:"hidden"});
      revision=3;
      const refreshed=page.waitForRequest(r=>r.url().includes("/api/catalogue?")&&r.url().includes("newest=true"));
      await page.evaluate(()=>document.dispatchEvent(new Event("visibilitychange")));
      await page.locator("#sync-alert").getByText("Отказ в доступе",{exact:false}).waitFor();
      await refreshed;
      await page.locator("#picked button").first().click();
      await page.getByText("По выбранным параметрам карт нет").waitFor();
      await page.getByRole("button",{name:"Сбросить"}).click();
      await page.locator(".map-row").waitFor();
      assert.equal(await page.inputValue("#query"),"");
      await page.setViewportSize({width:390,height:844});
      assert(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth));
      const tagList = page.locator(".map-row .tag-list");
      assert(await tagList.evaluate(el=>[...el.children].every(t=>t.scrollWidth<=t.clientWidth && t.offsetHeight>0)));
      await page.click("#browse-tab");
      await page.locator("#matrix button").waitFor();
      assert(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth));
      await page.click("#maps-tab");
      await page.click(".map-open");
      await page.locator("#preview summary").click();
      await page.click("#attach-map");
      await page.locator("#preview-mode").waitFor();
      await page.keyboard.press("Escape");
      await page.selectOption("#tag-scope","primary");
      await page.locator(".map-row .tag.primary").waitFor();
      assert.equal(await page.locator(".map-row .tag.present").count(),0);
      await page.click(".map-open");
      await page.locator("#skills .tag.present").click();
      assert.equal(await page.inputValue("#tag-scope"),"any");
      await page.locator(".map-row .tag.present").waitFor();
      assert(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth));
    }
    assert.deepEqual(errors,[]);
    console.log("Catalogue browser smoke passed");
  }finally{if(browser)await browser.close();if(server)server.close();}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
