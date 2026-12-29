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
const skill = {skill:"jump",covered_notes:10,coverage:1,sections:1,longest_notes:10,
  group:"pattern",parent:null,is_main:true,difficulty_share:.9,aim_share:.8,speed_share:.1};
const secondary = {skill:"stream",covered_notes:5,coverage:.5,sections:1,longest_notes:5,
  group:"pattern",parent:null,is_main:false,difficulty_share:.1,aim_share:0,speed_share:.1};
const row = {analysis_id:1,title:"Axis",artist:"QA",creator:"QA",difficulty_name:"Test",
  beatmap_id:123,sr:5.2,ar:9,od:8,current:true,tags:[skill]};
const configuration = {pattern_version:"gameplay-pattern-candidates/8",classification_version:"map-skill-coverage/3",
  tag_metric:"difficulty_share",tag_threshold:.1,leader_gap:.1,pattern_rule:{base:{long_step_radii:5,jump_min_long_fraction:.75,jump_min_rate:5,jump_min_median_turn_deg:60}},
  skill_rule:{cut_min_rise_radii:1.25},
  jump_rule:{min_spacing_radii:3.5,min_velocity_radii_per_second:12,min_rate:3,min_wide_fraction:.75,min_median_turn_deg:60}};
const version = {snapshot:{identity_sha256:sha,configuration,status:"complete",computed_at:"2026-12-20T00:00:00Z"},
  skills:[skill,secondary],legacy_coverage:{}};
const card = {analysis:{id:1,beatmap:{...row,sha256:sha,sources:[{requested_beatmap_id:123}]},
  difficulty:{approach_rate:9,overall_difficulty:8,circle_size:4},features:{head_object_count:10,red_bpm_min:120,red_bpm_max:120,object_start_span_ms:2043},
  difficulty_snapshots:[{status:"complete",configuration:{provider:"rosu-pp-py"},values:{star_rating:5.2}}]},
  current_identity:sha,versions:[version,{snapshot:{...version.snapshot,identity_sha256:"a".repeat(64),
    configuration:{...configuration,pattern_version:"gameplay-pattern-candidates/6",classification_version:"map-skill-coverage/1",tag_threshold:.2,leader_gap:null,tag_metric:null}},
    skills:[{...skill,difficulty_share:null,aim_share:null,speed_share:null},{...secondary,is_main:true,difficulty_share:null,aim_share:null,speed_share:null}],legacy_coverage:{}},
    {snapshot:{...version.snapshot,identity_sha256:"f".repeat(64),configuration:{pattern_version:"gameplay-pattern-candidates/3"}},skills:[],legacy_coverage:{jump:.1}}]};
function json(res,value){res.setHeader("Content-Type","application/json");res.end(JSON.stringify(value));}
function handler(req,res) {
  const url = new URL(req.url,"http://localhost");
  if (url.pathname==="/lab/api/catalogue") {
    const rows = url.searchParams.get("skill")==="stream" ? [] : [row];
    return json(res,{rows,catalogue_maps:1,covered_maps:1,next_cursor:null});
  }
  if (url.pathname==="/lab/api/analyses/1") return json(res,card);
  if (url.pathname==="/lab/api/analyses/1/segments") return json(res,{candidates:[{
    candidate:"jump",start_index:0,end_index:9,start_ms:1000,end_ms:3043,note_count:10,
    transitions_per_second:4.4,median_interval_ms:227,median_head_spacing_radii:7,
    median_tail_spacing_radii:7,median_absolute_turn_deg:180,difficulty_share:.9,
  }]});
  if (url.pathname==="/lab/api/analyses/1/preview") {res.end(raw);return;}
  if (url.pathname.startsWith("/lab/assets/") || url.pathname==="/lab") {
    const file=path.join(web,url.pathname==="/lab"?"index.html":path.basename(url.pathname));
    if(fs.existsSync(file)){
      res.setHeader("Content-Type",({".js":"text/javascript",".html":"text/html",".css":"text/css",".svg":"image/svg+xml"})[path.extname(file)]);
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
    await page.selectOption("#family","jump");
    await page.locator(".map-row").first().waitFor();
    await page.locator(".map-row").first().click();
    await page.locator("#map-detail").waitFor();
    if(!live) assert((await page.locator("#skills > details > summary").first().innerText()).includes("90%"));
    await page.locator("#skills > details > summary").first().click();
    const evidence=page.locator(".evidence button").first();
    await evidence.waitFor();
    await evidence.click();
    await page.locator("#preview-mode").waitFor({timeout:40000});
    assert(Number(await page.locator("#seek").inputValue())>0);
    if(!live){
      await page.locator("#comparison > summary").click();
      await page.getByText("Главные навыки отстают от лидера своей группы максимум на 10 п.п.").waitFor();
      await page.getByText("Spaced Streams: широкие участки от пяти нот учитываются внутри длинных стримов.").waitFor();
      await page.getByText("Linear Jumps: проверяется общая ось пятинотных окон, допускается один более короткий шаг.").waitFor();
      await page.getByText("Основные теги теперь выбираются по доле расчётной сложности.",{exact:false}).waitFor();
      assert.equal(await page.locator("#version-result tr").filter({hasText:"Streams"}).getByText("Убран").count(),1);
      await page.selectOption("#version","f".repeat(64));
      await page.getByText("Прежняя версия не присваивала основные теги.",{exact:false}).waitFor();
      await page.selectOption("#family","stream");
      await page.getByText("По выбранным параметрам карт нет",{exact:false}).waitFor();
      assert.equal(await page.locator(".map-row").count(),0);
    }
    assert.deepEqual(errors,[]);
    if(process.env.OSU_LAB_SMOKE_SCREENSHOT) await page.screenshot({path:process.env.OSU_LAB_SMOKE_SCREENSHOT,fullPage:true});
    console.log("Catalogue browser smoke passed");
  }finally{if(browser)await browser.close();if(server)server.close();}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
