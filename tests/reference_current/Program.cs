using System.Globalization;
using System.Security.Cryptography;
using System.Text.Json;
using osu.Framework.Audio.Track;
using osu.Framework.Graphics.Textures;
using osu.Framework.Logging;
using osu.Game.Beatmaps;
using osu.Game.Beatmaps.Formats;
using osu.Game.Beatmaps.Legacy;
using osu.Game.IO;
using osu.Game.Rulesets;
using osu.Game.Rulesets.Mods;
using osu.Game.Rulesets.Osu;
using osu.Game.Rulesets.Osu.Difficulty;
using osu.Game.Rulesets.Osu.Difficulty.Skills;
using osu.Game.Rulesets.Osu.Objects;
using osu.Game.Rulesets.Scoring;
using osu.Game.Scoring;
using osu.Game.Skinning;
using osu.Game.Utils;

Logger.Enabled = false;
if (args.Length >= 3 && args[0] == "--collection-probe")
{
    await CollectionProbe.Run(args[1], args[2..]);
    return;
}
LegacyDifficultyCalculatorBeatmapDecoder.Register();
using var stream = new MemoryStream();
Console.OpenStandardInput().CopyTo(stream);
byte[] data = stream.ToArray();
using var reader = new LineBufferedReader(new MemoryStream(data));
var beatmap = Decoder.GetDecoder<Beatmap>(reader).Decode(reader);
if (beatmap.BeatmapInfo.Ruleset.OnlineID != 0)
    throw new ArgumentException("Expected osu!standard");
var ruleset = new OsuRuleset();
beatmap.BeatmapInfo.Ruleset = ruleset.RulesetInfo;
var working = new LocalBeatmap(beatmap);
var calculator = new CurrentCalculator(ruleset.RulesetInfo, working);
int mask = int.Parse(argument("--mods", "0"), CultureInfo.InvariantCulture);
double requestedRate = double.Parse(argument("--rate", "1"), CultureInfo.InvariantCulture);
var mods = ruleset.ConvertFromLegacyMods((LegacyMods)mask).ToArray();
foreach (var mod in mods.OfType<ModRateAdjust>())
    mod.SpeedChange.Value = requestedRate;
double rate = ModUtils.CalculateRateWithMods(mods);
if (Math.Abs(rate - requestedRate) > 1e-9)
    throw new ArgumentException("Clock rate mismatch");
var attributes = (OsuDifficultyAttributes)calculator.Calculate(mods);
var playable = working.GetPlayableBeatmap(ruleset.RulesetInfo, mods);
object? strains = args.Contains("--strains") ? calculator.Measure(playable, mods) : null;
object? performance = null;
string? scoreError = null;
if (args.Contains("--perfect-score") || args.Contains("--score-json"))
{
    var processor = ruleset.CreateScoreProcessor();
    processor.Mods.Value = mods;
    processor.ApplyBeatmap(playable);
    var maximum = processor.MaximumStatistics;
    int total = maximum.GetValueOrDefault(HitResult.Great);
    int ticks = maximum.GetValueOrDefault(HitResult.LargeTickHit);
    int tails = maximum.GetValueOrDefault(HitResult.SliderTailHit);
    var score = args.Contains("--perfect-score")
        ? new ScoreScenario(total, 0, 0, 0, attributes.MaxCombo, ticks, 0, tails)
        : JsonSerializer.Deserialize<ScoreScenario>(argument("--score-json", ""))!;
    if (maximum.Any(p => p.Value > 0 && p.Key.AffectsAccuracy() &&
                         p.Key != HitResult.Great && p.Key != HitResult.LargeTickHit &&
                         p.Key != HitResult.SliderTailHit))
        scoreError = "unsupported_score_statistic";
    else if (total == 0 || !score.IsValid(total, ticks, tails, attributes.MaxCombo))
        scoreError = "score_statistics_out_of_range";
    else
    {
        var statistics = new Dictionary<HitResult, int> {
            [HitResult.Great] = score.great, [HitResult.Ok] = score.ok,
            [HitResult.Meh] = score.meh, [HitResult.Miss] = score.miss,
            [HitResult.LargeTickHit] = score.large_tick_hit,
            [HitResult.LargeTickMiss] = score.large_tick_miss,
            [HitResult.SliderTailHit] = score.slider_tail_hit,
        };
        double numerator = statistics.Where(p => p.Key.AffectsAccuracy())
            .Sum(p => (double)p.Value * processor.GetBaseScoreForResult(p.Key));
        double denominator = maximum.Where(p => p.Key.AffectsAccuracy())
            .Sum(p => (double)p.Value * processor.GetBaseScoreForResult(p.Key));
        var info = new ScoreInfo(beatmap.BeatmapInfo, ruleset.RulesetInfo) {
            Mods = mods, Statistics = statistics, MaximumStatistics = maximum,
            Accuracy = numerator / denominator, MaxCombo = score.max_combo,
        };
        var pp = (OsuPerformanceAttributes)ruleset.CreatePerformanceCalculator().Calculate(info, attributes);
        performance = new {
            scenario = score,
            accuracy = info.Accuracy,
            maximum_great = total,
            maximum_large_ticks = ticks,
            maximum_slider_tails = tails,
            total_pp = pp.Total,
            aim_pp = pp.Aim,
            speed_pp = pp.Speed,
            accuracy_pp = pp.Accuracy,
            flashlight_pp = pp.Flashlight,
            reading_pp = pp.Reading,
            effective_miss_count = pp.EffectiveMissCount
        };
    }
}

Console.WriteLine(JsonSerializer.Serialize(new {
    schema = "official-current/1",
    sha256 = Convert.ToHexString(SHA256.HashData(data)).ToLowerInvariant(),
    version = calculator.Version,
    upstream_revision = "95df2fd0baece0fb5a51e7d7b95cdcf2f3d0ffbc",
    package_version = "2026.1204.0",
    mods = mask,
    clock_rate = rate,
    difficulty = new {
        star_rating = attributes.StarRating,
        aim_difficulty = attributes.AimDifficulty,
        speed_difficulty = attributes.SpeedDifficulty,
        flashlight_difficulty = attributes.FlashlightDifficulty,
        reading_difficulty = attributes.ReadingDifficulty,
        slider_factor = attributes.SliderFactor,
        max_combo = attributes.MaxCombo
    },
    objects = playable.HitObjects.Select(h => new {
        kind = h is HitCircle ? "circle" : h is Slider ? "slider" : "spinner",
        time_ms = h.StartTime,
    }),
    strains,
    performance,
    score_error = scoreError,
}));

string argument(string name, string fallback)
{
    int index = Array.IndexOf(args, name);
    return index < 0 ? fallback : args[index + 1];
}

record ScoreScenario(int great, int ok, int meh, int miss, int max_combo,
                     int large_tick_hit, int large_tick_miss, int slider_tail_hit)
{
    public bool IsValid(int total, int ticks, int tails, int maximumCombo)
        => new[] { great, ok, meh, miss, max_combo, large_tick_hit, large_tick_miss, slider_tail_hit }
            .All(n => n >= 0)
        && (long)great + ok + meh + miss == total
        && (long)large_tick_hit + large_tick_miss == ticks
        && slider_tail_hit <= tails
        && max_combo <= maximumCombo;
}

class CurrentCalculator(IRulesetInfo ruleset, IWorkingBeatmap beatmap) : OsuDifficultyCalculator(ruleset, beatmap)
{
    public object Measure(IBeatmap playable, Mod[] mods)
    {
        var objects = SortObjects(CreateDifficultyHitObjects(playable, mods)).ToArray();
        var skills = CreateSkills(playable, mods);
        foreach (var obj in objects)
            foreach (var skill in skills)
                skill.Process(obj);
        var aim = skills.OfType<Aim>().Single(s => s.IncludeSliders).GetObjectDifficulties();
        var aimWithoutSliders = skills.OfType<Aim>().Single(s => !s.IncludeSliders).GetObjectDifficulties();
        var speed = skills.OfType<Speed>().Single().GetObjectDifficulties();
        var reading = skills.OfType<Reading>().Single().GetObjectDifficulties();
        return objects.Select((obj, i) => new {
            target_index = obj.Index + 1,
            time_ms = obj.BaseObject.StartTime,
            aim = aim[i],
            aim_without_sliders = aimWithoutSliders[i],
            speed = speed[i],
            reading = reading[i]
        }).ToArray();
    }
}

class LocalBeatmap(Beatmap beatmap) : WorkingBeatmap(beatmap.BeatmapInfo, null)
{
    protected override IBeatmap GetBeatmap() => beatmap;
    public override Texture GetBackground() => null;
    protected override Track GetBeatmapTrack() => null;
    protected override ISkin GetSkin() => null;
    public override Stream GetStream(string storagePath) => null;
}
