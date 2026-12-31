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
  beatmap_id:123,beatmap_set_id:456,sr:5.2,ar:9,od:8,predictions:["large jumps","aim","cross screen jumps","aim consistency","triples","finger control","complex patterns","slider jumps","1-2","doubles","awkward aim","high spacing"]};
row.weighted_tags=[
  {tag:"jumps",role:"primary",difficulty_share:.61,episodes:9,note_coverage:.52},
  {tag:"streams",role:"secondary",difficulty_share:.15,episodes:3,note_coverage:.23},
  {tag:"bursts",role:"present",difficulty_share:.003,episodes:1,note_coverage:.01}
];
const card = {sr:5.2,weighted_tags:row.weighted_tags,predictions:row.predictions,analysis:{id:1,beatmap:{...row,sha256:sha,sources:[{requested_beatmap_id:123}]},
  difficulty:{approach_rate:9,overall_difficulty:8,circle_size:4},features:{head_object_count:10,red_bpm_min:120,red_bpm_max:120,object_start_span_ms:2043},
  difficulty_snapshots:[{status:"complete",configuration:{provider:"rosu-pp-py"},values:{star_rating:5.2}}]},
  current_identity:null,versions:[]};
function json(res,value){res.setHeader("Content-Type","application/json");res.end(JSON.stringify(value));}
let revision = 1, previews=0;
function handler(req,res) {
  const url = new URL(req.url,"http://localhost");
  if (url.pathname==="/lab/api/account") return json(res,{login_available:true,user:null,csrf:null});
  if (url.pathname==="/lab/api/sync") {
    return json(res,{archive:"test",revision,imported:revision,skipped:0,issue:revision===3?"mirror_forbidden":null});
  }
  if (url.pathname==="/lab/api/styles") {
    const jumps = Array(11).fill(0);
    jumps[5] = 1;
    return json(res,{rated_maps:1,counts:{jumps}});
  }
  if (url.pathname==="/lab/api/catalogue") {
    assert.equal(url.searchParams.get("scope"),"trial");
    assert.equal(url.searchParams.get("group"),"map");
    if (url.searchParams.get("q")==="runs") {
      const second=url.searchParams.has("cursor");
      const rows=(second?[456,789,456]:[456]).map((beatmap_set_id,i)=>({...row,beatmap_set_id,analysis_id:second?i+2:1}));
      return json(res,{rows,catalogue_maps:4,set_leaders:{456:["jumps"]},next_cursor:second?null:"next"});
    }
    const rows = url.searchParams.getAll("tag").some(tag=>tag.startsWith("-")) ? [] : [row];
    return json(res,{rows,catalogue_sets:rows.length,set_leaders:{456:["jumps"]},catalogue_maps:rows.length,classified_maps:rows.length,available_tags:["aim","jumps","streams"],next_cursor:null});
  }
  if (url.pathname==="/lab/api/analyses/1") return json(res,card);
  if (url.pathname==="/lab/api/analyses/1/preview") {
    if (++previews===1) {
      res.statusCode=429;
      res.setHeader("Retry-After","1");
      return json(res,{detail:"Wait"});
    }
    res.end(raw);return;
  }
  if (url.pathname.startsWith("/lab/assets/") || url.pathname==="/lab") {
    const file=path.join(web,url.pathname==="/lab"?"index.html":path.basename(url.pathname));
    if(fs.existsSync(file)){
      res.setHeader("Content-Type",({".js":"text/javascript",".html":"text/html",".css":"text/css",".svg":"image/svg+xml",".woff2":"font/woff2",".png":"image/png"})[path.extname(file)]);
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
    page.setDefaultTimeout(12000);
    const errors=[];
    page.on("pageerror",error=>errors.push(String(error)));
    await page.goto((live||"http://127.0.0.1:"+server.address().port)+"/lab");
    await page.locator("#tag-picker option[value=jumps]").waitFor({state:"attached"});
    await page.selectOption("#tag-picker","jumps");
    if (!live) {
      await page.locator("#skills .primary").waitFor();
      assert(await page.locator("#browse-tab").isHidden());
      assert(await page.locator("#sync-strip").isHidden());
      assert(await page.locator("#trial-help").isHidden());
      assert.equal(await page.locator("#skills .primary").innerText(),"Jumps");
      assert(await page.locator("#admin-tab").isHidden());
      await page.click("#about-tab");
      await page.locator("#about-page").waitFor();
      assert(await page.locator("#maps").isHidden());
      await page.click("#settings-tab");
      await page.locator("#developer-mode").check();
      await page.click("#maps-tab");
      assert(await page.locator("#browse-tab").isVisible());
      assert.match(await page.locator("#skills .primary").innerText(),/61%/);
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
      assert.equal(await page.inputValue("#query"),"stars>=7.1 ar<10");
      await page.fill("#query",'Karakuri stars>=5 Pierrot tag="a  b" sr>=4 ar>=8');
      const high = page.getByLabel("Максимальный SR");
      for (let i=0;i<4;i++) {
        await low.press("ArrowRight");
        await high.press("ArrowLeft");
      }
      assert.equal(await page.inputValue("#query"),'Karakuri stars>=5.4 Pierrot tag="a  b" ar>=8 stars<=14.6');
      await high.press("End");
      assert.equal(await page.inputValue("#query"),'Karakuri stars>=5.4 Pierrot tag="a  b" ar>=8');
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
      await page.locator("#map-list > .map-row").waitFor();
      assert.equal(await page.locator(".mapset, .forecast").count(),0);
      assert.equal(await page.locator(".map-row .secondary").innerText(),"Streams");
      assert.equal(await page.locator(".map-row .primary").innerText(),"Jumps");
      assert.equal(await page.locator(".map-row .present").count(),0);
      assert(await page.locator("#library").evaluate(e=>e.getBoundingClientRect().left>document.querySelector("#player").getBoundingClientRect().left));
      await page.locator("#skills").locator(".secondary").click();
      assert.equal(await page.locator("#picked .chip").count(),2);
      const removed=page.waitForResponse(r=>r.url().includes("/api/catalogue?")&&!r.url().includes("streams"));
      await page.getByRole("button",{name:"Убрать streams"}).click();
      await removed;
    }
    await page.locator(".map-open").first().click();
    await page.locator("#map-detail").waitFor();
    if (!live) {
      await page.locator("#skills").locator(".secondary").waitFor();
      await page.locator("#preview-mode").waitFor();
      if(process.env.OSU_LAB_SMOKE_SCREENSHOT) await page.screenshot({path:process.env.OSU_LAB_SMOKE_SCREENSHOT,fullPage:true});
      revision=2;
      await page.evaluate(()=>document.dispatchEvent(new Event("visibilitychange")));
      await page.locator("#sync-refresh").waitFor();
      assert(await page.locator("#card").isVisible());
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
      await page.selectOption("#group","map");
      await page.locator("#map-list > .map-row").waitFor();
      const sortRequest=page.waitForRequest(r=>r.url().includes("sort=stars_asc"));
      await page.selectOption("#sort","stars_asc");
      await sortRequest;
      await page.setViewportSize({width:390,height:844});
      assert(await page.evaluate(()=>document.querySelector("#tag-picker").getBoundingClientRect().right<=document.querySelector("button[type=reset]").getBoundingClientRect().left));
      assert(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth));
      const tagList = page.locator(".map-row .tag-list");
      assert(await tagList.evaluate(el=>[...el.children].every(t=>t.scrollWidth<=t.clientWidth && t.offsetHeight>0)));
      await page.click("#browse-tab");
      await page.locator("#matrix button").waitFor();
      assert(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth));
      await page.click("#maps-tab");
      await page.click(".map-open");

      assert(!await page.locator("#player").isVisible());
      await page.locator("#popup[open] #card").waitFor();
      await page.click("#dismiss");
      assert(!await page.locator("#card").isVisible());
      await page.setViewportSize({width:1366,height:768});
      await page.locator("#preview-mode").waitFor();
      for (const mod of ["HR","EZ","DT","HT","HD"]) await page.locator("#mods button").getByText(mod,{exact:true}).click();
      assert.equal(await page.locator("#preview-mode").innerText(),"EZ + HT + HD");
      await page.locator("#mods button").getByText("NM",{exact:true}).click();
      assert(await page.evaluate(()=>document.querySelector("#density").getBoundingClientRect().bottom<=document.querySelector("#seek").getBoundingClientRect().top));
      await page.click("#play");
      await page.getByRole("button",{name:"Пауза"}).click();
      assert.equal(await page.inputValue("#volume"),"0.6");
      await page.setViewportSize({width:1366,height:768});
      assert(await page.locator("#player").isVisible());
      assert.equal(await page.locator("#skills .sub-label, #tag-scope").count(),0);
      await page.locator("#skills .secondary").click();
      assert(previews>=2);
      const downloaded=previews;
      await page.locator("#picked button").first().click();
      await page.getByText("По выбранным параметрам карт нет").waitFor();
      await page.getByRole("button",{name:"Сбросить"}).click();
      await page.locator("#preview-mode").waitFor();
      assert.equal(previews,downloaded,"the verified preview survives switching away and back");
      await page.selectOption("#group","stars");
      await page.locator(".star-heading").waitFor();
      assert.equal(await page.locator(".star-heading .tag").count(),0);
      await page.selectOption("#group","set");
      await page.fill("#query","runs");
      await page.click("#more");
      await page.locator(".mapset summary .primary").waitFor();
      assert.deepEqual(await page.locator("#map-list > *").evaluateAll(nodes=>nodes.map(n=>n.tagName)),["DETAILS","BUTTON","BUTTON"]);
      assert.deepEqual(await page.locator(".map-row").evaluateAll(nodes=>nodes.map(n=>n.dataset.id)),["1","2","3","4"]);
      await page.click("#language");
      await page.locator("html[lang=en] .map-open").waitFor();
      assert.equal(await page.inputValue('[aria-label="Minimum SR"]'),"4");
      await page.getByText("Open on the osu! website",{exact:false}).waitFor();
      assert(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth));
    }
    assert.deepEqual(errors,[]);
    console.log("Catalogue browser smoke passed");
  }finally{if(browser)await browser.close();if(server)server.close();}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
