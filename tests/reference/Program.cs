using System.Security.Cryptography;
using System.Text.Json;
using System.Globalization;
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
using osu.Game.Rulesets.Osu.Difficulty.Preprocessing;
using osu.Game.Rulesets.Osu.Objects;
using osu.Game.Skinning;
using osu.Game.Utils;
using osuTK;

// Research-only command, using the official ruleset NuGet package.
// Input is one .osu in stdin, output is one JSON object. No media is loaded.
Logger.Enabled = false;
LegacyDifficultyCalculatorBeatmapDecoder.Register();
using var input = new MemoryStream();
Console.OpenStandardInput().CopyTo(input);
byte[] bytes = input.ToArray();
using var reader = new LineBufferedReader(new MemoryStream(bytes));
var beatmap = Decoder.GetDecoder<Beatmap>(reader).Decode(reader);
if (beatmap.BeatmapInfo.Ruleset.OnlineID != 0)
    throw new ArgumentException("Expected osu!standard");
var ruleset = new OsuRuleset();
beatmap.BeatmapInfo.Ruleset = ruleset.RulesetInfo;
var working = new LocalBeatmap(beatmap);
var calculator = new ReferenceCalculator(ruleset.RulesetInfo, working);
int mask = int.Parse(argument("--mods", "0"), CultureInfo.InvariantCulture);
double requestedRate = double.Parse(argument("--rate", "1"), CultureInfo.InvariantCulture);
var mods = ruleset.ConvertFromLegacyMods((LegacyMods)mask).ToArray();
foreach (var mod in mods.OfType<ModRateAdjust>())
    mod.SpeedChange.Value = requestedRate;
double rate = ModUtils.CalculateRateWithMods(mods);
if (Math.Abs(rate - requestedRate) > 1e-9)
    throw new ArgumentException("Clock rate mismatch");
var attrs = (OsuDifficultyAttributes)calculator.Calculate(mods);
var playable = working.GetPlayableBeatmap(ruleset.RulesetInfo, mods);
var hits = playable.HitObjects.Cast<OsuHitObject>().ToArray();
bool includeGameplay = args.Contains("--gameplay");
bool includeVisual = args.Contains("--visual");
var difficultyObjects = includeGameplay
    ? calculator.Preprocess(playable, rate).ToArray()
    : Array.Empty<OsuDifficultyHitObject>();

Console.WriteLine(JsonSerializer.Serialize(new {
    sha256 = Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant(),
    version = calculator.Version,
    upstream_revision = "28c846b4d9366484792e27f4729cd1afa2cdeb66",
    package_version = "2025.1013.0",
    stars = attrs.StarRating,
    aim = attrs.AimDifficulty,
    speed = attrs.SpeedDifficulty,
    flashlight = attrs.FlashlightDifficulty,
    slider_factor = attrs.SliderFactor,
    max_combo = attrs.MaxCombo,
    mods = mask,
    clock_rate = rate,
    gameplay_schema = includeGameplay ? "official-gameplay/2" : null,
    visual_schema = includeVisual ? "official-visual/2" : null,
    geometry = hits.Select(hit => new {
        kind = hit is HitCircle ? "circle" : hit is Slider ? "slider" : "spinner",
        time_ms = hit.StartTime,
        x = hit.StackedPosition.X, y = hit.StackedPosition.Y,
        radius = hit.Radius, stack_height = hit.StackHeight,
        preempt_ms = includeVisual ? hit.TimePreempt : (double?)null,
        fade_in_ms = includeVisual ? hit.TimeFadeIn : (double?)null,
        slider_end_ms = includeVisual && hit is Slider visualSlider ? visualSlider.EndTime : (double?)null,
        slider_path = includeVisual && hit is Slider pathSlider ? sliderPath(pathSlider) : null,
        end_x = hit.StackedEndPosition.X, end_y = hit.StackedEndPosition.Y,
        end_time_ms = includeGameplay ? hit switch {
            Slider slider => slider.EndTime,
            Spinner spinner => spinner.EndTime,
            _ => hit.StartTime
        } : (double?)null,
        slider = includeGameplay && hit is Slider s ? new {
            span_count = s.RepeatCount + 1,
            span_duration_ms = s.SpanDuration,
            path_distance_px = s.Path.Distance
        } : null,
    }),
    preprocessing = difficultyObjects.Select((obj, index) => {
        int target = index + 1;
        bool movement = hits[target] is not Spinner && hits[target - 1] is not Spinner;
        bool slider = hits[target] is Slider;
        return new {
            target_index = target,
            delta_time_ms = obj.DeltaTime,
            adjusted_delta_time_ms = obj.AdjustedDeltaTime,
            lazy_jump_distance_r50 = movement ? (double?)obj.LazyJumpDistance : null,
            minimum_jump_distance_r50 = movement ? (double?)obj.MinimumJumpDistance : null,
            minimum_jump_time_ms = movement ? (double?)obj.MinimumJumpTime : null,
            angle_rad = obj.Angle,
            lazy_travel_distance_r50 = slider ? (double?)obj.LazyTravelDistance : null,
            lazy_travel_time_ms = slider ? (double?)obj.LazyTravelTime / rate : null,
            travel_distance_r50 = slider ? (double?)obj.TravelDistance : null,
            travel_time_ms = slider ? (double?)obj.TravelTime : null
        };
    })
}));

string argument(string name, string fallback)
{
    int index = Array.IndexOf(args, name);
    return index < 0 ? fallback : args[index + 1];
}

static double[][] sliderPath(Slider slider)
{
    var vertices = new List<Vector2>();
    slider.Path.GetPathToProgress(vertices, 0, 1);
    return vertices.Select(v => new double[] {
        v.X + slider.StackedPosition.X, v.Y + slider.StackedPosition.Y
    }).ToArray();
}

// Expose the upstream protected method without reproducing its construction logic.
class ReferenceCalculator(IRulesetInfo ruleset, IWorkingBeatmap beatmap) : OsuDifficultyCalculator(ruleset, beatmap)
{
    public IEnumerable<OsuDifficultyHitObject> Preprocess(IBeatmap beatmap, double rate)
        => CreateDifficultyHitObjects(beatmap, rate).Cast<OsuDifficultyHitObject>();
}

class LocalBeatmap(Beatmap beatmap) : WorkingBeatmap(beatmap.BeatmapInfo, null)
{
    protected override IBeatmap GetBeatmap() => beatmap;
    public override Texture GetBackground() => null;
    protected override Track GetBeatmapTrack() => null;
    protected override ISkin GetSkin() => null;
    public override Stream GetStream(string storagePath) => null;
}
